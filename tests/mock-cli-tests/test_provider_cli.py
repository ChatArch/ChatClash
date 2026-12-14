"""Profile and CLI contracts using the real ChatEnv stores and a fake provider."""

import json
import os

import pytest
from chatenv import EnvStore, TokenStore
from click.testing import CliRunner

from chatclash.cli import main
from chatclash.config import ChatClashConfig
from chatclash.provider import AuthenticationError
from chatclash.provider_store import ProviderAccount


class FakeProvider:
    calls = []
    expired = False

    def __init__(self, base_url, *, timeout=20, cookies=None):
        self.base_url = base_url
        self.cookies = cookies or []
        self.calls.append(("client", base_url, bool(cookies)))

    def login(self, email, password, otp=None):
        self.calls.append(("login", email, password, otp))
        self.cookies = [{"name": "key", "value": "fake-session-secret", "domain": "provider.example", "path": "/", "secure": True}]
        return {"authenticated": True, "base_url": self.base_url}

    def status(self):
        self.calls.append(("status",))
        if self.expired:
            raise AuthenticationError("Session expired. Log in again.")
        return {"authenticated": True, "base_url": self.base_url}

    def account(self):
        return {"authenticated": True, "balance": "3.50", "membership": "VIP 30 days", "relay_traffic": "14.25 GB"}

    def checkin(self):
        return {"ok": True, "status": "already_checked_in", "message": "Already checked in today."}

    def export_cookies(self):
        return self.cookies


@pytest.fixture
def provider_home(tmp_path, monkeypatch):
    monkeypatch.setenv("CHATARCH_HOME", str(tmp_path / "arch"))
    monkeypatch.setenv("CHATARCH_AUTO_PROMPT", "0")
    FakeProvider.calls = []
    FakeProvider.expired = False
    monkeypatch.setattr("chatclash.provider_store.SSPanelClient", FakeProvider)
    return tmp_path / "arch"


def _login(profile="alice", **kwargs):
    account = ProviderAccount(profile, base_url="https://provider.example", **kwargs)
    return account.login("alice@example.test", "fake-password")


def test_real_store_profile_isolation_and_no_secret_output(provider_home, monkeypatch):
    store = EnvStore(provider_home / "envs")
    store.save_active(ChatClashConfig, {"CHATCLASH_PROVIDER_PASSWORD": "active-password"})
    store.save_profile(ChatClashConfig, "alice", {"CHATCLASH_SUBCONVERTER_URL": "http://127.0.0.1:25500"})
    monkeypatch.setenv("CHATCLASH_PROVIDER_PASSWORD", "unrelated-process-password")
    result = _login()
    assert result["authenticated"] and result["session_saved"]
    assert "fake-password" not in json.dumps(result)
    saved = store.load_profile(ChatClashConfig, "alice")
    assert saved["CHATCLASH_PROVIDER_PASSWORD"] == "fake-password"
    assert saved["CHATCLASH_SUBCONVERTER_URL"] == "http://127.0.0.1:25500"
    assert store.load_active(ChatClashConfig)["CHATCLASH_PROVIDER_PASSWORD"] == "active-password"
    token_file = provider_home / "tokens" / "ChatClash" / "alice.json"
    profile_file = provider_home / "envs" / "chatclash" / "alice.env"
    assert token_file.is_file() and profile_file.is_file()
    if os.name == "posix":
        assert token_file.stat().st_mode & 0o777 == 0o600
        assert profile_file.stat().st_mode & 0o777 == 0o600
    token = TokenStore(home=provider_home).read("ChatClash", "alice")
    assert "fake-session-secret" in json.dumps(token["values"])
    assert "fake-session-secret" not in json.dumps(token["summary"])
    assert "fake-password" not in repr(ProviderAccount("alice").config)
    assert ProviderAccount("alice").status()["authenticated"]
    with pytest.raises(AuthenticationError, match="No saved session"):
        ProviderAccount("bob").status()


def test_no_save_performs_login_without_persistence(provider_home):
    result = ProviderAccount("alice").login("alice@example.test", "fake-password", save=False)
    assert result["authenticated"] and result["session_saved"] is False
    assert not provider_home.exists()


def test_stored_session_cannot_cross_origins_or_accounts(provider_home):
    _login()
    with pytest.raises(AuthenticationError, match="different provider"):
        ProviderAccount("alice", base_url="https://other.example").status()
    store = EnvStore(provider_home / "envs")
    values = store.load_profile(ChatClashConfig, "alice")
    values["CHATCLASH_PROVIDER_EMAIL"] = "bob@example.test"
    store.save_profile(ChatClashConfig, "alice", values)
    with pytest.raises(AuthenticationError, match="different account"):
        ProviderAccount("alice").status()


def test_cli_import_status_account_checkin_logout(provider_home, tmp_path):
    source = tmp_path / "input.env"
    source.write_text("account='alice@example.test'\npassword='fake-password'\n")
    runner = CliRunner()
    prefix = ["provider", "-e", "alice", "--base-url", "https://provider.example", "-I"]
    result = runner.invoke(main, prefix + ["login", "--credentials-file", str(source), "--json"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["session_saved"]
    for command in ("status", "account", "checkin"):
        result = runner.invoke(main, prefix + [command, "--json"])
        assert result.exit_code == 0, result.output
        assert json.loads(result.output)["profile"] == "alice"
        assert not any(secret in result.output for secret in ("fake-password", "fake-session-secret", "alice@example.test"))
    assert json.loads(result.output)["status"] == "already_checked_in"
    result = runner.invoke(main, prefix + ["logout", "--json"])
    assert result.exit_code == 0 and json.loads(result.output)["session_removed"]
    result = runner.invoke(main, prefix + ["status", "--json"])
    assert result.exit_code != 0 and json.loads(result.output)["error"] == "authentication"
    assert EnvStore(provider_home / "envs").load_profile(ChatClashConfig, "alice")["CHATCLASH_PROVIDER_PASSWORD"] == "fake-password"


def test_expired_and_missing_input_are_machine_readable(provider_home):
    _login()
    FakeProvider.expired = True
    runner = CliRunner()
    expired = runner.invoke(main, ["provider", "-e", "alice", "status", "--json", "-I"])
    assert expired.exit_code != 0
    assert json.loads(expired.output)["error"] == "authentication"
    missing = runner.invoke(main, ["provider", "-e", "bob", "-I", "login", "--json"])
    assert missing.exit_code != 0
    assert json.loads(missing.output)["error"] == "input"


def test_explicit_credential_env_and_named_profile_ignore_ambient_credentials(provider_home, monkeypatch):
    monkeypatch.setenv("CHATCLASH_PROVIDER_EMAIL", "wrong@example.test")
    monkeypatch.setenv("CHATCLASH_PROVIDER_PASSWORD", "wrong-password")
    runner = CliRunner()
    missing = runner.invoke(main, ["provider", "-e", "alice", "login", "-I"])
    assert missing.exit_code != 0 and not any(call[0] == "login" for call in FakeProvider.calls)
    monkeypatch.setenv("SELECTED_EMAIL", "alice@example.test")
    monkeypatch.setenv("SELECTED_PASSWORD", "fake-password")
    good = runner.invoke(main, ["provider", "-e", "alice", "login", "--email-env", "SELECTED_EMAIL", "--password-env", "SELECTED_PASSWORD", "-I"])
    assert good.exit_code == 0, good.output
    assert ("login", "alice@example.test", "fake-password", None) in FakeProvider.calls
    assert "wrong-password" not in good.output and "fake-password" not in good.output


def test_new_email_does_not_reuse_old_profile_password(provider_home, monkeypatch):
    _login()
    FakeProvider.calls = []
    monkeypatch.setenv("OTHER_EMAIL", "other@example.test")
    result = CliRunner().invoke(main, ["provider", "-e", "alice", "login", "--email-env", "OTHER_EMAIL", "-I"])
    assert result.exit_code != 0
    assert not any(call[0] == "login" for call in FakeProvider.calls)


def test_new_origin_never_receives_saved_credentials(provider_home):
    _login()
    FakeProvider.calls = []
    result = CliRunner().invoke(main, ["provider", "-e", "alice", "--base-url", "https://other.example", "login", "-I"])
    assert result.exit_code != 0
    assert not any(call[0] == "login" for call in FakeProvider.calls)


def test_newer_login_is_not_overwritten_by_inflight_status(provider_home, monkeypatch):
    _login()
    original = FakeProvider.status

    def concurrent_status(self):
        TokenStore(home=provider_home).clear("ChatClash", "alice", execute=True)
        return original(self)

    monkeypatch.setattr(FakeProvider, "status", concurrent_status)
    ProviderAccount("alice").status()
    assert not TokenStore(home=provider_home).read("ChatClash", "alice")


def test_credential_file_origin_must_match_before_any_request(provider_home, tmp_path):
    source = tmp_path / "account.env"
    source.write_text("CHATCLASH_PROVIDER_URL=https://other.example\naccount=a@example.test\npassword=sample\n")
    result = CliRunner().invoke(main, ["provider", "-e", "alice", "login",
                                       "--credentials-file", str(source), "--json", "-I"])
    assert result.exit_code != 0 and json.loads(result.output)["error"] == "provider"
    assert "sample" not in result.output
    assert not FakeProvider.calls
    result = CliRunner().invoke(main, ["provider", "-e", "alice", "--base-url", "https://other.example/",
                                       "login", "--credentials-file", str(source), "--json", "-I"])
    assert result.exit_code == 0, result.output


def test_profile_file_suffix_is_rejected_before_lookup(provider_home):
    _login()
    FakeProvider.calls.clear()
    result = CliRunner().invoke(main, ["provider", "-e", "alice.env", "login", "--json", "-I"])
    assert result.exit_code != 0
    assert not FakeProvider.calls


def test_literal_credentials_round_trip_and_relogin(provider_home, tmp_path, monkeypatch):
    monkeypatch.setenv("SAMPLE_DATA", "not-a-password")
    source = tmp_path / "account.env"
    source.write_text("account=alice@example.test\npassword='${SAMPLE_DATA}'\n")
    account = ProviderAccount("alice", base_url="https://provider.example")
    assert account.credentials_from_file(source)["password"] == "${SAMPLE_DATA}"
    password = "abc'${SAMPLE_DATA}\\x\\"
    account.login("alice@example.test", password)
    assert ProviderAccount("alice").config.password == password
    result = CliRunner().invoke(main, ["provider", "-e", "alice", "login", "--json", "-I"])
    assert result.exit_code == 0
    assert FakeProvider.calls[-1] == ("login", "alice@example.test", password, None)
    assert "SAMPLE_DATA" not in result.output


def test_credential_file_cannot_supply_a_different_accounts_password(provider_home, tmp_path, monkeypatch):
    source = tmp_path / "identity.env"
    source.write_text("account=alice@example.test\npassword=fake-password\n")
    monkeypatch.setenv("OTHER_EMAIL", "bob@example.test")
    result = CliRunner().invoke(main, ["provider", "login", "--credentials-file", str(source),
                                       "--email-env", "OTHER_EMAIL", "--json", "-I"])
    assert result.exit_code != 0
    assert not FakeProvider.calls
