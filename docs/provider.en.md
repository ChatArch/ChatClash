# Provider accounts, subscription links, and check-in

`chatclash provider` supports XMRth's SSPanel login, account, subscription link, and check-in workflows. You only need the CLI. Login leaves Mihomo and the active subscription unchanged. Other SSPanel sites may use different pages or APIs.

## First login

The default site is `https://xmrth.lol`. Confirm the destination before providing credentials. For a different provider, choose a separate profile with `-e` and add `--base-url https://provider.example` before `login`.

Use a private credential file with the keys `account` and `password`, or the ChatEnv keys `CHATCLASH_PROVIDER_EMAIL` and `CHATCLASH_PROVIDER_PASSWORD`. By default, login saves the account, password, and verified session locally.

Use a profile name without the `.env` suffix. A credentials file supplies both the email and password. Do not combine it with `--email-env` or `--password-env`. If the file specifies `CHATCLASH_PROVIDER_URL`, it must match the selected origin. Variable references in credentials and named profiles are read literally.

```bash
chatclash provider -e xmrth login --credentials-file /path/to/provider.env -I
chatclash provider -e xmrth status --json -I
chatclash provider -e xmrth account --json -I
```

You can also supply environment variable names to keep credentials out of shell history. Use `--no-save` for a one-off login test.

```bash
chatclash provider -e xmrth login --no-save \
  --email-env PROVIDER_EMAIL --password-env PROVIDER_PASSWORD -I
```

If the site requires a one-time code, add `--otp-env PROVIDER_OTP`. ChatClash discards the code after use. The CLI stops if the site requires a CAPTCHA.

## Check for Clash Neo subscription links

With a saved session, run the following command. This check supports XMRth only.

```bash
chatclash provider -e xmrth subscription --json -I
```

The command reads the account page with `GET /user` and looks for the Clash Neo copy buttons. On success, JSON contains only three booleans.

| Field | Meaning |
| --- | --- |
| `authenticated` | The saved session passed the account check. |
| `primary_available` | The page has an unambiguous primary link. |
| `backup_available` | The page has a backup link. This is `false` when absent. |

An expired session, missing primary link, or ambiguous buttons produce a nonzero exit code. The check never prints or follows the links, so it cannot verify that a download will succeed. It leaves the saved session, local configuration, and provider links unchanged. To refresh local YAML from the configured source, see [`sub update`](operations.md#subscription).

You can also run `chatenv test -t xmrth`, equivalent to `chatenv test -t chatclash --profile xmrth`. It checks the existing `xmrth` profile and matching session, reads the account page, and reports whether the primary and backup links are present. Neither check logs in or checks in automatically. The `xmrth` target alias applies only to `test`. Use `-t chatclash` for other commands that take a target. `chatenv test -t chatclash` still tests the proxy.

## Daily check-in

```bash
chatclash provider -e xmrth checkin --json -I
```

After verifying the session, `checkin` sends a single empty-body POST to `/user/checkin`. The JSON `status` is `checked_in` for a successful check-in or `already_checked_in` if the provider explicitly confirms an earlier check-in that day. Both return exit code 0. Authentication errors, network failures, and unconfirmed results return a nonzero exit code.

For daily runs, call this command from your system scheduler. ChatClash does not install a timer. Use the same operating system user, `CHATARCH_HOME`, and `-e` profile as the original login. If the session has expired and you saved credentials, run `chatclash provider -e xmrth login -I` to renew it. Avoid overlapping runs. If a POST times out, check the provider's records before submitting again.

## Commands and options

All commands below support `--json`.

| Command | Purpose |
| --- | --- |
| `provider login` | Log in and verify access to a protected page. With `--no-save`, the session lasts only for the current process. |
| `provider status` | Verify the selected saved session online. Missing or expired sessions return a nonzero exit code. |
| `provider account` | Read wallet balance, membership expiry, relay and dedicated traffic, direct traffic, and last usage time. Unavailable fields appear as `null` in JSON. |
| `provider subscription` | Check for primary and backup Clash Neo links on the XMRth account page. |
| `provider checkin` | Check in once with the saved session. |
| `provider logout` | Delete the selected local session. Saved credentials and sessions on other devices and browsers remain intact. |

Place shared options before the subcommand, for example `chatclash provider -e work --timeout 15 status --json -I`. See `chatclash --tree` for the full command tree.

| Shared option | Meaning |
| --- | --- |
| `-e`, `--env-profile NAME` | Select a named profile, defaulting to `xmrth`. This leaves the active ChatEnv profile unchanged. |
| `--base-url URL` | Set the provider HTTPS origin. Defaults to the selected profile's site or XMRth if unset. |
| `--timeout SECONDS` | Timeout per request, defaulting to 20 seconds. |
| `-i`, `-I` | Request interaction or disable prompts. With `-I`, missing required inputs cause an immediate failure. |

## Credentials and sessions

`CHATARCH_HOME` defaults to `~/.chatarch`. Each named profile has its own credentials and session.

| Data | Location |
| --- | --- |
| Provider site, account, and password | `CHATCLASH_PROVIDER_URL`, `CHATCLASH_PROVIDER_EMAIL`, and `CHATCLASH_PROVIDER_PASSWORD` in `$CHATARCH_HOME/envs/chatclash/<profile>.env` |
| ChatEnv TokenStore session | `$CHATARCH_HOME/tokens/ChatClash/<profile>.json` |

Both files contain secrets. Keep them out of logs, reports, and version control. The client handles cookies from the provider without copying browser request headers. It refuses to reuse a different site's credentials or session.

## Python API

Use the saved session to read the actual links in process. The result holds the primary URL in `.primary` and the backup URL or `None` in `.backup`. Treat both URLs as secrets. Never print, log, or serialize them.

```python
from chatclash.provider_store import ProviderAccount

links = ProviderAccount("xmrth").subscription_links()
has_backup = links.backup is not None
```

`SSPanelClient` keeps the session in memory. Running this example performs one check-in.

```python
import os
from chatclash.provider import SSPanelClient

client = SSPanelClient("https://xmrth.lol", timeout=20)
client.login(os.environ["PROVIDER_EMAIL"], os.environ["PROVIDER_PASSWORD"])
state = client.status()
summary = client.account()
result = client.checkin()
```

The standalone client does not write to ChatEnv. The session-storage adapter uses `export_cookies()`, which returns sensitive values. Do not print or log them.
