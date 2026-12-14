"""Thin Click adapter for subscription-provider accounts."""

from __future__ import annotations

import json
import os
from pathlib import Path

import click
from chatstyle import CommandField, CommandSchema, add_interactive_option, resolve_command_inputs, resolve_interactive_mode

from .provider import AuthenticationError, ProviderError
from .provider_store import ProviderAccount

LOGIN_SCHEMA = CommandSchema(
    name="chatclash-provider-login",
    fields=(
        CommandField("email", "Provider email", required=True, sensitive=True,
                     missing_message="Missing provider email. Use --email-env, --credentials-file or -i."),
        CommandField("password", "Provider password", required=True, sensitive=True,
                     missing_message="Missing provider password. Use --password-env, --credentials-file or -i."),
    ),
)


def _output(result: dict, as_json: bool) -> None:
    if as_json:
        click.echo(json.dumps(result, ensure_ascii=False))
    else:
        for key, value in result.items():
            if isinstance(value, dict):
                value = json.dumps(value, ensure_ascii=False)
            click.echo(f"{key}: {value}")


def _account(ctx: click.Context) -> ProviderAccount:
    options = ctx.find_object(dict)
    return ProviderAccount(**options["provider"])


def _interactive(ctx: click.Context, value: bool | None) -> bool | None:
    return value if value is not None else ctx.find_object(dict).get("provider_interactive")


def _fail(exc: Exception, as_json: bool) -> None:
    # Never echo filesystem/network exception text or upstream response bodies.
    message = str(exc) if isinstance(exc, ProviderError) else "Provider operation failed; check configuration and connectivity."
    if as_json:
        _output({"ok": False, "error": "authentication" if isinstance(exc, AuthenticationError) else "provider", "message": message}, True)
        raise click.exceptions.Exit(1)
    raise click.ClickException(message) from None


def _env_value(name: str | None) -> str | None:
    if name is None:
        return None
    value = os.getenv(name)
    if not value:
        raise ProviderError("The explicitly selected credential environment variable is empty or unset.")
    return value


@click.group(name="provider")
@click.option("-e", "--env-profile", "profile", default="xmrth", show_default=True,
              help="Named ChatEnv account profile; never activates it globally.")
@click.option("--base-url", default=None, help="Provider HTTPS origin; defaults to selected profile or https://xmrth.lol.")
@click.option("--timeout", type=click.FloatRange(min=0, max=120, min_open=True), default=20, show_default=True)
@add_interactive_option
@click.pass_context
def provider_group(ctx: click.Context, profile: str, base_url: str | None, timeout: float, interactive: bool | None) -> None:
    """Log in to an SSPanel provider and manage its account session."""
    resolve_interactive_mode(interactive, auto_prompt_condition=False)
    ctx.ensure_object(dict)
    ctx.obj["provider"] = {"profile": profile, "base_url": base_url, "timeout": timeout}
    ctx.obj["provider_interactive"] = interactive


@provider_group.command(name="login")
@click.option("--credentials-file", type=click.Path(path_type=Path, exists=True, dir_okay=False),
              help="Import account/password fields from an existing dotenv file.")
@click.option("--email-env", default=None, help="Name of the environment variable containing the provider email.")
@click.option("--password-env", default=None, help="Name of the environment variable containing the password.")
@click.option("--otp-env", default=None, help="Name of the environment variable containing a current one-time code.")
@click.option("--no-save", is_flag=True, help="Verify login in memory; save neither credentials nor the session.")
@click.option("--json", "as_json", is_flag=True, help="Print a safe JSON result.")
@add_interactive_option
@click.pass_context
def login_command(ctx: click.Context, credentials_file: Path | None, email_env: str | None,
                  password_env: str | None, otp_env: str | None, no_save: bool, as_json: bool,
                  interactive: bool | None) -> None:
    """Establish a fresh session using account credentials."""
    try:
        account = _account(ctx)
        if credentials_file and (email_env or password_env):
            raise ProviderError("Use either a credentials file or credential environment variables.")
        imported = account.credentials_from_file(credentials_file) if credentials_file else {}
        # A replacement account must supply its own password; never pair it with
        # the old profile's password unless explicitly supplied for this login.
        email = imported.get("email") if credentials_file else (_env_value(email_env) or account.config.email)
        password = imported.get("password") if credentials_file else _env_value(password_env)
        if not credentials_file and password is None and email == account.config.email:
            password = account.config.password
        values = resolve_command_inputs(
            schema=LOGIN_SCHEMA,
            provided={"email": email, "password": password},
            interactive=_interactive(ctx, interactive),
            usage="Usage: chatclash provider [-e PROFILE] login [--credentials-file PATH] [-i|-I]",
        )
        result = account.login(values["email"], values["password"], otp=_env_value(otp_env), save=not no_save)
    except click.ClickException as exc:
        if as_json:
            _output({"ok": False, "error": "input", "message": exc.format_message()}, True)
            raise click.exceptions.Exit(1) from None
        raise
    except Exception as exc:
        _fail(exc, as_json)
    _output(result, as_json)


def _operation(ctx: click.Context, method: str, as_json: bool, interactive: bool | None) -> None:
    try:
        resolve_command_inputs(schema=CommandSchema(name="provider-operation"), provided={},
                               interactive=_interactive(ctx, interactive), usage="Usage: chatclash provider COMMAND [-i|-I]")
        result = getattr(_account(ctx), method)()
    except Exception as exc:
        _fail(exc, as_json)
    _output(result, as_json)


@provider_group.command(name="status")
@click.option("--json", "as_json", is_flag=True)
@add_interactive_option
@click.pass_context
def status_command(ctx: click.Context, as_json: bool, interactive: bool | None) -> None:
    """Verify the selected account's saved session online."""
    _operation(ctx, "status", as_json, interactive)


@provider_group.command(name="account")
@click.option("--json", "as_json", is_flag=True)
@add_interactive_option
@click.pass_context
def account_command(ctx: click.Context, as_json: bool, interactive: bool | None) -> None:
    """Read membership, balance and traffic quota summaries."""
    _operation(ctx, "account", as_json, interactive)


@provider_group.command(name="subscription")
@click.option("--json", "as_json", is_flag=True)
@add_interactive_option
@click.pass_context
def subscription_command(ctx: click.Context, as_json: bool, interactive: bool | None) -> None:
    """Check XMRth subscription link availability without printing or fetching links."""
    _operation(ctx, "subscription", as_json, interactive)


@provider_group.command(name="checkin")
@click.option("--json", "as_json", is_flag=True)
@add_interactive_option
@click.pass_context
def checkin_command(ctx: click.Context, as_json: bool, interactive: bool | None) -> None:
    """Check in once; an explicit already-checked-in result also succeeds."""
    _operation(ctx, "checkin", as_json, interactive)


@provider_group.command(name="logout")
@click.option("--json", "as_json", is_flag=True)
@add_interactive_option
@click.pass_context
def logout_command(ctx: click.Context, as_json: bool, interactive: bool | None) -> None:
    """Remove the selected local session; leave its credentials configured."""
    _operation(ctx, "logout", as_json, interactive)
