"""ChatClash ChatEnv schema."""

from __future__ import annotations

from pathlib import Path

from chatenv import BaseEnvConfig, EnvField


class ChatClashConfig(BaseEnvConfig):
    """Operator config owned by ChatClash and stored through ChatEnv."""

    _title = "ChatClash"
    _aliases = ["chatclash", "clash"]
    _storage_dir = "chatclash"
    _test_profile_aliases = {"xmrth": "xmrth"}

    CHATCLASH_HOME = EnvField(
        "CHATCLASH_HOME",
        desc="Machine-local runtime directory; defaults to <CHATARCH_HOME>/chatclash when unset.",
    )
    CHATCLASH_SUBSCRIPTION_URL = EnvField(
        "CHATCLASH_SUBSCRIPTION_URL",
        desc="Subscription URL used to generate the runtime proxy config.",
        is_sensitive=True,
    )
    CHATCLASH_PROXY_AUTH = EnvField(
        "CHATCLASH_PROXY_AUTH",
        desc="Proxy authentication in user:password format.",
        is_sensitive=True,
    )
    CHATCLASH_SUBCONVERTER_URL = EnvField(
        "CHATCLASH_SUBCONVERTER_URL",
        desc="Optional subconverter service base URL.",
    )
    CHATCLASH_PROVIDER_URL = EnvField(
        "CHATCLASH_PROVIDER_URL",
        desc="HTTPS origin of an SSPanel-compatible subscription provider.",
    )
    CHATCLASH_PROVIDER_PROXY = EnvField(
        "CHATCLASH_PROVIDER_PROXY",
        desc="Provider proxy for this profile only. Use local or an authenticated private IPv4 HTTP endpoint.",
        is_sensitive=True,
    )
    CHATCLASH_PROVIDER_EMAIL = EnvField(
        "CHATCLASH_PROVIDER_EMAIL",
        desc="Subscription provider account email.",
        is_sensitive=True,
    )
    CHATCLASH_PROVIDER_PASSWORD = EnvField(
        "CHATCLASH_PROVIDER_PASSWORD",
        desc="Subscription provider account password (not its session Cookie).",
        is_sensitive=True,
    )

    @classmethod
    def test_profile(cls, *, profile: str, home: Path) -> None:
        """Test the XMRth account using the selected home, never the active proxy."""
        if profile != "xmrth":
            return cls.test()

        import click
        from .provider import AuthenticationError, ProviderError
        from .provider_store import DEFAULT_PROVIDER_URL, ProviderAccount

        try:
            account = ProviderAccount(profile, home=home, timeout=12)
            if account.config.base_url != DEFAULT_PROVIDER_URL or not account.config.email:
                raise ProviderError("Check the XMRth profile origin and account email.")
            state = account.subscription()
        except AuthenticationError:
            raise click.ClickException("XMRth session is missing, expired or mismatched. Check provider login.") from None
        except ProviderError as exc:
            raise click.ClickException(str(exc)) from None
        except Exception:
            raise click.ClickException("XMRth account check failed. Check the profile and network.") from None
        backup = "yes" if state["backup_available"] else "no"
        print(f"OK XMRth authenticated=yes primary_available=yes backup_available={backup}")

    @classmethod
    def test(cls) -> None:
        required = {
            "CHATCLASH_HOME",
            "CHATCLASH_SUBSCRIPTION_URL",
            "CHATCLASH_PROXY_AUTH",
            "CHATCLASH_SUBCONVERTER_URL",
        }
        actual = {field.env_key for field in cls.get_fields().values()}
        missing = sorted(required - actual)
        if missing:
            raise RuntimeError(f"missing ChatClash env fields: {', '.join(missing)}")

        from .checks import check_proxy

        result = check_proxy(min_success=1, timeout=10)
        print(f"OK proxy success_count={result.success_count}")


__all__ = ["ChatClashConfig"]
