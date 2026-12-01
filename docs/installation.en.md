# Installation and Dependencies

## One-command install and setup {#install}

Linux (requires `curl` and a user systemd session):

```bash
bash -c 'script=$(curl -fsSL https://raw.githubusercontent.com/ChatArch/ChatClash/v0.1.11/scripts/install.sh) || exit; bash -c "$script" </dev/tty'
```

Windows PowerShell:

```powershell
$r = if ($env:CHATARCH_HOME) { $env:CHATARCH_HOME } else { Join-Path $HOME '.chatarch' }; $d = Join-Path $r 'cache'; New-Item -ItemType Directory -Force $d | Out-Null; $f = Join-Path $d ("chatclash-" + [guid]::NewGuid().ToString("N") + ".ps1"); try { Invoke-WebRequest -UseBasicParsing -ErrorAction Stop 'https://raw.githubusercontent.com/ChatArch/ChatClash/v0.1.11/scripts/install.ps1' -OutFile $f; powershell.exe -NoProfile -ExecutionPolicy Bypass -File $f; if ($LASTEXITCODE -ne 0) { throw "Installer exited $LASTEXITCODE" } } finally { Remove-Item -LiteralPath $f -ErrorAction SilentlyContinue }
```

No preinstalled Python is needed. The scripts put uv, Python 3.12, a dedicated ChatClash venv, and cache under effective `CHATARCH_HOME` (default `~/.chatarch`), install pinned `chatclash==0.1.11`, and call the installed `clash setup`. Keep terminal stdin attached so hidden subscription prompts can read it. The scripts leave PATH unchanged and print the exact launcher path. `scripts/install.sh --dry-run` and `scripts/install.ps1 --dry-run` only show a plan; `--help` does not download. Without a user systemd session, Linux can use `--no-start` (which skips user-service installation by default) to configure and validate, then arrange runtime startup explicitly.

The CLI reads effective values from the active ChatEnv profile and process environment, shows keys and safe values first, and prompts for missing inputs. Subscription and authentication show only `present` / `<not set>`; Enter preserves existing secrets. Precedence is explicit options > process environment > active profile > defaults. Normal setup creates only missing local config, installs Mihomo only if absent, validates the candidate subscription before updating active YAML, then starts the runtime. A running service is refused without an implicit restart. `--no-start` configures and validates without a runtime readiness claim. macOS runtime setup is unsupported and exits before writes or downloads.

```bash
clash setup --dry-run -I
clash setup --url-env CHATCLASH_SUBSCRIPTION_URL --proxy-auth-env CHATCLASH_PROXY_AUTH -I
```

`chatclash setup` is equivalent to `clash setup`. `-i` forces interaction and `-I` disables prompts; `CHATARCH_AUTO_PROMPT` controls automatic prompts. Use variable-name options for secrets so values stay out of argv. `init` still rewrites local layout and is only for first initialization, not an upgrade path.

## Manual install in an existing Python environment

If you already have a compatible environment, install `chatclash==0.1.11` there and run `clash setup`. ChatClash and ChatEnv must share an interpreter/venv for `chatenv.configs` discovery. The `clash` alias uses the same `chatclash` profile directory. End users do not need a source checkout.

## Dependency conflicts {#dependencies}

The compatibility ranges include `chatstyle>=0.2.0,<0.3.0` and `chatenv>=0.2.11,<0.3.0`. ChatStyle 0.2 provides the required shared command-tree interface; do not downgrade it to an older series.

Some older releases of `chatgh`, `chatup`, `chatvideo`, and `chatzulip` require `chatstyle<0.2`, which cannot coexist with that range. Check the actual environment:

```bash
~/.chatarch/bin/uv pip check --python ~/.chatarch/venvs/chatclash/bin/python
~/.chatarch/bin/uv pip show --python ~/.chatarch/venvs/chatclash/bin/python chatclash chatenv chatstyle
```

| Result | Action |
| --- | --- |
| A legacy application requires `chatstyle<0.2` | Upgrade only the reported packages to compatible releases, then rerun `pip check` |
| No compatible legacy release exists | Isolate that application, or create a dedicated environment for ChatClash and ChatEnv |
| Installation succeeds but conflicts remain | The environment is not repaired; installer success is not compatibility evidence |
| ChatEnv cannot find `chatclash` | Check interpreter ownership and install the provider in ChatEnv's environment |

Do not bypass resolution with `--no-deps` or force a ChatStyle downgrade. Avoid blanket upgrades of every shared application. The bootstrap uses `~/.chatarch/venvs/chatclash/` by default (`Scripts` on Windows); consistently use the launcher path it prints.

## First run and boundaries {#first-deployment}

`clash setup` configures, installs the engine, refreshes and validates the subscription, then starts the runtime. Linux needs a working user systemd session and installs a user unit; Windows uses a managed process without a systemd unit. New proxy listeners bind to loopback; non-loopback binds require authentication. The generated controller is fixed at `127.0.0.1:9090`, and proxy authentication does not protect it. Handle an already running service explicitly to avoid unintended restarts. Configure a converter first if needed; see [Operations](operations.md#converter).

## Which component is upgraded? {#upgrade}

| Operation | Updated component | Automatic Mihomo restart? |
| --- | --- | --- |
| `python -m pip install -U chatclash` | CLI and dependencies in that Python environment | No; it does not replace the engine either |
| `chatclash mihomo update` | Mihomo binary on disk | No; explicitly restart |
| `chatclash sub update` | Generated machine-local YAML | No; explicitly validate and reload |

See [Operations](operations.md).

## Useful links

- [Configuration and ChatEnv](configuration.md) · [CLI Tree](cli-tree.md)
- [PyPI package](https://pypi.org/project/chatclash/) · [Source and issues](https://github.com/ChatArch/ChatClash)
- [ChatArch documentation hub](https://arch.gh.wzhecnu.cn/)
