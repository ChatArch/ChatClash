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


def configure_local_proxy(root, mode="local", host="127.0.0.1"):
    store = EnvStore(root / "envs")
    values = store.load_profile(ChatClashConfig, "xmrth")
    store.save_profile(ChatClashConfig, "xmrth", {**values, "CHATCLASH_PROVIDER_PROXY": mode})
    store.save_active(ChatClashConfig, {"CHATCLASH_PROXY_AUTH": "fixture:private@local"})
    (root / "chatclash").mkdir()
    (root / "chatclash/config.yaml").write_text(f"proxy_host: {host}\nhttp_port: 12345\n")


def test_explicit_local_proxy_uses_selected_home_only(account, monkeypatch):
    import urllib.request
    from chatclash.provider_store import ProviderAccount

    root, calls = account
    configure_local_proxy(root)
    monkeypatch.setenv("CHATCLASH_PROXY_AUTH", "wrong:token")
    monkeypatch.setenv("CHATCLASH_HOME", str(root / "ignored"))
    monkeypatch.setenv("https_proxy", "http://example.invalid")
    before = fingerprint(root)
    client, _ = ProviderAccount("xmrth", home=root)._client()
    proxies = [h.proxies for h in client._opener.handlers if isinstance(h, urllib.request.ProxyHandler)]
    assert proxies == [{"https": "http://fixture:private%40local@127.0.0.1:12345"}]
    result = CliRunner().invoke(chatenv, ["--home", str(root), "test", "-t", "xmrth", "-I"])
    assert result.exit_code == 0 and "private" not in result.output
    assert calls == [(ORIGIN, "/user", None)] and fingerprint(root) == before


@pytest.mark.parametrize("mode,host", [("http://untrusted.invalid", "127.0.0.1"), ("local", "not-local.example")])
def test_rejects_remote_proxy_and_unrecognized_modes(account, mode, host):
    root, calls = account
    configure_local_proxy(root, mode, host)
    result = CliRunner().invoke(chatenv, ["--home", str(root), "test", "-t", "xmrth", "-I"])
    assert result.exit_code != 0 and not calls
    assert "untrusted" not in result.output and "private" not in result.output


def test_lan_proxy_uses_only_explicit_profile_authentication(account, monkeypatch):
    from chatclash.provider_store import ProviderAccount

    root, calls = account
    configure_local_proxy(root, "http://192.168.1.50:8080")
    monkeypatch.setenv("CHATCLASH_PROXY_AUTH", "ambient:wrong")
    args = ["--home", str(root), "test", "-t", "xmrth", "-I"]
    missing = CliRunner().invoke(chatenv, args)
    assert missing.exit_code != 0 and not calls
    store = EnvStore(root / "envs")
    values = store.load_profile(ChatClashConfig, "xmrth")
    store.save_profile(ChatClashConfig, "xmrth", {**values, "CHATCLASH_PROXY_AUTH": "test:isolated@a:b"})
    provider = ProviderAccount("xmrth", home=root)
    assert provider._provider_proxy() == "http://test:isolated%40a%3Ab@192.168.1.50:8080"
    assert "isolated" not in repr(provider.config)
    assert not ProviderAccount("xmrth", base_url="https://example.test", home=root)._proxy
    before = fingerprint(root)
    result = CliRunner().invoke(chatenv, args)
    assert result.exit_code == 0 and calls == [(ORIGIN, "/user", None)]
    assert fingerprint(root) == before
    assert not any(word in result.output for word in ("isolated", "ambient", "192.168.", "private"))
    safe_output(result)


@pytest.mark.parametrize("bad", [
    "http://127.0.0.1:8080", "http://203.0.113.5:443", "https://192.168.1.2:9090",
    "http://user:secret@192.168.1.1:80", "http://192.168.1.1:80/path", "http://192.168.1.1:0",
    "http://169.254.0.1:8080", "http://[::1]:80", "http://192.168.1.2:80?key=secret",
])
def test_rejects_invalid_lan_endpoint_without_echo(account, bad):
    root, calls = account
    configure_local_proxy(root, bad)
    store = EnvStore(root / "envs")
    values = store.load_profile(ChatClashConfig, "xmrth")
    store.save_profile(ChatClashConfig, "xmrth", {**values, "CHATCLASH_PROXY_AUTH": "test:secret"})
    result = CliRunner().invoke(chatenv, ["--home", str(root), "test", "-t", "xmrth", "-I"])
    assert result.exit_code != 0 and not calls
    assert "secret" not in result.output and bad not in result.output


@pytest.mark.parametrize("exclude", ["*", "xmrth.lol", "localhost"])
def test_explicit_route_uses_connect_even_with_ambient_exclusions(tmp_path, monkeypatch, exclude):
    import base64
    import http.client
    from chatclash.provider import ProviderError
    from chatclash.provider_store import ProviderAccount

    configure_local_proxy(tmp_path)
    calls = []
    monkeypatch.setenv("no_proxy", exclude)
    monkeypatch.setenv("NO_PROXY", exclude)

    class Connection(http.client.HTTPSConnection):
        debuglevel = 0

        def set_debuglevel(self, level):
            pass

        def __init__(self, host, *args, **kwargs):
            calls.append(("connect", host))

        def set_tunnel(self, host, headers):
            calls.append(("tunnel", host, headers))

        def request(self, method, path, body, headers, **kwargs):
            assert "proxy-authorization" not in {key.lower() for key in headers}
            calls.append((method, path))
            raise OSError("offline")

        def close(self):
            pass

    monkeypatch.setattr(http.client, "HTTPSConnection", Connection)
    with pytest.raises(ProviderError, match="connection failed"):
        ProviderAccount("xmrth", home=tmp_path)._new_client().subscription_links()
    expected = base64.b64encode(b"fixture:private@local").decode()
    assert calls == [("connect", "127.0.0.1:12345"),
                     ("tunnel", "xmrth.lol", {"Proxy-Authorization": "Basic " + expected}), ("GET", "/user")]


def test_local_proxy_rejects_conflicting_active_runtime_root(account):
    root, calls = account
    configure_local_proxy(root)
    store = EnvStore(root / "envs")
    store.save_active(ChatClashConfig, {"CHATCLASH_HOME": str(root / "elsewhere"), "CHATCLASH_PROXY_AUTH": "user:secret"})
    result = CliRunner().invoke(chatenv, ["--home", str(root), "test", "-t", "xmrth", "-I"])
    assert result.exit_code != 0 and not calls and "secret" not in result.output
