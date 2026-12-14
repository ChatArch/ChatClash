# ChatClash

ChatClash 是 ChatArch 的单机代理管理工具：用 Python CLI 管理独立的 Mihomo 引擎（Linux 与 Windows），通过 ChatEnv 保存配置，生成订阅 YAML 并校验代理。它不编排远程机器，也不把 Python CLI 当作常驻代理服务。

[文档站](https://arch.gh.wzhecnu.cn/ChatClash/) · [英文版](README.en.md) · [PyPI](https://pypi.org/project/chatclash/) · [问题反馈](https://github.com/ChatArch/ChatClash/issues)

## 按场景进入

| 我想做什么 | 从这里开始 |
| --- | --- |
| 安装、升级 CLI 或解决依赖冲突 | [安装与依赖](docs/installation.md) |
| 在 Windows 安装、导入订阅、启用或恢复代理 | [Windows 使用指南](docs/windows.md) |
| 配置订阅、认证、根目录或切换配置 | [配置与 ChatEnv](docs/configuration.md) |
| 刷新订阅、重载配置、升级引擎 | [运行与维护](docs/operations.md) |
| 给单个命令使用带认证的代理 | [安全代理环境变量](docs/operations.md#proxy-env) |
| 登录服务商、查询流量和订阅入口或每日签到 | [服务商账号](docs/provider.md) |
| 查找命令、参数和功能边界 | [CLI 树](docs/cli-tree.md) · [设计边界](docs/cli-design.md) |

## 安装与首次运行

Linux（需要 `curl` 和可用的用户级 systemd 会话）：

```bash
bash -c 'script=$(curl -fsSL https://raw.githubusercontent.com/ChatArch/ChatClash/v0.1.13/scripts/install.sh) || exit; bash -c "$script" </dev/tty'
```

Windows（在 PowerShell 终端中运行）：

```powershell
$r = if ($env:CHATARCH_HOME) { $env:CHATARCH_HOME } else { Join-Path $HOME '.chatarch' }; $d = Join-Path $r 'cache'; New-Item -ItemType Directory -Force $d | Out-Null; $f = Join-Path $d ("chatclash-" + [guid]::NewGuid().ToString("N") + ".ps1"); try { Invoke-WebRequest -UseBasicParsing -ErrorAction Stop 'https://raw.githubusercontent.com/ChatArch/ChatClash/v0.1.13/scripts/install.ps1' -OutFile $f; powershell.exe -NoProfile -ExecutionPolicy Bypass -File $f; if ($LASTEXITCODE -ne 0) { throw "Installer exited $LASTEXITCODE" } } finally { Remove-Item -LiteralPath $f -ErrorAction SilentlyContinue }
```

脚本无需预装 Python：将 uv、Python、专用 CLI 环境和缓存放在有效 `CHATARCH_HOME`（默认 `~/.chatarch`）下，安装固定的 `chatclash==0.1.13`，然后调用该环境的 `clash setup`。脚本不改 `PATH`，会打印实际 launcher 的完整路径。下载后单独运行脚本也可以；交互时要保留终端标准输入。

`clash setup` 先显示有效 ChatEnv 字段：普通值直接显示，订阅和认证只显示 `present` / `<not set>`。已有秘密默认沿用；只提示缺失的可恢复输入。`-i` 强制允许交互，`-I` 禁止提示，`CHATARCH_AUTO_PROMPT` 仍按 ChatStyle 规则生效。自动化从环境变量名读取秘密：

```bash
clash setup --url-env CHATCLASH_SUBSCRIPTION_URL --proxy-auth-env CHATCLASH_PROXY_AUTH -I
clash setup --dry-run -I
clash setup --no-start -I
```

首次执行仅在缺失时初始化本地配置和安装 Mihomo，再刷新并校验订阅，最后启动服务。Linux 默认使用用户级 systemd；Windows 使用当前用户的受控进程。`--no-start` 只完成配置和校验，不宣称运行时已启动。已有运行中的 Mihomo 会被明确拒绝，不会隐式重启。`chatclash setup` 与 `clash setup` 等价。macOS 运行时不支持，`setup` 会在写入或下载前报错。`init` 仍是初始化命令，不应用于升级已有部署。新安装的代理只监听 loopback；管理端口固定在 `127.0.0.1:9090`，不受代理认证保护。需要转换器时先看[对应流程](docs/operations.md#converter)。

## 服务商账号、订阅入口与每日签到

只需查询账号或签到时，用 `python -m pip install chatclash` 安装 CLI 即可，无需配置 Mihomo。默认服务商为 XMRth。下例从已有文件读取 `account` 和 `password` 两个字段。

```bash
chatclash provider -e xmrth login --credentials-file /path/to/provider.env -I
chatclash provider -e xmrth status --json -I
chatclash provider -e xmrth account --json -I
```

登录后，ChatClash 为指定账号保存凭据和已验证的会话。仅需测试登录时，可用 `login --no-save`。需要签到时，单独运行 `chatclash provider -e xmrth checkin --json -I`。每次只签到一次。

已有登录会话时，可任选一条命令检查 XMRth 账号页是否提供 Clash Neo 主备入口。

```bash
chatclash provider -e xmrth subscription --json -I
chatenv test -t xmrth
```

两者都只读账号页，不打印或访问订阅链接，不自动登录或签到，也不改写会话和本机配置。`sub update` 从已配置的来源更新本机 YAML，不重置服务商链接。详见[服务商账号与订阅入口](docs/provider.md)。

## 哪一层发生变化？

| 操作 | 结果 | 仍需显式执行 |
| --- | --- | --- |
| pip 升级 `chatclash` | 更新 Python CLI | 不替换/重启引擎 |
| `mihomo update` | 替换引擎二进制 | 校验后 `mihomo restart` |
| `sub update` | 从已配置的来源获取内容，校验并替换本机 YAML | `proxy validate` 后 `mihomo reload` |
| `init` / `sub set` / ChatEnv 写入 | 修改持久配置 | 按需生成并显式应用，不自动重载 |

默认根目录为 `~/.chatarch/chatclash`；字段优先级是进程环境变量 > 活动 ChatEnv 配置 > 默认值。`proxy show`、`proxy env` 和 `chatenv cat` 默认脱敏；脱敏导出只供展示。带认证导出只在[不回显的子 shell](docs/operations.md#proxy-env)内消费。

## CLI 树

完整树由 `chatclash --tree` 从注册命令生成；`chatclash --tree-brief` 省略参数签名。下方原样保留生成输出，中文说明见[分组导航](docs/cli-tree.md#groups)。

```text
chatclash
├── --help  # Show this message and exit.
├── --version  # Show the version and exit.
├── --tree  # Print the registered CLI tree and exit.
├── --tree-brief  # Print the registered CLI tree without parameter signatures and exit.
├── --interactive  # Auto prompt on missing args, -i forces interactive, -I disables it.
├── init [--home HOME] [--dry-run] [--local-only] [--url-env URL-ENV] [--subscription-url SUBSCRIPTION-URL] [--proxy-auth-env PROXY-AUTH-ENV] [--proxy-auth PROXY-AUTH] [--subconverter-url SUBCONVERTER-URL] [--yes] [--interactive]  # Initialize this machine and collect required ChatEnv config.
├── mihomo [--interactive]  # Install and manage the local runtime.
│   ├── install [--repo REPO] [--version VERSION] [--dry-run] [--force] [--daemon] [--interactive]  # Install the local Mihomo binary.
│   ├── logs [--tail TAIL] [--dry-run] [--interactive]  # Show local Mihomo runtime logs.
│   ├── reload [--dry-run] [--interactive]  # Hot-reload the current active config through Mihomo's controller.
│   ├── restart [--dry-run] [--interactive]  # Restart the local Mihomo runtime.
│   ├── start [--dry-run] [--interactive]  # Start the local Mihomo runtime.
│   ├── status [--interactive]  # Show local Mihomo runtime status.
│   ├── stop [--dry-run] [--interactive]  # Stop the local Mihomo runtime.
│   ├── uninstall [--dry-run] [--daemon] [--interactive]  # Uninstall the local Mihomo binary.
│   └── update [--repo REPO] [--version VERSION] [--dry-run] [--interactive]  # Update the local Mihomo binary.
├── provider [--env-profile PROFILE] [--base-url BASE-URL] [--timeout TIMEOUT] [--interactive]  # Log in to an SSPanel provider and manage its account session.
│   ├── account [--json] [--interactive]  # Read membership, balance and traffic quota summaries.
│   ├── checkin [--json] [--interactive]  # Check in once; an explicit already-checked-in result also succeeds.
│   ├── login [--credentials-file CREDENTIALS-FILE] [--email-env EMAIL-ENV] [--password-env PASSWORD-ENV] [--otp-env OTP-ENV] [--no-save] [--json] [--interactive]  # Establish a fresh session using account credentials.
│   ├── logout [--json] [--interactive]  # Remove the selected local session; leave its credentials configured.
│   ├── status [--json] [--interactive]  # Verify the selected account's saved session online.
│   └── subscription [--json] [--interactive]  # Check XMRth subscription link availability without printing or fetching links.
├── proxy [--interactive]  # Show and update local proxy endpoint settings.
│   ├── env [--no-mask] [--shell SHELL-NAME] [--persist] [--restore] [--dry-run] [--interactive]  # Print shell proxy environment exports.
│   ├── set [--http-port HTTP-PORT-VALUE] [--socks-port SOCKS-PORT-VALUE] [--controller-port CONTROLLER-PORT-VALUE] [--bind-host BIND-HOST] [--proxy-host PROXY-HOST-VALUE] [--dry-run] [--yes] [--interactive]  # Update local proxy listener settings and re-render active config.
│   ├── show [--no-mask] [--interactive]  # Show proxy endpoints for this machine.
│   ├── system [--interactive]  # Manage the Windows current-user system proxy with backup and restore.
│   │   ├── disable [--dry-run] [--interactive]  # Restore the Windows current-user proxy settings saved at enable time.
│   │   ├── enable [--dry-run] [--interactive]  # Enable Windows proxy for the ready local loopback HTTP listener.
│   │   └── show [--interactive]  # Show Windows current-user proxy status without changing it.
│   └── validate [--dry-run] [--interactive]  # Validate the current active Mihomo config.
├── setup [--home HOME] [--home-env HOME-ENV] [--url-env URL-ENV] [--proxy-auth-env PROXY-AUTH-ENV] [--subconverter-url-env SUBCONVERTER-URL-ENV] [--daemon] [--no-start] [--dry-run] [--interactive]  # Configure, install, validate, and start this machine in one command.
├── status [--interactive]  # Show this machine's ChatClash status.
└── sub [--interactive]  # Manage subscription-backed runtime config.
    ├── converter [--interactive]  # Install and manage the local subscription converter service.
    │   ├── install [--source SOURCE] [--repo REPO] [--version VERSION] [--force] [--dry-run] [--interactive]  # Install the local subscription converter binary.
    │   ├── logs [--tail TAIL] [--dry-run] [--interactive]  # Show local subscription converter logs.
    │   ├── start [--host HOST] [--port PORT] [--dry-run] [--interactive]  # Start the local subscription converter service.
    │   ├── status [--host HOST] [--port PORT] [--interactive]  # Show the local subscription converter service status.
    │   └── stop [--dry-run] [--interactive]  # Stop the local subscription converter service.
    ├── generate [SUBSCRIPTION-URL] [--subconverter-url SUBCONVERTER-URL] [--output OUTPUT] [--dry-run] [--yes] [--interactive]  # Generate a Clash-compatible config through subscription conversion.
    ├── set [--url-env URL-ENV] [--subconverter-url-env SUBCONVERTER-URL-ENV] [--subscription-url SUBSCRIPTION-URL] [--subconverter-url SUBCONVERTER-URL] [--interactive]  # Store subscription operator config through ChatEnv.
    ├── status [--interactive]  # Show redacted subscription config state.
    ├── update [--dry-run] [--no-validate] [--fetch-proxy FETCH-PROXY] [--interactive]  # Refresh the runtime config from the configured subscription.
    └── url [SUBSCRIPTION-URL] [--subconverter-url SUBCONVERTER-URL] [--show] [--interactive]  # Build a subconverter URL for the configured subscription.
```
