"""Provider contracts use deterministic fake responses and never contact a real site."""

from __future__ import annotations

import io
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from email.message import Message

import pytest

from chatclash.provider import AuthenticationError, MAX_BODY_BYTES, ProviderError, SSPanelClient, _OriginRedirect, normalize_base_url


ORIGIN = "https://provider.example.test"
DASHBOARD = b'<a href="/user#">Hi, sample@example.test</a><a href="/user/profile">Account</a><a href="/user/code">Wallet</a>'
LOGIN = b'<form><input type="password" name="passwd"></form>'


class Response(io.BytesIO):
    def __init__(self, body, url):
        super().__init__(body)
        self.url = url

    def geturl(self):
        return self.url


class Transport:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests = []

    def open(self, request, timeout):
        self.requests.append(request)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        if isinstance(response, tuple):
            body, url = response
        else:
            body, url = response, request.full_url
        return Response(body, url)


def client_with(*responses, cookies=None):
    client = SSPanelClient(ORIGIN, cookies=cookies)
    transport = Transport(*responses)
    client._opener = transport
    return client, transport


@pytest.mark.parametrize("url", ["http://example.test", "https://user:secret@example.test", "https://example.test/path", "https://example.test/?secret=x", "https://example.test/#token", "https://example.test\\evil", "https://example.test\n", "file:///secret", "https://example.test:0"])
def test_origin_rejects_unsafe_urls_without_echoing(url):
    with pytest.raises(ProviderError) as exc:
        normalize_base_url(url)
    assert url not in str(exc.value)


def test_origin_normalizes_https_and_permits_explicit_loopback_only():
    assert normalize_base_url("HTTPS://Example.TEST:443/") == "https://example.test"
    assert normalize_base_url("http://127.0.0.1:8123") == "http://127.0.0.1:8123"
    assert normalize_base_url("http://[::1]:8123") == "http://[::1]:8123"


def test_login_posts_csrf_fields_and_verifies_protected_page():
    client, transport = client_with(b'<input type="hidden" name="csrf_token" value="abc">' + LOGIN, b'{"ret":1,"msg":"welcome"}', DASHBOARD)
    assert client.login("sample@example.test", "password-secret", "123456") == {"authenticated": True, "base_url": ORIGIN}
    request = transport.requests[1]
    assert urllib.parse.parse_qs(request.data.decode(), keep_blank_values=True) == {"email": ["sample@example.test"], "passwd": ["password-secret"], "code": ["123456"], "remember_me": ["on"], "csrf_token": ["abc"]}
    assert request.get_header("Origin") == ORIGIN
    assert request.get_header("Referer") == ORIGIN + "/auth/login"
    assert request.get_header("X-requested-with") == "XMLHttpRequest"
    assert "password-secret" not in repr(client)


def test_login_failure_redacts_server_messages():
    client, transport = client_with(LOGIN, b'{"ret":0,"msg":"password-secret cookie-secret"}')
    with pytest.raises(AuthenticationError) as exc:
        client.login("sample@example.test", "password-secret")
    assert "password-secret" not in str(exc.value)
    assert "cookie-secret" not in str(exc.value)
    assert len(transport.requests) == 2


def test_login_ret_one_with_login_page_is_not_success():
    client, _ = client_with(LOGIN, b'{"ret":1}', LOGIN)
    with pytest.raises(AuthenticationError, match="did not establish"):
        client.login("sample@example.test", "secret")


@pytest.mark.parametrize("body", [b'<div class="cf-turnstile"></div>', b'<input name="geetest_challenge">'])
def test_captcha_requires_browser_without_post(body):
    client, transport = client_with(body)
    with pytest.raises(AuthenticationError, match="browser verification"):
        client.login("sample@example.test", "secret")
    assert len(transport.requests) == 1


@pytest.mark.parametrize("response", [LOGIN, (LOGIN, ORIGIN + "/auth/login")])
def test_expired_session_is_false(response):
    client, _ = client_with(response)
    assert client.status() == {"authenticated": False, "base_url": ORIGIN}


@pytest.mark.parametrize("page", [
    b'Please log in <a href="https://elsewhere.example/user/profile">Account</a><a href="https://elsewhere.example/user/code">Wallet</a>',
    b'<a href="/user/profile">Account</a><a href="/user/code">Wallet</a>',
    b'<a href="https://elsewhere.example/user/logout">Logout</a>',
    b'<a href="https://elsewhere.example/user#">Hi, sample@example.test</a><a href="/user/profile">Account</a><a href="/user/code">Wallet</a>',
    b'<a href="/user#">Hi, sample@example.test</a><a href="https://elsewhere.example/user/profile">Account</a><a href="https://elsewhere.example/user/code">Wallet</a>',
])
def test_navigation_requires_same_origin_and_authenticated_identity(page):
    client, _ = client_with(page)
    assert client.status()["authenticated"] is False


@pytest.mark.parametrize("page", [DASHBOARD, b'<a href="/auth/logout">Logout</a>', b'<a href="https://provider.example.test/user/logout">Logout</a>'])
def test_strong_authentication_signals_are_accepted(page):
    client, _ = client_with(page)
    assert client.status()["authenticated"] is True


def test_login_rejects_authenticated_session_for_other_email():
    client, _ = client_with(LOGIN, b'{"ret":1}', DASHBOARD.replace(b"sample@example.test", b"other@example.test"))
    with pytest.raises(AuthenticationError, match="different account") as exc:
        client.login("sample@example.test", "secret")
    assert "other@example.test" not in str(exc.value)
    assert "sample@example.test" not in str(exc.value)


def test_login_identity_comparison_is_case_insensitive():
    client, _ = client_with(LOGIN, b'{"ret":1}', DASHBOARD.replace(b"sample@example.test", b"SAMPLE@EXAMPLE.TEST"))
    assert client.login("sample@example.test", "secret")["authenticated"] is True


def test_checkin_empty_post_and_bounded_sanitized_reward():
    client, transport = client_with(DASHBOARD, json.dumps({"ret": 1, "msg": "获得了 88 MB 流量 <script>secret-cookie</script>"}).encode())
    assert client.checkin() == {"ok": True, "status": "checked_in", "message": "签到成功，获得 88 MB 流量"}
    request = transport.requests[1]
    assert request.get_method() == "POST"
    assert request.full_url == ORIGIN + "/user/checkin"
    assert request.data == b""
    assert request.get_header("Referer") == ORIGIN + "/user"


@pytest.mark.parametrize(("message", "expected"), [
    ("恭喜您获得了12.5MB流量", "签到成功，获得 12.5 MB 流量"),
    ("签到成功，奖励 12 MBsecret", "签到成功"),
])
def test_checkin_reward_unit_boundary(message, expected):
    client, _ = client_with(DASHBOARD, json.dumps({"ret": "1", "msg": message}).encode())
    assert client.checkin()["message"] == expected


@pytest.mark.parametrize(("ret", "message"), [
    (0, "您今天已经签到过了"), ("0", "今日已签到，请勿重复签到"), (1, "今天您已经签到过了"),
])
def test_duplicate_checkin_is_idempotent(ret, message):
    client, _ = client_with(DASHBOARD, json.dumps({"ret": ret, "msg": message}).encode())
    assert client.checkin()["status"] == "already_checked_in"


@pytest.mark.parametrize("message", ["未知错误", "未签到", "not already checked in", "今天未成功，已签到状态错误", "已签到状态未知", "签到失败，但今天已经签到"])
def test_unknown_or_negative_ret_zero_is_failure(message):
    client, _ = client_with(DASHBOARD, json.dumps({"ret": 0, "msg": message}).encode())
    with pytest.raises(ProviderError, match="no successful"):
        client.checkin()


@pytest.mark.parametrize(("ret", "message"), [
    (True, "invalid response"), (False, "今日已签到"), (1, "签到失败"), ("1", "尚未签到"), (0, "昨天已签到"),
    (0, "如果已签到请忽略"), (1, {"msg": "unexpected"}), (1, "不能签到"),
])
def test_checkin_rejects_malformed_or_contradictory_results(ret, message):
    client, transport = client_with(DASHBOARD, json.dumps({"ret": ret, "msg": message}).encode())
    with pytest.raises(ProviderError, match="no successful"):
        client.checkin()
    assert len(transport.requests) == 2


def test_no_post_when_session_expired():
    client, transport = client_with(LOGIN)
    with pytest.raises(AuthenticationError):
        client.checkin()
    assert len(transport.requests) == 1


@pytest.mark.parametrize("path", ["/auth/login", "/auth/register"])
def test_session_expiring_between_preflight_and_checkin_is_authentication_error(path):
    client, transport = client_with(DASHBOARD, (LOGIN, ORIGIN + path))
    with pytest.raises(AuthenticationError, match="authentication is required"):
        client.checkin()
    assert len(transport.requests) == 2
    assert transport.requests[-1].data == b""


def test_no_credentials_posted_to_unrecognized_login_page():
    client, transport = client_with(b"<h1>Just a moment...</h1>")
    with pytest.raises(AuthenticationError, match="supported login form"):
        client.login("sample@example.test", "secret")
    assert len(transport.requests) == 1


def test_cross_origin_redirect_rejected_before_forwarding_credentials():
    handler = _OriginRedirect(ORIGIN)
    req = urllib.request.Request(ORIGIN + "/auth/login", data=b"passwd=secret")
    for url in ("https://evil.example.test/user", "http://provider.example.test/user", "https://secret@provider.example.test/user", ORIGIN + "/user?secret=x"):
        with pytest.raises(ProviderError, match="allowed origin"):
            handler.redirect_request(req, None, 302, "Found", {}, url)


def test_network_errors_fixed_and_post_not_retried():
    client, transport = client_with(DASHBOARD, urllib.error.URLError("secret-subscription-url"))
    with pytest.raises(ProviderError) as exc:
        client.checkin()
    assert str(exc.value) == "Provider connection failed."
    assert len(transport.requests) == 2


def test_body_size_is_bounded():
    client, _ = client_with(b"x" * (MAX_BODY_BYTES + 1))
    with pytest.raises(ProviderError, match="supported size"):
        client.status()


def test_cookie_roundtrip_and_target_domain_enforced():
    cookie = {"name": "session", "value": "cookie-secret", "domain": ".provider.example.test", "path": "/user", "secure": True, "expires": int(time.time()) + 3600, "rest": {"HttpOnly": None, "SameSite": "Lax"}}
    client = SSPanelClient(ORIGIN, cookies=[cookie])
    exported = client.export_cookies()
    assert exported[0]["rest"] == cookie["rest"]
    assert exported[0]["path"] == "/user"
    assert exported[0]["secure"] is True
    assert SSPanelClient(ORIGIN, cookies=exported).export_cookies() == exported
    with pytest.raises(ProviderError, match="session is invalid"):
        SSPanelClient(ORIGIN, cookies=[{**cookie, "domain": ".example.test"}])


def test_cookies_expired_path_secure_and_subdomain_not_sent():
    cookies = [
        {"name": "good", "value": "value", "domain": "provider.example.test", "path": "/user", "secure": True},
        {"name": "expired", "value": "value", "domain": "provider.example.test", "expires": int(time.time()) - 1},
    ]
    client = SSPanelClient(ORIGIN, cookies=cookies)
    def header(url):
        request = urllib.request.Request(url)
        client._cookies.add_cookie_header(request)
        return request.get_header("Cookie")
    assert header(ORIGIN + "/user/checkin") == "good=value"
    assert header(ORIGIN + "/auth/login") is None
    assert header("http://provider.example.test/user") is None
    assert header("https://child.provider.example.test/user") is None
    assert [c["name"] for c in client.export_cookies()] == ["good"]


def test_response_cookie_extraction_rejects_parent_domain():
    client = SSPanelClient(ORIGIN)
    headers = Message()
    headers.add_header("Set-Cookie", "session=private; Domain=provider.example.test; Path=/user; Secure; HttpOnly; SameSite=Lax")
    headers.add_header("Set-Cookie", "broad=private; Domain=example.test; Path=/; Secure")
    response = Response(b"", ORIGIN + "/auth/login")
    response.info = lambda: headers
    client._cookies.extract_cookies(response, urllib.request.Request(ORIGIN + "/auth/login"))
    cookies = client.export_cookies()
    assert len(cookies) == 1
    assert cookies[0]["name"] == "session"
    assert cookies[0]["path"] == "/user"
    assert cookies[0]["rest"] == {"HttpOnly": None, "SameSite": "Lax"}


def test_account_extracts_scoped_cards_and_excludes_secrets():
    html = DASHBOARD.decode() + '''
    <div><h3>账户余额</h3><p>¥ 12.34</p><p>累计获得返利金额: ¥5.67</p></div>
    <div><h3>会员时长</h3><p>120 天</p><p>V3-示例版</p><p>2031-05-01 过期</p></div>
    <div><h3>剩余中继+专线流量</h3><p>25.75 GB</p><p>已消耗: 74.25GB</p><p>下月1号重置</p></div>
    <div><h3>剩余直连流量</h3><p>1.50 TB</p><p>已消耗: 512.0GB</p></div>
    <div><h3>使用记录</h3><dl><dt>上次使用时间</dt><dd>2031-01-01 09:30:00</dd><dt>更新订阅时间</dt><dd>2030-12-31 16:00:00</dd></dl></div>
    <a href="https://secret.example/subscription-token">secret@example.test</a>
    '''
    client, _ = client_with(html.encode())
    result = client.account()
    assert result["balance"] == "¥12.34"
    assert result["membership"] == "120 天；V3-示例版；2031-05-01 过期"
    assert result["relay_traffic"] == "25.75 GB；已消耗 74.25 GB；下月1号重置"
    assert result["direct_traffic"] == "1.50 TB；已消耗 512.0 GB"
    assert result["usage_time"] == "2031-01-01 09:30:00"
    assert "secret" not in str(result)


def test_card_parser_does_not_use_neighbor_card_values():
    client, _ = client_with(DASHBOARD + '<main><div><h3>账户余额</h3></div><div><h3>会员时长</h3><p>120 天 ¥100</p></div></main>'.encode())
    assert client.account()["balance"] is None


@pytest.mark.parametrize("neighbor", [
    '<div><h3>优惠活动</h3><p>¥100</p></div>',
    '<div><span role="heading">优惠活动</span><p>¥100</p></div>',
    '<div class="card"><p>¥100</p></div>',
    '<article><p>¥100</p></article>',
])
def test_card_parser_stops_at_unknown_heading_or_independent_card(neighbor):
    client, _ = client_with(DASHBOARD + ('<main><div><h3>账户余额</h3></div>' + neighbor + '</main>').encode())
    assert client.account()["balance"] is None


def test_card_parser_does_not_leave_empty_named_card():
    client, _ = client_with(DASHBOARD + '<main><div class="card"><h3>账户余额</h3></div><p>¥100</p></main>'.encode())
    assert client.account()["balance"] is None


def test_real_metric_structure_and_split_counter_units():
    client, _ = client_with(DASHBOARD + '''
    <div class="dashboard-metric">
      <div class="dashboard-metric-heading"><i></i><h2>会员时长</h2></div>
      <div class="dashboard-metric-value"><span class="counter">120</span><span class="dashboard-metric-unit">天</span></div>
      <p class="dashboard-metric-detail"><span>V3-示例版 2031-05-01 过期</span></p>
    </div>'''.encode())
    assert client.account()["membership"] == "120 天；V3-示例版；2031-05-01 过期"


def _traffic_card(remaining, usage, readout):
    return f'''
    <div class="dashboard-metric">
      <div class="dashboard-metric-heading relay-heading"><h2>剩余中继+专线流量</h2></div>
      <div class="relay-overview">
        <div class="dashboard-metric-value">{remaining}</div>
        <div class="relay-usage">{usage}</div>
      </div>
      <div class="traffic-actions">
        <button class="traffic-link">直连流量</button>
        <div class="collapse direct-traffic-readout">{readout}</div>
      </div>
    </div>'''.encode()


@pytest.mark.parametrize("readout", [
    "剩余直连：1.25TB · 已消耗: 15GB",
    "剩余直连流量 <strong>1.25</strong> TB · 已消耗15GB",
])
def test_nested_direct_traffic_is_separate_from_relay(readout):
    card = _traffic_card("<span>42</span><span>GB</span>", "已消耗8GB，下月12号重置", readout)
    client, _ = client_with(DASHBOARD + card)
    result = client.account()
    assert result["relay_traffic"] == "42 GB；已消耗 8 GB；下月12号重置"
    assert result["direct_traffic"] == "1.25 TB；已消耗 15 GB"


def test_direct_traffic_cannot_supply_missing_relay_fields():
    card = _traffic_card("", "已消耗: 5GB", "剩余直连：32GB · 已消耗: 15GB")
    client, _ = client_with(DASHBOARD + card)
    result = client.account()
    assert result["relay_traffic"] is None
    assert result["direct_traffic"] == "32 GB；已消耗 15 GB"


@pytest.mark.parametrize("readout", ["", "赠送 7GB", "剩余直连：暂无 · 已消耗: 3GB", "剩余直连：已消耗 3GB"])
def test_missing_direct_value_cannot_use_usage_or_neighboring_card(readout):
    neighbor = '<div class="card"><div class="direct-traffic-readout">剩余直连：88GB</div></div>'.encode()
    client, _ = client_with(DASHBOARD + _traffic_card("22GB", "", readout) + neighbor)
    result = client.account()
    assert result["relay_traffic"] == "22 GB"
    assert result["direct_traffic"] is None
