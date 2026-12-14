"""Bounded SSPanel account operations with origin-scoped session cookies."""

from __future__ import annotations

import base64
import http.cookiejar
import http.client
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any


MAX_BODY_BYTES = 2 * 1024 * 1024
_VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
_HEADINGS = {"账户余额", "钱包余额", "会员时长", "会员信息", "剩余中继+专线流量", "剩余直连流量", "使用记录"}
_HEADING_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
_TRAFFIC_AMOUNT = r"([0-9]{1,12}(?:\.[0-9]{1,6})?)\s*([KMGT]i?B|B)(?![A-Za-z0-9_])"


class ProviderError(RuntimeError):
    """A provider operation failed without exposing response or credential data."""


class AuthenticationError(ProviderError):
    """The provider requires a valid authenticated session."""


def normalize_base_url(value: str) -> str:
    """Accept an HTTPS origin, or an explicit HTTP loopback origin for local tests."""
    try:
        if not isinstance(value, str) or re.search(r"[\s\\\x00-\x1f\x7f]", value):
            raise ValueError
        parsed = urllib.parse.urlsplit(value)
        if parsed.username is not None or parsed.password is not None or parsed.query or parsed.fragment:
            raise ValueError
        if parsed.path not in ("", "/") or not parsed.hostname:
            raise ValueError
        scheme = parsed.scheme.lower()
        host = parsed.hostname.encode("idna").decode("ascii").lower()
        if scheme != "https" and not (scheme == "http" and host in {"localhost", "127.0.0.1", "::1"}):
            raise ValueError
        port = parsed.port
        if port is not None and not 0 < port < 65536:
            raise ValueError
        rendered_host = f"[{host}]" if ":" in host else host
        if port is not None and port != (443 if scheme == "https" else 80):
            rendered_host += f":{port}"
        return f"{scheme}://{rendered_host}"
    except (ValueError, UnicodeError, AttributeError):
        raise ProviderError("Provider URL must be an HTTPS origin without credentials, path, query, or fragment.") from None


def _same_origin(url: str, origin: str) -> bool:
    try:
        parsed = urllib.parse.urlsplit(url)
        if parsed.username is not None or parsed.password is not None or parsed.query or parsed.fragment:
            return False
        return normalize_base_url(urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, "", "", ""))) == origin
    except (ProviderError, ValueError):
        return False


class _ExplicitHTTPSProxy(urllib.request.ProxyHandler):
    """A selected profile route must not fall back to direct access via NO_PROXY."""

    def proxy_open(self, req, proxy, type):
        parsed = urllib.parse.urlsplit(proxy)
        if type != "https" or req.type != "https" or parsed.scheme != "http" or not parsed.hostname or not parsed.port:
            raise ProviderError("Invalid provider proxy.")
        req.set_proxy(f"{parsed.hostname}:{parsed.port}", "http")
        if parsed.username and parsed.password:
            user = urllib.parse.unquote(parsed.username)
            password = urllib.parse.unquote(parsed.password)
            auth = base64.b64encode(f"{user}:{password}".encode()).decode("ascii")
            # HTTPSHandler moves this to the CONNECT tunnel, never the origin.
            req.add_unredirected_header("Proxy-Authorization", "Basic " + auth)


class _OriginRedirect(urllib.request.HTTPRedirectHandler):
    def __init__(self, origin: str):
        self.origin = origin

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Never follow an account read to a same-origin action or download.
        allowed = _same_origin(newurl, self.origin)
        from_account = urllib.parse.urlsplit(req.full_url).path.rstrip("/") == "/user"
        target = urllib.parse.urlsplit(newurl).path if allowed else ""
        if not allowed or (from_account and target not in {"/user", "/user/"}):
            if fp is not None:
                fp.close()
            if from_account and target.rstrip("/") == "/auth/login":
                raise AuthenticationError("Provider authentication is required.")
            raise ProviderError("Provider redirected outside the allowed origin or page.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class _HostCookiePolicy(http.cookiejar.DefaultCookiePolicy):
    def __init__(self, host: str):
        super().__init__()
        self.host = host

    def set_ok(self, cookie, request):
        return cookie.domain.lstrip(".").lower() == self.host and super().set_ok(cookie, request)

    def return_ok(self, cookie, request):
        request_host = urllib.parse.urlsplit(request.full_url).hostname
        return request_host == self.host and cookie.domain.lstrip(".").lower() == self.host and super().return_ok(cookie, request)


class _Node:
    def __init__(self, tag: str, attrs: dict[str, str | None], parent: _Node | None = None):
        self.tag, self.attrs, self.parent = tag, attrs, parent
        self.children: list[_Node | str] = []

    def child_with_class(self, name: str) -> _Node | None:
        for child in self.children:
            if isinstance(child, _Node) and name in (child.attrs.get("class") or "").split():
                return child
        return None

    def text(self) -> str:
        parts: list[str] = []
        stack: list[_Node | str] = list(reversed(self.children))
        while stack:
            child = stack.pop()
            if isinstance(child, str):
                parts.append(child)
            elif child.tag not in {"script", "style", "noscript"}:
                stack.extend(reversed(child.children))
        return " ".join(" ".join(parts).split())


class _Page(HTMLParser):
    def __init__(self, html: str):
        super().__init__(convert_charrefs=True)
        self.root = _Node("document", {})
        self.stack = [self.root]
        self.nodes: list[_Node] = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        if len(self.nodes) >= 50000 or len(self.stack) >= 256:
            raise ProviderError("Provider page exceeds the supported complexity.")
        node = _Node(tag, dict(attrs), self.stack[-1])
        self.nodes.append(node)
        self.stack[-1].children.append(node)
        if tag not in _VOID_TAGS:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if self.stack[-1].tag == tag and tag not in _VOID_TAGS:
            self.stack.pop()

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index].tag == tag:
                del self.stack[index:]
                return

    def handle_data(self, data):
        if self.stack[-1].tag not in {"script", "style", "noscript"}:
            self.stack[-1].children.append(data)

    def login_form(self) -> bool:
        return any(n.tag == "input" and (n.attrs.get("type") or "").lower() == "password" for n in self.nodes)

    def captcha_required(self) -> bool:
        for node in self.nodes:
            marker = " ".join(str(node.attrs.get(key) or "") for key in ("class", "id", "name")).lower()
            if node.attrs.get("data-sitekey") or any(token in marker for token in ("cf-turnstile", "g-recaptcha", "h-captcha", "geetest")):
                return True
        return False

    def csrf_fields(self) -> dict[str, str]:
        result = {}
        for node in self.nodes:
            name = node.attrs.get("name") or ""
            if node.tag == "input" and (node.attrs.get("type") or "").lower() == "hidden" and ("csrf" in name.lower() or name == "_token"):
                value = node.attrs.get("value") or ""
                if not re.fullmatch(r"[A-Za-z0-9_\-\[\]]{1,80}", name) or not value or len(value) > 4096:
                    raise ProviderError("Provider supplied an unsupported CSRF field.")
                result[name] = value
        return result

    @staticmethod
    def _link_path(href: str, origin: str) -> str | None:
        try:
            parsed = urllib.parse.urlsplit(urllib.parse.urljoin(origin + "/", href))
            candidate_origin = urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, "", "", ""))
            if normalize_base_url(candidate_origin) != origin:
                return None
            return parsed.path.rstrip("/")
        except (ValueError, ProviderError):
            return None

    def greeting_emails(self, origin: str) -> set[str]:
        """Read only identity greetings tied to this origin's account-home link."""
        emails = set()
        for node in self.nodes:
            if node.tag != "a" or self._link_path(node.attrs.get("href") or "", origin) != "/user":
                continue
            match = re.fullmatch(r"Hi\s*[,，]\s*([^\s<>@]{1,128}@[^\s<>@]{1,253})", node.text(), re.I)
            if match:
                emails.add(match[1].casefold())
        return emails

    def dashboard(self, origin: str) -> bool:
        if self.login_form():
            return False
        links = set()
        for node in self.nodes:
            if node.tag == "a":
                href = node.attrs.get("href") or ""
                path = self._link_path(href, origin)
                if path is not None:
                    links.add(path)
        if links.intersection({"/user/logout", "/auth/logout"}):
            return True
        return bool(self.greeting_emails(origin)) and len(links.intersection({"/user/profile", "/user/code", "/user/node", "/user/edit"})) >= 2


def _number(text: str, unit_pattern: str) -> str | None:
    match = re.search(r"(?<![\w.])([0-9]{1,12}(?:\.[0-9]{1,6})?)\s*(" + unit_pattern + r")(?![A-Za-z])", text, re.I)
    return f"{match[1]} {match[2]}" if match else None


def _independent_card(node: _Node) -> bool:
    classes = set((node.attrs.get("class") or "").lower().split())
    return node.tag == "article" or bool(classes.intersection({"card", "panel", "widget", "stat-card", "dashboard-metric"}))


def _foreign_card_content(candidate: _Node, heading: _Node) -> bool:
    ancestors = set()
    ancestor: _Node | None = heading
    while ancestor:
        ancestors.add(ancestor)
        ancestor = ancestor.parent
    stack = list(candidate.children)
    while stack:
        child = stack.pop()
        if isinstance(child, str):
            continue
        if child is not heading and (child.tag in _HEADING_TAGS or child.attrs.get("role") == "heading"):
            return True
        if child not in ancestors and _independent_card(child):
            return True
        stack.extend(child.children)
    return False


def _traffic_summary(text: str) -> str | None:
    remaining = re.match(r"\s*[:：]?\s*" + _TRAFFIC_AMOUNT, text, re.I)
    if not remaining:
        return None
    parts = [f"{remaining[1]} {remaining[2]}"]
    used = re.search(r"已消耗\s*[:：]?\s*" + _TRAFFIC_AMOUNT, text, re.I)
    if used:
        parts.append(f"已消耗 {used[1]} {used[2]}")
    reset = re.search(r"下月\s*([0-9]{1,2})\s*号重置", text)
    if reset:
        parts.append("下月" + reset[1] + "号重置")
    return "；".join(parts)


def _summary(page: _Page) -> dict[str, str | None]:
    result: dict[str, str | None] = {key: None for key in ("balance", "membership", "relay_traffic", "direct_traffic", "usage_time")}
    for node in page.nodes:
        label = node.text() if node.tag in _HEADING_TAGS or node.attrs.get("role") == "heading" else ""
        if label not in _HEADINGS:
            continue
        card = node.parent
        text = ""
        for _ in range(5):
            if card is None or card.tag in {"document", "body", "html"}:
                break
            candidate = card.text()
            if len(candidate) > 1200 or _foreign_card_content(card, node):
                break
            if re.search(r"\d", candidate.replace(label, "", 1)):
                text = candidate.replace(label, "", 1).strip()
                break
            if _independent_card(card):
                break
            card = card.parent
        if not text:
            continue
        if label in {"账户余额", "钱包余额"}:
            match = re.search(r"[¥￥]\s*([0-9]{1,12}(?:\.[0-9]{1,6})?)", text)
            if match:
                result["balance"] = "¥" + match[1]
        elif label in {"会员时长", "会员信息"}:
            parts = []
            days = _number(text, "天")
            if days:
                parts.append(days)
            plan = re.search(r"(?<![A-Za-z0-9])V[0-9]{1,3}(?:[-－][\u4e00-\u9fff]{1,12})?", text, re.I)
            if plan:
                parts.append(plan[0])
            expires = re.search(r"\b([0-9]{4}-[0-9]{2}-[0-9]{2})\s*过期", text)
            if expires:
                parts.append(expires[1] + " 过期")
            if parts:
                result["membership"] = "；".join(parts)
        elif label in {"剩余中继+专线流量", "剩余直连流量"}:
            key = "relay_traffic" if label == "剩余中继+专线流量" else "direct_traffic"
            if key == "relay_traffic" and card:
                # XMRth nests the direct quota inside the relay card's actions.
                # Never read a missing relay amount from the collapsed panel.
                overview = card.child_with_class("relay-overview")
                actions = card.child_with_class("traffic-actions")
                if overview or actions:
                    text = overview.text() if overview else ""
                readout = actions.child_with_class("direct-traffic-readout") if actions else None
                if readout:
                    direct = re.match(r"剩余直连(?:流量)?(.*)", readout.text())
                    if direct and (summary := _traffic_summary(direct[1])):
                        result["direct_traffic"] = summary
            if summary := _traffic_summary(text):
                result[key] = summary
    for node in page.nodes:
        if node.tag == "dt" and node.text() == "上次使用时间" and node.parent:
            siblings = node.parent.children
            index = siblings.index(node)
            for candidate in siblings[index + 1:]:
                if isinstance(candidate, _Node):
                    if candidate.tag == "dd":
                        match = re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\s+[0-9]{2}:[0-9]{2}:[0-9]{2}", candidate.text())
                        if match:
                            result["usage_time"] = match[0]
                    break
    return result


@dataclass(frozen=True, slots=True)
class SubscriptionLinks:
    """Sensitive copy targets for in-process use. Do not log or serialize the URLs."""

    primary: str = field(repr=False)
    backup: str | None = field(default=None, repr=False)

    def summary(self) -> dict[str, bool]:
        return {"authenticated": True, "primary_available": True, "backup_available": self.backup is not None}


def _neo_link(page: _Page, menu: str) -> str | None:
    candidates = [
        node.attrs["data-clipboard-text"] for node in page.nodes
        if node.tag == "button" and node.parent and node.parent.attrs.get("aria-labelledby") == menu
        and "data-clipboard-text" in node.attrs
    ]
    if not candidates:
        return None
    if len(candidates) != 1:
        raise ProviderError("Ambiguous Clash Neo subscription button.")
    value = candidates[0] or ""
    try:
        if len(value) > 4096 or re.search(r"[\s\\\x00-\x1f\x7f]", value):
            raise ValueError
        parsed = urllib.parse.urlsplit(value)
        params = urllib.parse.parse_qs(parsed.query, keep_blank_values=True, max_num_fields=16)
        if (parsed.scheme != "https" or not re.fullmatch(r"(?:[a-zA-Z0-9-]+\.)*xmrth\.(?:one|lol)", parsed.netloc)
                or parsed.fragment or not re.fullmatch(r"/[A-Za-z0-9_-]+/[A-Za-z0-9_-]+", parsed.path)
                or params.get("clash") != ["1"] or params.get("neo") != ["1"]):
            raise ValueError
    except ValueError:
        raise ProviderError("Invalid Clash Neo subscription button.") from None
    return value


class SSPanelClient:
    """An origin-scoped SSPanel client; credentials and cookies have no repr output."""

    def __init__(self, base_url: str = "https://xmrth.lol", timeout: float = 20,
                 cookies: list[dict] | None = None, *, https_proxy: str | None = None):
        self.base_url = normalize_base_url(base_url)
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not 0 < timeout <= 120:
            raise ProviderError("Provider timeout must be between zero and 120 seconds.")
        self.timeout = timeout
        self._host = urllib.parse.urlsplit(self.base_url).hostname or ""
        self._cookies = http.cookiejar.CookieJar(_HostCookiePolicy(self._host))
        if cookies is not None:
            self._import_cookies(cookies)
        handlers = [urllib.request.HTTPCookieProcessor(self._cookies), _OriginRedirect(self.base_url)]
        if https_proxy:
            handlers.append(_ExplicitHTTPSProxy({"https": https_proxy}))
        self._opener = urllib.request.build_opener(*handlers)

    def _import_cookies(self, cookies: list[dict]) -> None:
        try:
            if not isinstance(cookies, list) or len(cookies) > 200:
                raise ValueError
            for item in cookies:
                if not isinstance(item, dict):
                    raise ValueError
                name, value = item["name"], item["value"]
                domain, path = item.get("domain", self._host), item.get("path", "/")
                if not isinstance(name, str) or not re.fullmatch(r"[!#$%&'*+.^_`|~0-9A-Za-z-]{1,256}", name):
                    raise ValueError
                if not isinstance(value, str) or len(value) > 8192 or re.search(r"[\x00-\x1f\x7f]", value):
                    raise ValueError
                if not isinstance(domain, str) or domain.lstrip(".").lower() != self._host:
                    raise ValueError
                if not isinstance(path, str) or not path.startswith("/") or len(path) > 2048 or re.search(r"[\x00-\x1f\x7f]", path):
                    raise ValueError
                expires = item.get("expires")
                if expires is not None and (isinstance(expires, bool) or not isinstance(expires, (int, float))):
                    raise ValueError
                if expires is not None:
                    expires = int(expires)
                    if expires <= time.time():
                        continue
                rest = item.get("rest", {})
                if not isinstance(rest, dict) or len(rest) > 20 or any(not isinstance(k, str) or len(k) > 100 or (v is not None and (not isinstance(v, str) or len(v) > 2048)) for k, v in rest.items()):
                    raise ValueError
                self._cookies.set_cookie(http.cookiejar.Cookie(
                    version=0, name=name, value=value, port=None, port_specified=False,
                    domain=domain.lower(), domain_specified=bool(item.get("domain_specified", domain.startswith("."))),
                    domain_initial_dot=domain.startswith("."), path=path, path_specified=True,
                    secure=bool(item.get("secure", True)), expires=expires,
                    discard=bool(item.get("discard", expires is None)), comment=None, comment_url=None, rest=dict(rest), rfc2109=False,
                ))
        except (KeyError, ValueError, TypeError, OverflowError):
            raise ProviderError("Stored provider session is invalid.") from None

    def export_cookies(self) -> list[dict]:
        return [
            {"name": c.name, "value": c.value, "domain": c.domain, "domain_specified": c.domain_specified,
             "domain_initial_dot": c.domain_initial_dot, "path": c.path, "secure": c.secure,
             "expires": c.expires, "discard": c.discard, "rest": dict(c._rest)}
            for c in self._cookies if not c.is_expired() and c.domain.lstrip(".").lower() == self._host
        ]

    def _request(self, path: str, data: bytes | None = None) -> tuple[bytes, str]:
        url = self.base_url + path
        headers = {"User-Agent": "ChatClash/SSPanel", "Accept": "application/json, text/html;q=0.9"}
        if data is not None:
            headers.update({"Content-Type": "application/x-www-form-urlencoded; charset=UTF-8", "Origin": self.base_url,
                            "Referer": self.base_url + ("/auth/login" if path == "/auth/login" else "/user"),
                            "X-Requested-With": "XMLHttpRequest"})
        request = urllib.request.Request(url, data=data, headers=headers)
        try:
            with self._opener.open(request, timeout=self.timeout) as response:
                final_url = response.geturl()
                if not _same_origin(final_url, self.base_url):
                    raise ProviderError("Provider redirected outside the allowed origin.")
                body = response.read(MAX_BODY_BYTES + 1)
                if len(body) > MAX_BODY_BYTES:
                    raise ProviderError("Provider response exceeds the supported size.")
                return body, final_url
        except urllib.error.HTTPError as exc:
            exc.close()
            if exc.code in {401, 403}:
                raise AuthenticationError("Provider authentication or browser verification is required.") from None
            raise ProviderError("Provider rejected the request.") from None
        except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException):
            raise ProviderError("Provider connection failed.") from None

    def _json(self, path: str, data: bytes) -> dict[str, Any]:
        body, final_url = self._request(path, data)
        if path != "/auth/login" and urllib.parse.urlsplit(final_url).path.rstrip("/") in {"/auth/login", "/auth/register"}:
            raise AuthenticationError("Provider authentication is required.")
        try:
            result = json.loads(body)
            if not isinstance(result, dict):
                raise ValueError
            return result
        except (ValueError, UnicodeError, RecursionError):
            raise ProviderError("Provider returned an unsupported response; browser verification may be required.") from None

    def _dashboard(self) -> _Page | None:
        body, url = self._request("/user")
        if urllib.parse.urlsplit(url).path.rstrip("/") != "/user":
            return None
        page = _Page(body.decode("utf-8", "replace"))
        return page if page.dashboard(self.base_url) else None

    def login(self, email: str, password: str, otp: str | None = None) -> dict:
        if not isinstance(email, str) or not email.strip() or len(email) > 512 or not isinstance(password, str) or not password or len(password) > 4096:
            raise AuthenticationError("Provider email and password are required.")
        if otp is not None and (not isinstance(otp, str) or not re.fullmatch(r"[0-9]{4,16}", otp)):
            raise AuthenticationError("Provider two-factor code must contain digits only.")
        body, _ = self._request("/auth/login")
        page = _Page(body.decode("utf-8", "replace"))
        if page.captcha_required():
            raise AuthenticationError("Provider requires browser verification; complete it in the browser.")
        if not page.login_form():
            raise AuthenticationError("Provider did not return a supported login form; browser verification may be required.")
        data = page.csrf_fields()
        data.update({"email": email.strip(), "passwd": password, "code": otp or "", "remember_me": "on"})
        result = self._json("/auth/login", urllib.parse.urlencode(data).encode("utf-8"))
        if result.get("ret") not in (1, "1"):
            message = str(result.get("msg", ""))[:1000]
            if re.search(r"captcha|geetest|turnstile|人机|图形验证|滑块", message, re.I):
                raise AuthenticationError("Provider requires browser verification; complete it in the browser.")
            raise AuthenticationError("Provider login failed. Check credentials or two-factor code.")
        dashboard = self._dashboard()
        if dashboard is None:
            raise AuthenticationError("Provider login did not establish an authenticated session.")
        if any(identity != email.strip().casefold() for identity in dashboard.greeting_emails(self.base_url)):
            raise AuthenticationError("Provider login established a session for a different account.")
        return {"authenticated": True, "base_url": self.base_url}

    def status(self) -> dict:
        try:
            authenticated = self._dashboard() is not None
        except AuthenticationError:
            authenticated = False
        return {"authenticated": authenticated, "base_url": self.base_url}

    def account(self) -> dict:
        page = self._dashboard()
        if page is None:
            raise AuthenticationError("Provider authentication is required.")
        return {"authenticated": True, "base_url": self.base_url, **_summary(page)}

    def subscription_links(self, *, expected_email: str | None = None) -> SubscriptionLinks:
        """Read XMRth's authenticated copy buttons, without visiting their targets."""
        if self.base_url != "https://xmrth.lol":
            raise ProviderError("Subscription discovery is supported only for XMRth.")
        page = self._dashboard()
        if page is None:
            raise AuthenticationError("Provider authentication is required.")
        if expected_email and any(email != expected_email.strip().casefold() for email in page.greeting_emails(self.base_url)):
            raise AuthenticationError("Provider session belongs to a different account.")
        primary = _neo_link(page, "neo-subscription-menu")
        if primary is None:
            raise ProviderError("Missing primary Clash Neo subscription button.")
        backup = _neo_link(page, "neo-backup-subscription-menu")
        return SubscriptionLinks(primary=primary, backup=backup)

    def checkin(self) -> dict:
        if self._dashboard() is None:
            raise AuthenticationError("Provider authentication is required.")
        result = self._json("/user/checkin", b"")
        message = result.get("msg", "")
        ret = result.get("ret")
        failure = "Provider check-in failed; no successful check-in was confirmed."
        # JSON booleans compare equal to 0 and 1 in Python.
        if type(ret) not in (int, str) or ret not in (0, 1, "0", "1") or not isinstance(message, str) or len(message) > 1000:
            raise ProviderError(failure)
        if re.search(r"未签到|未成功|尚未|没有签到|不[能可]签到|失败|错误|异常|无效|过期|未知|"
                     r"not\s+(?:already|checked|signed)|fail|error|denied", message, re.I):
            raise ProviderError(failure)
        if re.search(r"^(?:您|你)?(?:今天|今日|本日)?(?:您|你)?已(?:经)?(?:完成|成功)?签到|"
                     r"^(?:you(?:'ve| have)?\s+)?already\s+(?:checked|signed)[ -]?in\b", message.strip(), re.I):
            return {"ok": True, "status": "already_checked_in", "message": "今日已签到"}
        if ret in (1, "1"):
            reward = re.search(r"(?:获得|增加|奖励)(?:了)?\s*" + _TRAFFIC_AMOUNT, message, re.I)
            safe_message = "签到成功" + (f"，获得 {reward[1]} {reward[2]} 流量" if reward else "")
            return {"ok": True, "status": "checked_in", "message": safe_message}
        raise ProviderError(failure)


__all__ = ["ProviderError", "AuthenticationError", "SSPanelClient", "SubscriptionLinks", "normalize_base_url"]
