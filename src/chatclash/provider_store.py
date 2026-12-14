"""Profile-isolated provider credentials and runtime sessions using ChatEnv."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from chatenv import EnvStore, TokenStore, get_paths
from chatenv.tokens import normalize_token_profile

from .config import ChatClashConfig
from .provider import AuthenticationError, ProviderError, SSPanelClient, SubscriptionLinks, normalize_base_url

DEFAULT_PROVIDER_URL = "https://xmrth.lol"
SERVICE = "ChatClash"
URL_KEY = "CHATCLASH_PROVIDER_URL"
EMAIL_KEY = "CHATCLASH_PROVIDER_EMAIL"
PASSWORD_KEY = "CHATCLASH_PROVIDER_PASSWORD"


@dataclass(frozen=True)
class ProviderProfile:
    name: str
    base_url: str
    email: str = field(default="", repr=False)
    password: str = field(default="", repr=False)


class ProviderAccount:
    """One explicitly selected ChatEnv profile; never activates it globally.

    Credentials come from the selected file only, never from another active
    profile or implicit process-environment fallback. Session values are opaque
    secrets owned by TokenStore. Only subscription_links() returns sensitive
    URLs for explicit in-process use. CLI operations return safe summaries.
    """

    def __init__(
        self,
        profile: str = "xmrth",
        *,
        base_url: str | None = None,
        timeout: float = 20,
        home: str | Path | None = None,
    ) -> None:
        self.profile = normalize_token_profile(profile)
        if self.profile.lower().endswith(".env"):
            raise ProviderError("Use a provider profile name without the .env suffix.")
        paths = get_paths(home)
        self.env_store = EnvStore(paths.envs_dir)
        self.token_store = TokenStore(tokens_dir=paths.tokens_dir)
        values = self._profile_values()
        configured_url = normalize_base_url(values.get(URL_KEY) or DEFAULT_PROVIDER_URL)
        selected_url = normalize_base_url(base_url or configured_url)
        same_provider = selected_url == configured_url
        self.config = ProviderProfile(
            name=self.profile,
            base_url=selected_url,
            email=values.get(EMAIL_KEY, "") if same_provider else "",
            password=values.get(PASSWORD_KEY, "") if same_provider else "",
        )
        if not 0 < timeout <= 120:
            raise ProviderError("Timeout must be greater than zero and at most 120 seconds.")
        self.timeout = timeout

    def _profile_values(self) -> dict[str, str]:
        path = self.env_store.profile_path(ChatClashConfig, self.profile)
        return self.env_store.load_path(path, interpolate=False)

    def _save_profile(self, values: dict[str, str]) -> None:
        target = self.env_store.profile_path(ChatClashConfig, self.profile)
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        # ChatEnv 0.2 writes single-quoted values verbatim. Stage privately
        # and verify the literal round trip before replacing a working profile.
        escaped = {k: v.replace("\\", "\\\\").replace("'", "\\'") for k, v in values.items()}
        with TemporaryDirectory(dir=target.parent) as directory:
            staged = EnvStore(directory).save_profile(ChatClashConfig, self.profile, escaped)
            if self.env_store.load_path(staged, interpolate=False) != values:
                raise ProviderError("Unable to safely store these credentials.")
            staged.replace(target)

    def credentials_from_file(self, path: str | Path) -> dict[str, str]:
        """Explicit import only; dotenv parsing belongs to ChatEnv."""
        source = Path(path).expanduser()
        if not source.is_file():
            raise ProviderError("Credentials file does not exist or is not a regular file.")
        try:
            values = self.env_store.load_path(source, interpolate=False)
        except (OSError, ValueError):
            raise ProviderError("Unable to read credentials file.") from None
        if URL_KEY in values and normalize_base_url(values[URL_KEY]) != self.config.base_url:
            raise ProviderError("Credentials file belongs to a different provider. Check --base-url.")
        return {
            "email": values.get(EMAIL_KEY) or values.get("account") or values.get("email") or "",
            "password": values.get(PASSWORD_KEY) or values.get("password") or "",
        }

    def _client(self) -> tuple[SSPanelClient, dict[str, Any]]:
        payload = self.token_store.read(SERVICE, self.profile)
        values = payload.get("values")
        if not isinstance(values, dict) or not values.get("cookies"):
            raise AuthenticationError("No saved session. Run provider login for this profile.")
        if values.get("base_url") != self.config.base_url:
            raise AuthenticationError("Saved session belongs to a different provider. Log in again.")
        if self.config.email and values.get("account") != self.config.email:
            raise AuthenticationError("Saved session belongs to a different account. Log in again.")
        return SSPanelClient(self.config.base_url, timeout=self.timeout, cookies=values["cookies"]), values

    def _save_session(self, client: SSPanelClient, *, email: str, source: str) -> None:
        self.token_store.write(
            SERVICE,
            self.profile,
            token_type="sspanel-session",
            values={"base_url": self.config.base_url, "account": email, "cookies": client.export_cookies()},
            summary={"base_url": self.config.base_url, "authenticated": True},
            source=source,
        )

    def login(self, email: str, password: str, *, otp: str | None = None, save: bool = True) -> dict[str, Any]:
        if not email.strip() or not password:
            raise ProviderError("Provider email and password are required.")
        client = SSPanelClient(self.config.base_url, timeout=self.timeout)
        result = client.login(email, password, otp=otp)
        if save:
            values = self._profile_values()
            values.update({URL_KEY: self.config.base_url, EMAIL_KEY: email, PASSWORD_KEY: password})
            self._save_profile(values)
            self._save_session(client, email=email, source="login")
            self.config = ProviderProfile(self.profile, self.config.base_url, email, password)
        return {**result, "profile": self.profile, "session_saved": save}

    def _run(self, operation: str) -> dict[str, Any]:
        client, saved = self._client()
        result = getattr(client, operation)()
        if result.get("authenticated") is False:
            raise AuthenticationError("Provider session expired. Run provider login again.")
        # Do not overwrite a newer login/logout completed during this request.
        if self.token_store.read(SERVICE, self.profile).get("values") == saved:
            self._save_session(client, email=saved.get("account", ""), source=operation)
        return {**result, "profile": self.profile}

    def status(self) -> dict[str, Any]:
        """Verify the saved session against the protected provider page."""
        return self._run("status")

    def account(self) -> dict[str, Any]:
        return self._run("account")

    def subscription_links(self) -> SubscriptionLinks:
        """Read links only. This operation never persists session or proxy changes."""
        client, saved = self._client()
        return client.subscription_links(expected_email=self.config.email or saved.get("account"))

    def subscription(self) -> dict[str, bool]:
        return self.subscription_links().summary()

    def checkin(self) -> dict[str, Any]:
        """One POST only; after a timeout its outcome may be unknown."""
        return self._run("checkin")

    def logout(self) -> dict[str, Any]:
        result = self.token_store.clear(SERVICE, self.profile, execute=True)
        return {"ok": True, "profile": self.profile, "session_removed": result["deleted"], "scope": "local"}
