# 安装与依赖

## 一条命令安装与配置 {#install}

Linux（需要 `curl` 与用户级 systemd）：

```bash
bash -c 'script=$(curl -fsSL https://raw.githubusercontent.com/ChatArch/ChatClash/v0.1.11/scripts/install.sh) || exit; bash -c "$script" </dev/tty'
```

Windows PowerShell：

```powershell
$r = if ($env:CHATARCH_HOME) { $env:CHATARCH_HOME } else { Join-Path $HOME '.chatarch' }; $d = Join-Path $r 'cache'; New-Item -ItemType Directory -Force $d | Out-Null; $f = Join-Path $d ("chatclash-" + [guid]::NewGuid().ToString("N") + ".ps1"); try { Invoke-WebRequest -UseBasicParsing -ErrorAction Stop 'https://raw.githubusercontent.com/ChatArch/ChatClash/v0.1.11/scripts/install.ps1' -OutFile $f; powershell.exe -NoProfile -ExecutionPolicy Bypass -File $f; if ($LASTEXITCODE -ne 0) { throw "Installer exited $LASTEXITCODE" } } finally { Remove-Item -LiteralPath $f -ErrorAction SilentlyContinue }
```

脚本不要求预装 Python。它们在有效 `CHATARCH_HOME`（默认 `~/.chatarch`）下安装 uv、Python 3.12、专用 ChatClash 环境和缓存，固定安装 `chatclash==0.1.11`，最后调用真正安装的 `clash setup`。保留终端标准输入，以便隐藏提示可接收订阅。脚本不改 PATH，会打印 launcher 完整路径。`scripts/install.sh --dry-run` 和 `scripts/install.ps1 --dry-run` 都只展示计划；`--help` 不下载。无 systemd 会话时，Linux 可用 `--no-start` 只配置和校验（默认不安装用户服务），之后需显式安排运行方式。

CLI 从活动 ChatEnv 配置和进程环境变量读取有效值，先显示字段和安全值，再提示缺少的输入。订阅与代理认证只显示 `present` / `<not set>`，按 Enter 保留已有秘密。显式选项 > 进程环境 > 活动配置 > 默认值。正常执行仅创建缺少的本地配置、安装缺少的 Mihomo，引擎验证订阅候选后更新活动 YAML，最后启动；运行中的服务会被拒绝，不隐式重启。`--no-start` 只配置和校验，不进行运行时就绪检查。macOS 的运行时不受支持，setup 在写入或下载前退出。

```bash
clash setup --dry-run -I
clash setup --url-env CHATCLASH_SUBSCRIPTION_URL --proxy-auth-env CHATCLASH_PROXY_AUTH -I
```

`chatclash setup` 与 `clash setup` 等价。`-i` 强制交互，`-I` 禁止提示；`CHATARCH_AUTO_PROMPT` 控制自动提示。秘密通过变量名选项传入，避免出现在命令行参数中。`init` 仍会重写本地布局，只适用于首次初始化，不是升级路径。

## 已有 Python 环境的手动安装

如果已有兼容环境，可在该环境安装 `chatclash==0.1.11` 并运行 `clash setup`。ChatClash 与 ChatEnv 必须在同一个解释器/虚拟环境中，才能发现 `chatenv.configs` 提供者。别名 `clash` 使用同一 `chatclash` 配置目录。普通用户不需要源码 checkout。

## 依赖冲突 {#dependencies}

当前兼容范围包括 `chatstyle>=0.2.0,<0.3.0` 和 `chatenv>=0.2.11,<0.3.0`。ChatStyle 0.2 的共享命令树接口是必需依赖，不应降回旧版。

部分旧版 `chatgh`、`chatup`、`chatvideo`、`chatzulip` 约束 `chatstyle<0.2`，不能与此范围共存。以同一解释器的检查结果为准：

```bash
~/.chatarch/bin/uv pip check --python ~/.chatarch/venvs/chatclash/bin/python
~/.chatarch/bin/uv pip show --python ~/.chatarch/venvs/chatclash/bin/python chatclash chatenv chatstyle
```

| 检查结果 | 处理方法 |
| --- | --- |
| 旧应用限制 `chatstyle<0.2` | 仅升级报告中的冲突包到已兼容的版本，再执行 `pip check` |
| 旧应用没有兼容版本 | 将旧应用放进独立环境；或为 ChatClash 与 ChatEnv 建立专用环境 |
| 安装成功但仍报告冲突 | 环境尚未修复，不要把安装退出码当作兼容证明 |
| ChatEnv 找不到 `chatclash` | 核对两者所属解释器，确保提供者装在 ChatEnv 所在环境 |

不要用 `--no-deps` 绕过解析，也不要强行降级 ChatStyle。共享环境中避免无差别升级全部应用。引导脚本默认使用 `~/.chatarch/venvs/chatclash/` 专用环境（Windows 为 `Scripts` 目录）；始终使用实际打印的 launcher 路径。

## 首次运行与边界 {#first-deployment}

`clash setup` 按顺序完成配置、引擎安装、订阅更新与校验、启动。Linux 需要可用的用户级 systemd，会安装用户 unit；Windows 使用受控进程，不安装 systemd unit。新代理默认只监听 loopback；非 loopback 绑定要求认证。生成的 controller 固定在 `127.0.0.1:9090`，代理认证不保护 controller。已有部署要显式处理运行中的服务，避免无意重启。需要转换器时先按[运维说明](operations.md#converter)配置。

## 升级哪个组件？ {#upgrade}

| 操作 | 更新对象 | 是否自动重启 Mihomo |
| --- | --- | --- |
| `python -m pip install -U chatclash` | 当前 Python 环境中的 CLI 和依赖 | 否；也不替换引擎 |
| `chatclash mihomo update` | 磁盘上的 Mihomo 二进制 | 否；需显式重启 |
| `chatclash sub update` | 本机生成的 YAML | 否；需显式校验、重载 |

详见[运行与维护](operations.md)。

## 相关链接

- [配置与 ChatEnv](configuration.md) · [CLI 树](cli-tree.md)
- [PyPI 安装包](https://pypi.org/project/chatclash/) · [源代码与问题反馈](https://github.com/ChatArch/ChatClash)
- [ChatArch 文档入口](https://arch.gh.wzhecnu.cn/)
