"""Read provider copy buttons without following subscription or reset links."""
import json
import urllib.request

import pytest

from chatclash.provider import AuthenticationError, ProviderError, SSPanelClient, _OriginRedirect

SITE = "https://xmrth.lol"
PRIMARY = "https://cdn2.xmrth.one/d/demo-primary?clash=1&neo=1"
BACKUP = "https://example.xmrth.one/d/demo-backup?clash=1&neo=1&ip=example"
NAV = '<a href="/user/logout">Log out</a><a href="/user">Hi, user@example.test</a>'


def copy_button(url=PRIMARY, role="neo-subscription-menu"):
    return (f'<div aria-labelledby="{role}"><button data-clipboard-text="{url.replace("&", "&amp;")}">'
            '复制 Clash Neo 订阅</button></div>')


def page_client(monkeypatch, html):
    client = SSPanelClient(SITE)
    calls = []

    def request(path, data=None):
        calls.append((path, data))
        assert calls == [("/user", None)]
        return html.encode(), SITE + path

    monkeypatch.setattr(client, "_request", request)
    return client, calls


def test_extracts_links_without_fetching_or_printing_them(monkeypatch):
    controls = '<a href="/user/reset">重置订阅</a>' + copy_button(BACKUP, "neo-backup-subscription-menu")
    controls += copy_button() + copy_button("https://untrusted.invalid/", "other-menu")
    client, calls = page_client(monkeypatch, NAV + controls)
    links = client.subscription_links(expected_email="USER@example.test")
    assert calls == [("/user", None)] and links.primary == PRIMARY and links.backup == BACKUP
    assert "demo-" not in repr(links) and "https" not in str(links)
    assert links.summary() == {"authenticated": True, "primary_available": True, "backup_available": True}
    assert "demo-" not in json.dumps(links.summary())


def test_primary_only_and_account_handle_remain_separate(monkeypatch):
    client, _ = page_client(monkeypatch, NAV + copy_button())
    links = client.subscription_links()
    assert links.backup is None and not links.summary()["backup_available"]
    client, _ = page_client(monkeypatch, NAV + copy_button())
    assert "demo-" not in json.dumps(client.account())


@pytest.mark.parametrize("bad", [
    "javascript:demo-private", "http://cdn2.xmrth.one/a/demo-private?clash=1&neo=1",
    "https://cdn2.xmrth.one.evil.test/a/demo-private?clash=1&neo=1",
    "https://demo-private@cdn2.xmrth.one/a/a?clash=1&neo=1",
    "https://cdn2.xmrth.one:8181/a/demo-private?clash=1&neo=1",
    "https://cdn2.xmrth.one/a/demo-private?clash=1&neo=1#bad",
    "https://cdn2.xmrth.one/a/demo-private?clash=1&neo=1&neo=0",
    "https://cdn2.xmrth.one/a/demo-private?clash=1", "https://cdn2.xmrth.one/a/demo-private\n?clash=1&neo=1",
])
def test_invalid_targets_fail_closed(monkeypatch, bad):
    client, _ = page_client(monkeypatch, NAV + copy_button(bad))
    with pytest.raises(ProviderError) as exc:
        client.subscription_links()
    assert "demo-" not in str(exc.value)


@pytest.mark.parametrize("html", ["", copy_button() * 2, copy_button(BACKUP, "neo-backup-subscription-menu")])
def test_missing_or_ambiguous_links_are_never_guessed(monkeypatch, html):
    client, _ = page_client(monkeypatch, NAV + html)
    with pytest.raises(ProviderError):
        client.subscription_links()


def test_requires_authenticated_intended_account(monkeypatch):
    for html in (copy_button(), NAV + copy_button()):
        client, _ = page_client(monkeypatch, html)
        with pytest.raises(AuthenticationError):
            client.subscription_links(expected_email="other@example.test")


def test_user_page_cannot_redirect_to_an_action():
    req = urllib.request.Request(SITE + "/user")
    with pytest.raises(ProviderError):
        _OriginRedirect(SITE).redirect_request(req, None, 302, "", {}, SITE + "/user/reset")
