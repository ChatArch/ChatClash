# ChatClash

ChatClash is a single-machine ChatArch proxy toolkit: a Python CLI manages the separate Mihomo engine on Linux and Windows, stores operator configuration through ChatEnv, generates subscription YAML, and validates the proxy. It neither orchestrates remote hosts nor runs the proxy as a persistent Python service.

[Documentation](https://arch.gh.wzhecnu.cn/ChatClash/en/) · [Chinese edition](README.md) · [PyPI](https://pypi.org/project/chatclash/) · [Issues](https://github.com/ChatArch/ChatClash/issues)

## Choose a scenario

| Goal | Start here |
| --- | --- |
| Install/upgrade the CLI or resolve dependency conflicts | [Installation and Dependencies](docs/installation.en.md) |
| Install, import a subscription, enable or restore Windows proxy | [Windows Guide](docs/windows.en.md) |
| Set subscription, authentication, home, or profiles | [Configuration and ChatEnv](docs/configuration.en.md) |
| Refresh subscriptions, reload configuration, upgrade the engine | [Operations](docs/operations.en.md) |
| Use an authenticated proxy for one command | [Safe proxy exports](docs/operations.en.md#proxy-env) |
| Log in, check quotas or subscription links, or check in daily | [Provider accounts](docs/provider.en.md) |
| Find commands, options, and boundaries | [CLI Tree](docs/cli-tree.en.md) · [Design](docs/cli-design.en.md) |

## Install and deploy

Linux (requires `curl` and a working user systemd session):

```bash
bash -c 'script=$(curl -fsSL https://raw.githubusercontent.com/ChatArch/ChatClash/v0.1.13/scripts/install.sh) || exit; bash -c "$script" </dev/tty'
```

Windows (run in a PowerShell terminal):

```powershell
$r = if ($env:CHATARCH_HOME) { $env:CHATARCH_HOME } else { Join-Path $HOME '.chatarch' }; $d = Join-Path $r 'cache'; New-Item -ItemType Directory -Force $d | Out-Null; $f = Join-Path $d ("chatclash-" + [guid]::NewGuid().ToString("N") + ".ps1"); try { Invoke-WebRequest -UseBasicParsing -ErrorAction Stop 'https://raw.githubusercontent.com/ChatArch/ChatClash/v0.1.13/scripts/install.ps1' -OutFile $f; powershell.exe -NoProfile -ExecutionPolicy Bypass -File $f; if ($LASTEXITCODE -ne 0) { throw "Installer exited $LASTEXITCODE" } } finally { Remove-Item -LiteralPath $f -ErrorAction SilentlyContinue }
```

No preinstalled Python is needed. The scripts place uv, Python, a dedicated CLI venv, and cache under effective `CHATARCH_HOME` (default `~/.chatarch`), install pinned `chatclash==0.1.13`, then run that environment's `clash setup`. They leave `PATH` unchanged and print the exact launcher path. You can also download and run the script separately; keep terminal stdin attached for interactive secrets.

`clash setup` first shows effective ChatEnv keys: safe values are shown, while the subscription and authentication display only `present` / `<not set>`. Existing secrets are preserved by default; prompts cover only missing recoverable inputs. `-i` forces interactive mode, `-I` disables prompts, and `CHATARCH_AUTO_PROMPT` follows ChatStyle behavior. Automation names environment variables instead of passing secret values in argv:

```bash
clash setup --url-env CHATCLASH_SUBSCRIPTION_URL --proxy-auth-env CHATCLASH_PROXY_AUTH -I
clash setup --dry-run -I
clash setup --no-start -I
```

Setup initializes the local config and installs Mihomo only when missing, refreshes and validates the subscription, then starts the runtime. Linux defaults to a user systemd service; Windows uses a managed current-user process. `--no-start` prepares and validates without claiming that the runtime is running. An already running Mihomo is refused without an implicit restart. `chatclash setup` is equivalent to `clash setup`. macOS runtime setup is unsupported and fails before writes/downloads. `init` remains an initializer, not an upgrade path. New proxy listeners bind to loopback; the management endpoint is fixed at `127.0.0.1:9090` and is not protected by proxy authentication. See the [converter procedure](docs/operations.en.md#converter) when needed.

## Provider accounts, subscription links, and daily check-in

For account access alone, install the CLI with `python -m pip install chatclash`. You can skip Mihomo setup. The default provider is XMRth. Use an existing credential file with `account` and `password` fields.

```bash
chatclash provider -e xmrth login --credentials-file /path/to/provider.env -I
chatclash provider -e xmrth status --json -I
chatclash provider -e xmrth account --json -I
```

Login saves the credentials and verified session for the selected profile. Use `login --no-save` for a one-off login test. To check in once, run `chatclash provider -e xmrth checkin --json -I` separately.

With a saved session, use either command to see whether the XMRth account page offers primary and backup Clash Neo links.

```bash
chatclash provider -e xmrth subscription --json -I
chatenv test -t xmrth
```

Both checks read only the account page. They never print or follow the links, log in, check in, or change the saved session or local configuration. `sub update` refreshes local YAML from the configured source and leaves the provider links unchanged. See [provider accounts and subscription links](docs/provider.en.md).

## Which layer changes?

| Operation | Result | Explicit follow-up |
| --- | --- | --- |
| pip upgrade of `chatclash` | Updates Python CLI | Does not replace/restart the engine |
| `mihomo update` | Replaces engine binary | Validate, then `mihomo restart` |
| `sub update` | Fetches the configured source, validates it, and replaces local YAML | `proxy validate`, then `mihomo reload` |
| `init` / `sub set` / ChatEnv writes | Changes persistent configuration | Generate/apply as needed; no automatic reload |

The default root is `~/.chatarch/chatclash`; precedence is process environment > active ChatEnv profile > defaults. `proxy show`, `proxy env`, and `chatenv cat` mask secrets by default. Masked exports are display-only; consume authenticated exports only in a [non-echoing subshell](docs/operations.en.md#proxy-env).

## CLI tree

`chatclash --tree` renders full registered signatures; `chatclash --tree-brief` omits signatures. The brief output is preserved below; see the [full tree and command groups](docs/cli-tree.en.md#groups).

```text
chatclash
├── --help  # Show this message and exit.
├── --version  # Show the version and exit.
├── --tree  # Print the registered CLI tree and exit.
├── --tree-brief  # Print the registered CLI tree without parameter signatures and exit.
├── --interactive  # Auto prompt on missing args, -i forces interactive, -I disables it.
├── init  # Initialize this machine and collect required ChatEnv config.
├── mihomo  # Install and manage the local runtime.
│   ├── install  # Install the local Mihomo binary.
│   ├── logs  # Show local Mihomo runtime logs.
│   ├── reload  # Hot-reload the current active config through Mihomo's controller.
│   ├── restart  # Restart the local Mihomo runtime.
│   ├── start  # Start the local Mihomo runtime.
│   ├── status  # Show local Mihomo runtime status.
│   ├── stop  # Stop the local Mihomo runtime.
│   ├── uninstall  # Uninstall the local Mihomo binary.
│   └── update  # Update the local Mihomo binary.
├── provider  # Log in to an SSPanel provider and manage its account session.
│   ├── account  # Read membership, balance and traffic quota summaries.
│   ├── checkin  # Check in once; an explicit already-checked-in result also succeeds.
│   ├── login  # Establish a fresh session using account credentials.
│   ├── logout  # Remove the selected local session; leave its credentials configured.
│   ├── status  # Verify the selected account's saved session online.
│   └── subscription  # Check XMRth subscription link availability without printing or fetching links.
├── proxy  # Show and update local proxy endpoint settings.
│   ├── env  # Print shell proxy environment exports.
│   ├── set  # Update local proxy listener settings and re-render active config.
│   ├── show  # Show proxy endpoints for this machine.
│   ├── system  # Manage the Windows current-user system proxy with backup and restore.
│   │   ├── disable  # Restore the Windows current-user proxy settings saved at enable time.
│   │   ├── enable  # Enable Windows proxy for the ready local loopback HTTP listener.
│   │   └── show  # Show Windows current-user proxy status without changing it.
│   └── validate  # Validate the current active Mihomo config.
├── setup  # Configure, install, validate, and start this machine in one command.
├── status  # Show this machine's ChatClash status.
└── sub  # Manage subscription-backed runtime config.
    ├── converter  # Install and manage the local subscription converter service.
    │   ├── install  # Install the local subscription converter binary.
    │   ├── logs  # Show local subscription converter logs.
    │   ├── start  # Start the local subscription converter service.
    │   ├── status  # Show the local subscription converter service status.
    │   └── stop  # Stop the local subscription converter service.
    ├── generate  # Generate a Clash-compatible config through subscription conversion.
    ├── set  # Store subscription operator config through ChatEnv.
    ├── status  # Show redacted subscription config state.
    ├── update  # Refresh the runtime config from the configured subscription.
    └── url  # Build a subconverter URL for the configured subscription.
```
