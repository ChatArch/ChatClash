"""CLI checks for a read-only account lookup via the registered ChatEnv provider."""
import json

from chatenv import EnvStore, TokenStore
from chatenv.cli import cli as chatenv
from click.testing import CliRunner
import pytest

from chatclash.cli import main
from chatclash.config import ChatClashConfig
from chatclash.provider import SSPanelClient

ORIGIN = "https://xmrth.lol"
ADDRESS = "example@example.test"
DASHBOARD = (
    '<a href="/user/logout">Logout</a><a href="/user">Hi, example@example.test</a>'
    '<div aria-labelledby="neo-subscription-menu">'
    '<button data-clipboard-text="https://cdn2.xmrth.one/x/demo-private?clash=1&amp;neo=1">'
    'Copy</button></div>'
).encode()


@pytest.fixture
def account(tmp_path, monkeypatch):
    root = tmp_path / "selected-home"
    store = EnvStore(root / "envs")
    store.save_active(ChatClashConfig, {"CHATCLASH_SUBSCRIPTION_URL": "https://example.test/active-secret"})
    store.save_profile(ChatClashConfig, "xmrth", {"CHATCLASH_PROVIDER_EMAIL": ADDRESS,
        "CHATCLASH_PROVIDER_URL": ORIGIN, "CHATCLASH_PROVIDER_PASSWORD": "demo-password"})
    TokenStore(home=root).write("ChatClash", "xmrth", token_type="sspanel-session",
        values={"base_url": ORIGIN, "account": ADDRESS, "cookies": [
            {"name": "session", "value": "secret-cookie", "domain": "xmrth.lol", "path": "/", "secure": True}
        ]})
    monkeypatch.setenv("CHATCLASH_PROVIDER_EMAIL", "different@example.test")
    monkeypatch.setenv("CHATCLASH_PROVIDER_URL", "https://different.example.test")
    monkeypatch.setattr("chatclash.checks.check_proxy", lambda **kw: pytest.fail("unexpected proxy test"))
    calls = []

    def request(self, path, data=None):
        calls.append((self.base_url, path, data))
        assert self.export_cookies()[0]["value"] == "secret-cookie"
        return DASHBOARD, ORIGIN + path

    monkeypatch.setattr(SSPanelClient, "_request", request)
    return root, calls


def fingerprint(root):
    return {p.relative_to(root): (p.stat().st_mtime_ns, p.read_bytes()) for p in root.rglob("*") if p.is_file()}


def safe_output(result):
    for secret in ("https:", "active-secret", "demo-private", "demo-password", "secret-cookie", "@"):
        assert secret not in result.output


def test_subscription_cli_never_writes_or_exposes_links(account, monkeypatch):
    root, calls = account
    monkeypatch.setenv("CHATARCH_HOME", str(root))
    before = fingerprint(root)
    result = CliRunner().invoke(main, ["provider", "-e", "xmrth", "subscription", "--json", "-I"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == {"authenticated": True, "primary_available": True, "backup_available": False}
    safe_output(result)
    assert calls == [(ORIGIN, "/user", None)] and before == fingerprint(root)


@pytest.mark.parametrize("selection", [
    ["-t", "xmrth"], ["-t", "chatclash", "--profile", "xmrth"], ["-t", "clash", "xmrth.env"],
])
def test_chatenv_target_checks_only_selected_session(account, selection):
    root, calls = account
    before = fingerprint(root)
    result = CliRunner().invoke(chatenv, ["--home", str(root), "test", *selection, "-I"])
    assert result.exit_code == 0, result.output
    assert "OK XMRth authenticated=yes primary_available=yes backup_available=no" in result.output
    safe_output(result)
    assert calls == [(ORIGIN, "/user", None)] and before == fingerprint(root)


@pytest.mark.parametrize("mode", ["conflict", "missing", "mismatch", "origin", "no-account", "expired"])
def test_chatenv_never_falls_back_or_reauthenticates(account, monkeypatch, mode):
    root, calls = account
    args = ["--home", str(root), "test", "-t", "xmrth", "-I"]
    store = EnvStore(root / "envs")
    values = store.load_profile(ChatClashConfig, "xmrth")
    if mode == "conflict":
        args.extend(["--profile", "another"])
    if mode == "missing":
        (root / "tokens/ChatClash/xmrth.json").unlink()
    if mode == "mismatch":
        values["CHATCLASH_PROVIDER_EMAIL"] = "someone@example.test"
    if mode == "origin":
        values["CHATCLASH_PROVIDER_URL"] = "https://other.example.test"
    if mode == "no-account":
        del values["CHATCLASH_PROVIDER_EMAIL"]
    if mode == "expired":
        monkeypatch.setattr(SSPanelClient, "_dashboard", lambda self: None)
    store.save_profile(ChatClashConfig, "xmrth", values)
    before = fingerprint(root)
    result = CliRunner().invoke(chatenv, args)
    assert result.exit_code != 0 and "OK XMRth" not in result.output
    safe_output(result)
    assert not calls and before == fingerprint(root)
