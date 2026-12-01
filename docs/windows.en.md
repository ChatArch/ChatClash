# Windows Guide

ChatClash 0.1.11 supports a current-user Mihomo process on Windows x64/arm64. Run in a normal PowerShell terminal without elevation.

## One-command install and setup

```powershell
$r = if ($env:CHATARCH_HOME) { $env:CHATARCH_HOME } else { Join-Path $HOME '.chatarch' }; $d = Join-Path $r 'cache'; New-Item -ItemType Directory -Force $d | Out-Null; $f = Join-Path $d ("chatclash-" + [guid]::NewGuid().ToString("N") + ".ps1"); try { Invoke-WebRequest -UseBasicParsing -ErrorAction Stop 'https://raw.githubusercontent.com/ChatArch/ChatClash/v0.1.11/scripts/install.ps1' -OutFile $f; powershell.exe -NoProfile -ExecutionPolicy Bypass -File $f; if ($LASTEXITCODE -ne 0) { throw "Installer exited $LASTEXITCODE" } } finally { Remove-Item -LiteralPath $f -ErrorAction SilentlyContinue }
```

The script installs uv, Python, and a dedicated CLI venv under effective `CHATARCH_HOME`, then runs `clash setup`. It leaves PATH and Windows system proxy unchanged and prints the exact launcher path. `--dry-run` makes no downloads or writes; `--no-start` configures and validates only. Run with terminal stdin attached for hidden subscription input. You can also download to a new temporary file and execute it separately.

## Subscription and runtime

`clash setup` shows effective ChatEnv keys first, displaying only presence for subscription and authentication. It prompts secretly for a missing subscription and preserves existing secrets by default. Leave the converter URL empty when the subscription is already Clash YAML. The candidate subscription is validated before startup; failures stop later steps. A running Mihomo is refused without an implicit restart.

```powershell
clash setup --dry-run -I
clash setup --url-env CHATCLASH_SUBSCRIPTION_URL -I
clash mihomo status -I
```

Subscriptions and node credentials default to `~/.chatarch/chatclash` and the active ChatEnv profile. Do not upload these directories, backups, or raw logs. `init` resets local layout and is for first initialization only, not upgrades. Windows file privacy depends on the user directory ACL. After startup, enable the system proxy explicitly if needed.

## Enable Windows proxy

```powershell
chatclash proxy system show -I
chatclash proxy system enable -I
chatclash proxy system show -I
```

Defaults are HTTP `127.0.0.1:7890` and SOCKS `127.0.0.1:7891`. Expect `enabled: yes` and `backup: present`. ChatClash saves the previous manual proxy and default-connection WinINet mode, temporarily suspends PAC/auto-detection mode, and restores it later. It does not manage WinHTTP, machine-wide proxy, named VPN connections, or TUN. Applications decide whether to honor system settings; some need restarting.

Restore settings before stopping the engine so applications do not point at a closed port:

```powershell
chatclash proxy system disable -I
chatclash mihomo stop -I
chatclash proxy system show -I
```

`disable` restores previous settings, which may themselves enable a proxy. It also works after a crash or reboot. With no backup, it leaves current settings unchanged. This Windows release has no login autostart or automatic crash restart: start the engine manually after reboot, or restore system settings.

## Session proxy for Git / Python / uv

These tools may not honor Windows system settings. With no local proxy authentication configured, use a new PowerShell window:

```powershell
$env:HTTP_PROXY = 'http://127.0.0.1:7890'
$env:HTTPS_PROXY = $env:HTTP_PROXY
$env:NO_PROXY = 'localhost,127.0.0.1,::1'
git ls-remote https://github.com/ChatArch/ChatClash.git HEAD
python -c "import urllib.request; print(urllib.request.urlopen('https://github.com', timeout=20).status)"
```

Start the engine first and adjust custom ports. Close this new window to discard its variables. ChatClash does not overwrite tool-specific settings such as Git proxy configuration. See [safe proxy exports](operations.en.md#proxy-env) for authentication; masked output is not executable authentication configuration.

Optional persistence affects future processes and must be explicitly requested. Suppress exported credentials:

```powershell
chatclash proxy env --persist --no-mask -I > $null
# Later, restore the previous user variables before stopping the proxy:
chatclash proxy env --restore -I
```

Restoring user variables does not modify already-open process environments; reopen those windows. Prefer temporary sessions unless persistence is needed.

## Bootstrap downloads and missing GeoIP data

First installation, subscription requests, and GeoIP downloads may need an **already working proxy**. Do not point downloads at an unstarted engine's `7890` port. If a trusted HTTP proxy actually listens at `127.0.0.1:1080`, set this in a new PowerShell window:

```powershell
$env:HTTP_PROXY = 'http://127.0.0.1:1080'
$env:HTTPS_PROXY = $env:HTTP_PROXY
$env:NO_PROXY = 'localhost,127.0.0.1,::1'
chatclash mihomo install -I
chatclash sub update -I
chatclash proxy validate -I
```

`1080` is only an example for an existing HTTP proxy; replace it with its actual endpoint and skip installation if already installed. The temporary environment covers subscription fetches and resource downloads during validation. Close this window afterward and start Mihomo in a fresh window. Do not hide resource failures using `--no-validate`. With a healthy local Mihomo already running, `chatclash sub update --fetch-proxy local -I` can also fetch subscriptions.

## Routine maintenance

```powershell
# Refresh the subscription and apply it to a running engine:
chatclash sub update -I
chatclash mihomo reload -I
chatclash mihomo status -I
chatenv test -t chatclash -I

# Inspect locally; redact before sharing:
chatclash mihomo logs --tail 30 -I
```

A running Windows `.exe` may be locked. Before upgrading the engine, restore system proxy settings and stop Mihomo, then update, validate, start, check connectivity, and enable the system proxy if needed. See [Operations](operations.en.md) for Linux systemd workflows.
