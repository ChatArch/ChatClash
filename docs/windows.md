# Windows 使用指南

ChatClash 0.1.11 支持 Windows x64/arm64 当前用户的 Mihomo 进程。普通 PowerShell 即可运行，无需管理员权限。

## 一条命令安装与配置

```powershell
$r = if ($env:CHATARCH_HOME) { $env:CHATARCH_HOME } else { Join-Path $HOME '.chatarch' }; $d = Join-Path $r 'cache'; New-Item -ItemType Directory -Force $d | Out-Null; $f = Join-Path $d ("chatclash-" + [guid]::NewGuid().ToString("N") + ".ps1"); try { Invoke-WebRequest -UseBasicParsing -ErrorAction Stop 'https://raw.githubusercontent.com/ChatArch/ChatClash/v0.1.11/scripts/install.ps1' -OutFile $f; powershell.exe -NoProfile -ExecutionPolicy Bypass -File $f; if ($LASTEXITCODE -ne 0) { throw "Installer exited $LASTEXITCODE" } } finally { Remove-Item -LiteralPath $f -ErrorAction SilentlyContinue }
```

脚本在有效 `CHATARCH_HOME` 下安装 uv、Python 和专用 CLI 环境，随后执行 `clash setup`。它不会修改 PATH 或系统代理，会打印 launcher 的完整路径。`--dry-run` 不下载或写入；`--no-start` 只配置并校验。脚本要从终端运行，以便隐藏订阅输入可以读取标准输入。也可先下载到新建的临时文件再执行。

## 订阅和运行时

`clash setup` 先显示 ChatEnv 的有效字段，订阅和认证只显示是否设置。缺少订阅时会隐藏提示；已有秘密默认沿用。订阅已是 Clash YAML 时，转换器 URL 留空。启动前安装器会校验订阅，失败时不会继续启动。已有 Mihomo 运行中时明确拒绝，不隐式重启。

```powershell
clash setup --dry-run -I
clash setup --url-env CHATCLASH_SUBSCRIPTION_URL -I
clash mihomo status -I
```

订阅和节点凭据默认保存在 `~/.chatarch/chatclash` 及 ChatEnv 活动配置中。不要上传这些目录、备份或原始日志。`init` 会重置本机布局，只用于首次初始化，不用于升级。Windows 文件隐私依赖用户目录 ACL。启动完成后，可按下一节显式开启系统代理。

## 启用 Windows 系统代理

```powershell
chatclash proxy system show -I
chatclash proxy system enable -I
chatclash proxy system show -I
```

默认 HTTP 为 `127.0.0.1:7890`，SOCKS 为 `127.0.0.1:7891`。启用后显示 `enabled: yes`、`backup: present`。ChatClash 保存原手动代理及默认连接的 WinINet 模式，暂时关闭 PAC/自动检测模式，恢复时还原；不管理 WinHTTP、机器级代理、VPN 命名连接或 TUN。应用是否使用系统代理取决于应用自身，一些应用需要重启。

关闭时先恢复设置，再停止引擎，避免把应用指向空端口：

```powershell
chatclash proxy system disable -I
chatclash mihomo stop -I
chatclash proxy system show -I
```

`disable` 是恢复原设置，不保证原设置本身就是关闭。引擎崩溃或系统重启后也可执行它；备份缺失时不会覆盖现有设置。Windows 首版没有开机自启或崩溃自动重启；重启电脑后先手动启动引擎，或恢复系统代理。

## Git / Python / uv 的会话代理

这些工具不一定使用 Windows 系统代理。仅在没有本机代理认证时，可在新的 PowerShell 窗口中使用：

```powershell
$env:HTTP_PROXY = 'http://127.0.0.1:7890'
$env:HTTPS_PROXY = $env:HTTP_PROXY
$env:NO_PROXY = 'localhost,127.0.0.1,::1'
git ls-remote https://github.com/ChatArch/ChatClash.git HEAD
python -c "import urllib.request; print(urllib.request.urlopen('https://github.com', timeout=20).status)"
```

先确认引擎已启动；自定义端口时替换示例中的端口。关闭这个新窗口即可移除会话变量。ChatClash 不会覆盖 Git 等工具已有的独立代理设置。需要带认证的会话输出时参考[安全使用代理环境变量](operations.md#proxy-env)；默认脱敏输出不能当作认证配置执行。

可选的持久化会影响以后启动的进程，必须显式执行，并避免回显认证值：

```powershell
chatclash proxy env --persist --no-mask -I > $null
# Later, restore the previous user variables before stopping the proxy:
chatclash proxy env --restore -I
```

恢复持久变量不会修改已打开窗口的进程环境，应重新打开窗口。除非确实需要，优先使用临时会话方式。

## 首次下载失败或 GeoIP 缺失

首次安装、订阅下载和 GeoIP 数据下载可能需要一个**已经可用的代理**。不能把引擎尚未启动的 `7890` 端口当作下载代理。若已有可信本机 HTTP 代理，例如它实际监听 `127.0.0.1:1080`，在新的 PowerShell 窗口设置：

```powershell
$env:HTTP_PROXY = 'http://127.0.0.1:1080'
$env:HTTPS_PROXY = $env:HTTP_PROXY
$env:NO_PROXY = 'localhost,127.0.0.1,::1'
chatclash mihomo install -I
chatclash sub update -I
chatclash proxy validate -I
```

`1080` 只是已有 HTTP 代理的示例端口，按实际配置替换；引擎已安装则跳过安装。此临时环境能同时供订阅请求与校验期间的资源下载使用。完成后关闭此窗口，在新窗口启动 Mihomo。不要用 `--no-validate` 隐藏资源下载错误。已有健康运行的本机 Mihomo 时，也可用 `chatclash sub update --fetch-proxy local -I` 下载订阅。

## 日常维护

```powershell
# Refresh the subscription and apply it to a running engine:
chatclash sub update -I
chatclash mihomo reload -I
chatclash mihomo status -I
chatenv test -t chatclash -I

# Inspect locally; redact before sharing:
chatclash mihomo logs --tail 30 -I
```

Windows 运行中的 `.exe` 可能无法覆盖。升级引擎前先恢复系统代理并停止 Mihomo，再 `mihomo update`、校验、启动、联网检查，最后按需重新启用系统代理。Linux 的 systemd 工作流见[运行与维护](operations.md)。
