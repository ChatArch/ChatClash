"""Preflight and ordered single-machine setup for the CLI and Python callers."""

from __future__ import annotations

import os
import platform
import shutil
import socket
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import urlsplit

from .chatenv_store import read_operator_config, write_operator_config
from .mihomo import (
    daemon_unit_path,
    daemon_unit_text,
    engine_path,
    get_mihomo_status,
    install_daemon_unit,
    install_mihomo,
    start_mihomo,
    systemctl_user,
    validate_mihomo_config,
)
from .paths import default_local_config, http_port, initialize_home, proxy_host, read_local_config
from .subscription import update_subscription_config, validate_listener_security
from .utils import load_yaml_file


@dataclass(frozen=True)
class SetupPlan:
    home: Path
    local_config: dict[str, Any]
    subscription_url: str | None
    proxy_auth: str | None
    subconverter_url: str | None
    initialize: bool
    install_engine: bool
    install_daemon: bool
    daemon: bool
    no_start: bool

    def summary_lines(self) -> list[str]:
        converter = self.subconverter_url or "<not set>"
        if self.subconverter_url:
            parsed = urlsplit(self.subconverter_url)
            if parsed.username or parsed.password or parsed.query or parsed.fragment or parsed.path not in {"", "/"}:
                converter = "present"
        return [
            f"CHATCLASH_HOME: {self.home}",
            f"CHATCLASH_SUBSCRIPTION_URL: {'present' if self.subscription_url else '<not set>'}",
            f"CHATCLASH_PROXY_AUTH: {'present' if self.proxy_auth else '<not set>'}",
            f"CHATCLASH_SUBCONVERTER_URL: {converter}",
        ]

    def plan_lines(self) -> list[str]:
        lines = [
            "plan:",
            f"  local config: {'initialize missing files' if self.initialize else 'preserve existing config'}",
            f"  Mihomo: {'install missing binary' if self.install_engine else 'reuse installed binary'}",
            f"  Linux user service: {'install' if self.install_daemon else 'reuse' if self.daemon else 'not requested'}",
            "  subscription: refresh and validate subscription",
            f"  runtime: {'leave stopped (--no-start)' if self.no_start else 'start after validation'}",
        ]
        if not self.subscription_url:
            lines.append("  required input: CHATCLASH_SUBSCRIPTION_URL (missing)")
        return lines


def _valid_url(value: str | None, name: str) -> None:
    if not value:
        return
    try:
        parsed = urlsplit(value)
        valid = parsed.scheme in {"http", "https"} and bool(parsed.hostname)
    except ValueError:
        valid = False
    if not valid:
        raise ValueError(f"{name} must be an HTTP(S) URL")


def plan_setup(
    *,
    home: str | Path | None = None,
    subscription_url: str | None = None,
    proxy_auth: str | None = None,
    subconverter_url: str | None = None,
    no_start: bool = False,
    daemon: bool | None = None,
) -> SetupPlan:
    """Read the effective configuration and compute an entirely read-only plan."""
    system = platform.system().lower()
    if system not in {"linux", "windows"}:
        raise ValueError("setup supports Linux and Windows only")
    effective = read_operator_config()
    root = Path(home or effective.home or "").expanduser().resolve()
    subscription_url = subscription_url if subscription_url is not None else effective.subscription_url
    proxy_auth = proxy_auth if proxy_auth is not None else effective.proxy_auth
    subconverter_url = subconverter_url if subconverter_url is not None else effective.subconverter_url
    _valid_url(subscription_url, "CHATCLASH_SUBSCRIPTION_URL")
    _valid_url(subconverter_url, "CHATCLASH_SUBCONVERTER_URL")
    if proxy_auth and (":" not in proxy_auth or not all(proxy_auth.split(":", 1))):
        raise ValueError("CHATCLASH_PROXY_AUTH must be user:password")
    config_path = root / "config.yaml"
    config = default_local_config(home=root)
    if config_path.exists():
        try:
            stored = load_yaml_file(config_path)
        except Exception:
            raise ValueError("invalid local config YAML") from None
        if not isinstance(stored, dict):
            raise ValueError("local config must be a YAML object")
        config.update(stored)
    binary = engine_path(config)
    use_daemon = (system == "linux" and not no_start) if daemon is None else bool(daemon and system == "linux")
    if system == "linux" and not use_daemon and not no_start:
        raise ValueError("--no-daemon requires --no-start on Linux")
    return SetupPlan(
        home=root,
        local_config=config,
        subscription_url=subscription_url,
        proxy_auth=proxy_auth,
        subconverter_url=subconverter_url,
        initialize=not config_path.exists(),
        install_engine=not binary.is_file(),
        install_daemon=use_daemon and not daemon_unit_path().exists(),
        daemon=use_daemon,
        no_start=no_start,
    )


@contextmanager
def _effective_env(plan: SetupPlan) -> Iterator[None]:
    updates = {
        "CHATCLASH_HOME": str(plan.home),
        "CHATCLASH_SUBSCRIPTION_URL": plan.subscription_url,
        "CHATCLASH_PROXY_AUTH": plan.proxy_auth,
        "CHATCLASH_SUBCONVERTER_URL": plan.subconverter_url,
    }
    before = {key: os.environ.get(key) for key in updates}
    try:
        for key, value in updates.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        yield
    finally:
        for key, value in before.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def runtime_running(**_: object) -> bool:
    if get_mihomo_status()["running"] == "yes":
        return True
    try:
        with socket.create_connection(("127.0.0.1", http_port(read_local_config())), timeout=0.1):
            return True
    except OSError:
        return False


def wait_runtime_ready(*, timeout: float = 10.0) -> None:
    """Require an active managed runtime and its HTTP listener before success."""
    config = read_local_config()
    endpoint = (proxy_host(config), http_port(config))
    deadline = time.monotonic() + timeout
    while True:
        if get_mihomo_status()["running"] == "yes":
            try:
                with socket.create_connection(endpoint, timeout=0.1):
                    return
            except OSError:
                pass
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise RuntimeError("Mihomo did not become ready; inspect clash mihomo status and logs")
        time.sleep(min(0.1, remaining))


def run_setup(plan: SetupPlan) -> list[str]:
    """Execute a validated plan, stopping at the first failed step."""
    if not plan.subscription_url:
        raise ValueError("CHATCLASH_SUBSCRIPTION_URL is required; provide --url-env or run interactively")
    with _effective_env(plan):
        if runtime_running():
            raise RuntimeError("Mihomo is already running; stop it explicitly before setup")
        validate_listener_security(plan.local_config)
        if plan.daemon:
            if shutil.which("systemctl") is None:
                raise RuntimeError("systemctl --user is required for Linux setup; use --no-start to configure only")
            systemctl_user("show-environment")
            unit = daemon_unit_path()
            if plan.install_daemon and unit.exists():
                raise RuntimeError("Linux user service appeared after planning; rerun setup")
            if not plan.install_daemon and unit.read_text(encoding="utf-8") != daemon_unit_text():
                raise RuntimeError("existing Linux user service differs from this runtime; inspect it before setup")
        write_operator_config(
            home=str(plan.home),
            subscription_url=plan.subscription_url,
            proxy_auth=plan.proxy_auth,
            subconverter_url=plan.subconverter_url,
        )
        steps: list[str] = []
        if plan.initialize:
            initialize_home(home=plan.home)
            steps.append("initialized local config")
        if plan.install_engine:
            install_mihomo(daemon=False)
            steps.append("installed Mihomo")
        if plan.install_daemon:
            install_daemon_unit()
            steps.append("installed Linux user service")
        try:
            result = update_subscription_config()
        except Exception:
            raise RuntimeError("subscription refresh or validation failed; check configuration and network") from None
        if not result.get("validated"):
            raise RuntimeError("subscription update did not validate the candidate config")
        steps.append("refreshed and validated subscription")
        try:
            validate_mihomo_config()
        except Exception:
            raise RuntimeError("active Mihomo config validation failed") from None
        steps.append("validated active config")
        if not plan.no_start:
            start_mihomo()
            wait_runtime_ready()
            steps.append("started runtime and verified HTTP listener")
        else:
            steps.append("runtime not started (--no-start)")
        return steps
