"""The setup API keeps preflight and execution separate."""

from pathlib import Path

import pytest
from click.testing import CliRunner
from chatenv import EnvStore, get_paths

from chatclash.config import ChatClashConfig
from chatclash.cli import main
from chatclash import setup


@pytest.fixture(autouse=True)
def linux_platform(monkeypatch):
    monkeypatch.setattr(setup.platform, "system", lambda: "Linux")


def test_plan_is_read_only_and_redacts_existing_secrets(tmp_path, monkeypatch):
    store = EnvStore(get_paths().envs_dir)
    store.save_active(ChatClashConfig, {
        "CHATCLASH_SUBSCRIPTION_URL": "https://example.invalid/canary-secret-fragment",
        "CHATCLASH_PROXY_AUTH": "canary-user:canary-password",
        "CHATCLASH_SUBCONVERTER_URL": "http://127.0.0.1:25500",
    })
    monkeypatch.setattr(setup, "install_mihomo", lambda **kw: pytest.fail("install ran"))
    monkeypatch.setattr(setup, "write_operator_config", lambda **kw: pytest.fail("write ran"))
    monkeypatch.setattr(setup, "update_subscription_config", lambda **kw: pytest.fail("network ran"))
    monkeypatch.setattr(setup, "start_mihomo", lambda **kw: pytest.fail("process ran"))
    result = CliRunner().invoke(main, ["setup", "--dry-run", "-I"])
    assert result.exit_code == 0, result.output
    assert "CHATCLASH_SUBSCRIPTION_URL: present" in result.output
    assert "CHATCLASH_PROXY_AUTH: present" in result.output
    assert "canary-secret-fragment" not in result.output
    assert "canary-user" not in result.output
    assert "canary-password" not in result.output
    assert "refresh and validate subscription" in result.output
    assert not (get_paths().home_dir / "chatclash").exists()


def test_missing_subscription_noninteractive_fails_before_writes():
    result = CliRunner().invoke(main, ["setup", "-I"])
    assert result.exit_code != 0
    assert "CHATCLASH_SUBSCRIPTION_URL" in result.output
    assert not (get_paths().home_dir / "chatclash").exists()


def test_dry_run_reports_missing_input_without_prompt_or_mutation():
    result = CliRunner().invoke(main, ["setup", "--dry-run", "-I"])
    assert result.exit_code == 0, result.output
    assert "required input: CHATCLASH_SUBSCRIPTION_URL (missing)" in result.output
    assert not (get_paths().home_dir / "chatclash").exists()


def test_missing_subscription_without_tty_fails_before_writes():
    result = CliRunner().invoke(main, ["setup"])
    assert result.exit_code != 0
    assert "CHATCLASH_SUBSCRIPTION_URL" in result.output
    assert not (get_paths().home_dir / "chatclash").exists()


def test_explicit_then_process_then_profile_precedence(monkeypatch):
    store = EnvStore(get_paths().envs_dir)
    store.save_active(ChatClashConfig, {"CHATCLASH_SUBSCRIPTION_URL": "https://example.invalid/profile"})
    assert setup.plan_setup().subscription_url == "https://example.invalid/profile"
    monkeypatch.setenv("CHATCLASH_SUBSCRIPTION_URL", "https://example.invalid/process")
    assert setup.plan_setup().subscription_url == "https://example.invalid/process"
    assert setup.plan_setup(subscription_url="https://example.invalid/explicit").subscription_url == "https://example.invalid/explicit"


@pytest.mark.parametrize("running,listener_open,ready", [(True, True, True), (False, True, False), (True, False, False)])
def test_readiness_requires_both_runtime_and_real_tcp_listener(monkeypatch, running, listener_open, ready):
    import socket
    listener = socket.socket()
    try:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        if listener_open:
            listener.listen(1)
        else:
            listener.close()
        monkeypatch.setattr(setup, "read_local_config", lambda: {"proxy_host": "127.0.0.1", "http_port": port})
        monkeypatch.setattr(setup, "get_mihomo_status", lambda: {"running": "yes" if running else "no"})
        if ready:
            setup.wait_runtime_ready(timeout=0)
        else:
            with pytest.raises(RuntimeError, match="did not become ready"):
                setup.wait_runtime_ready(timeout=0)
    finally:
        listener.close()


def test_setup_fails_if_started_runtime_never_becomes_ready(monkeypatch):
    monkeypatch.setattr(setup.platform, "system", lambda: "Windows")
    monkeypatch.setenv("CHATCLASH_SUBSCRIPTION_URL", "https://example.invalid/ready-check")
    monkeypatch.setattr(setup, "runtime_running", lambda: False)
    monkeypatch.setattr(setup, "install_mihomo", lambda **kw: None)
    monkeypatch.setattr(setup, "update_subscription_config", lambda: {"validated": True})
    monkeypatch.setattr(setup, "validate_mihomo_config", lambda: None)
    monkeypatch.setattr(setup, "start_mihomo", lambda: None)

    def not_ready():
        raise RuntimeError("runtime did not become ready")

    monkeypatch.setattr(setup, "wait_runtime_ready", not_ready, raising=False)
    with pytest.raises(RuntimeError, match="did not become ready"):
        setup.run_setup(setup.plan_setup())


def test_ordered_setup_and_preserved_existing_local_config(monkeypatch, tmp_path):
    monkeypatch.setattr(setup.platform, "system", lambda: "Windows")
    store = EnvStore(get_paths().envs_dir)
    store.save_active(ChatClashConfig, {"CHATCLASH_SUBSCRIPTION_URL": "https://example.invalid/canary"})
    local = get_paths().home_dir / "chatclash"
    local.mkdir(parents=True)
    (local / "config.yaml").write_text("http_port: 8088\n", encoding="utf-8")
    events = []
    monkeypatch.setattr(setup, "runtime_running", lambda **kw: False)
    monkeypatch.setattr(setup, "install_mihomo", lambda **kw: events.append("install"))
    monkeypatch.setattr(setup, "update_subscription_config", lambda **kw: events.append("update") or {"validated": True})
    monkeypatch.setattr(setup, "start_mihomo", lambda **kw: events.append("start"))
    monkeypatch.setattr(setup, "wait_runtime_ready", lambda: events.append("ready"))
    monkeypatch.setattr(setup, "validate_mihomo_config", lambda **kw: events.append("validate"))
    plan = setup.plan_setup(no_start=False, daemon=False)
    assert plan.initialize is False
    assert plan.local_config["http_port"] == 8088
    setup.run_setup(plan)
    assert events == ["install", "update", "validate", "start", "ready"]
    assert (local / "config.yaml").read_text(encoding="utf-8") == "http_port: 8088\n"


def test_failure_stops_later_steps(monkeypatch):
    store = EnvStore(get_paths().envs_dir)
    store.save_active(ChatClashConfig, {"CHATCLASH_SUBSCRIPTION_URL": "https://example.invalid/canary"})
    events = []
    monkeypatch.setattr(setup, "runtime_running", lambda **kw: False)
    monkeypatch.setattr(setup, "initialize_home", lambda **kw: events.append("init"))
    monkeypatch.setattr(setup, "install_mihomo", lambda **kw: events.append("install"))
    def fail(**kw):
        events.append("update")
        raise RuntimeError("canary update failure")
    monkeypatch.setattr(setup, "update_subscription_config", fail)
    monkeypatch.setattr(setup, "start_mihomo", lambda **kw: events.append("start"))
    plan = setup.plan_setup(no_start=True, daemon=False)
    with pytest.raises(RuntimeError, match="subscription refresh or validation failed"):
        setup.run_setup(plan)
    assert events == ["init", "install", "update"]


def test_running_and_unsupported_refuse_before_mutation(monkeypatch):
    store = EnvStore(get_paths().envs_dir)
    store.save_active(ChatClashConfig, {"CHATCLASH_SUBSCRIPTION_URL": "https://example.invalid/canary"})
    monkeypatch.setattr(setup.platform, "system", lambda: "Darwin")
    with pytest.raises(ValueError, match="Linux and Windows"):
        setup.plan_setup()
    monkeypatch.setattr(setup.platform, "system", lambda: "Linux")
    with pytest.raises(ValueError, match="--no-daemon requires --no-start"):
        setup.plan_setup(no_start=False, daemon=False)
    monkeypatch.setattr(setup, "runtime_running", lambda **kw: True)
    plan = setup.plan_setup(no_start=True, daemon=False)
    with pytest.raises(RuntimeError, match="already running"):
        setup.run_setup(plan)
    assert not (get_paths().home_dir / "chatclash").exists()


def test_clash_alias_uses_same_chatenv_storage():
    from chatenv.cli import cli as chatenv_cli
    store = EnvStore(get_paths().envs_dir)
    store.save_active(ChatClashConfig, {"CHATCLASH_SUBSCRIPTION_URL": "https://example.invalid/canary"})
    runner = CliRunner()
    for args in (["list", "-t", "clash"], ["cat", "-t", "clash"]):
        result = runner.invoke(chatenv_cli, args)
        assert result.exit_code == 0, result.output
    result = runner.invoke(chatenv_cli, ["set", "CHATCLASH_SUBCONVERTER_URL=http://127.0.0.1:25500", "-I"])
    assert result.exit_code == 0, result.output
    assert store.load_active(ChatClashConfig)["CHATCLASH_SUBCONVERTER_URL"] == "http://127.0.0.1:25500"
    assert not (get_paths().envs_dir / "clash").exists()


def test_cli_explicit_input_bypasses_invalid_lower_priority_source(monkeypatch):
    monkeypatch.setenv("CHATCLASH_SUBSCRIPTION_URL", "invalid-lower-priority-value")
    monkeypatch.setenv("SETUP_SUBSCRIPTION", "https://example.invalid/selected")
    result = CliRunner().invoke(main, ["setup", "--url-env", "SETUP_SUBSCRIPTION", "--dry-run", "-I"])
    assert result.exit_code == 0, result.output
    assert "invalid-lower-priority-value" not in result.output


def test_no_start_default_does_not_require_or_install_systemd():
    plan = setup.plan_setup(no_start=True)
    assert plan.daemon is False
    assert plan.install_daemon is False


def test_converter_summary_masks_all_url_credentials(monkeypatch):
    monkeypatch.setenv("CHATCLASH_SUBCONVERTER_URL", "https://canary-user:canary-password@example.invalid/path?token=canary-token")
    result = CliRunner().invoke(main, ["setup", "--dry-run", "-I"])
    assert result.exit_code == 0, result.output
    for fragment in ("canary-user", "canary-password", "canary-token"):
        assert fragment not in result.output


def test_missing_input_uses_hidden_chatstyle_prompts_and_existing_values_are_kept(monkeypatch):
    from types import SimpleNamespace
    import chatclash.cli as cli
    from chatstyle import resolve_command_inputs

    asked = []
    answers = iter(("https://example.invalid/hidden-subscription", "hidden-user:hidden-password"))

    def ask_text(prompt, *, default, password):
        asked.append((prompt, default, password))
        return next(answers)

    def interactive_inputs(**kwargs):
        return resolve_command_inputs(
            **kwargs,
            prompt_runtime_override=SimpleNamespace(ask_text=ask_text),
            interactive_resolver_override=lambda **unused: SimpleNamespace(
                force_interactive=True, can_prompt=True, need_prompt=True, interactive=True,
            ),
        )

    plans = []
    monkeypatch.setattr(cli, "resolve_command_inputs", interactive_inputs)
    monkeypatch.setattr(setup, "run_setup", lambda plan: plans.append(plan) or [])
    result = CliRunner().invoke(main, ["setup", "-i"])
    assert result.exit_code == 0, result.output
    assert len(asked) == 2
    assert all(default == "" and password for _, default, password in asked)
    assert plans[0].subscription_url == "https://example.invalid/hidden-subscription"
    for fragment in ("hidden-subscription", "hidden-user", "hidden-password"):
        assert fragment not in result.output

    EnvStore(get_paths().envs_dir).save_active(ChatClashConfig, {
        "CHATCLASH_SUBSCRIPTION_URL": plans[0].subscription_url,
        "CHATCLASH_PROXY_AUTH": plans[0].proxy_auth,
    })
    asked.clear()
    result = CliRunner().invoke(main, ["setup", "-i"])
    assert result.exit_code == 0, result.output
    assert asked == []
    assert plans[1].subscription_url == plans[0].subscription_url
    assert plans[1].proxy_auth == plans[0].proxy_auth
    for fragment in ("hidden-subscription", "hidden-user", "hidden-password"):
        assert fragment not in result.output
