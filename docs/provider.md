# 服务商账号与签到

`chatclash provider` 支持 XMRth 的 SSPanel 登录、账号查询和签到流程。安装 CLI 后即可使用，无需启动 Mihomo。登录不会改动本机代理或订阅。其他 SSPanel 站点的页面和接口可能不同。

## 首次登录

默认站点是 `https://xmrth.lol`。请先确认账号属于目标站点。使用其他服务商时，在 `login` 前加上 `--base-url https://provider.example` 并指定独立的 `-e` 配置名。

凭据文件可使用 `account` 和 `password` 两个字段，或 ChatEnv 的 `CHATCLASH_PROVIDER_EMAIL` 和 `CHATCLASH_PROVIDER_PASSWORD`。请限制该文件的读取权限。默认登录会在本机保存账号、密码和已验证的会话。

配置名不带 `.env` 后缀。凭据文件必须包含账号和密码，不能与 `--email-env` 或 `--password-env` 混用。若文件声明了 `CHATCLASH_PROVIDER_URL`，它必须与所选站点一致。命名配置和凭据文件中的变量引用按字面读取。

```bash
chatclash provider -e xmrth login --credentials-file /path/to/provider.env -I
chatclash provider -e xmrth status --json -I
chatclash provider -e xmrth account --json -I
```

也可以通过变量名提供凭据，避免把实际值写入命令历史。仅需测试登录时，加上 `--no-save`。

```bash
chatclash provider -e xmrth login --no-save \
  --email-env PROVIDER_EMAIL --password-env PROVIDER_PASSWORD -I
```

需要一次性验证码时可加上 `--otp-env PROVIDER_OTP`。ChatClash 不保存一次性验证码。遇到人机验证时，CLI 会停止，无法代为验证。

## 每日签到

```bash
chatclash provider -e xmrth checkin --json -I
```

`checkin` 验证会话后向 `/user/checkin` 发送一次空请求体的 POST。服务商确认签到成功时，JSON 的 `status` 为 `checked_in`。明确回复今日已签到时，`status` 为 `already_checked_in`。两种情况都以退出码 0 结束。认证失败、网络错误或无法确认结果时返回非零退出码。

若要每天执行，请用系统定时器调用上述命令。ChatClash 本身不创建定时任务。定时器应与登录时使用同一系统用户、`CHATARCH_HOME` 和 `-e` 配置名。已保存密码的账号可在确认会话过期后运行 `chatclash provider -e xmrth login -I` 重新登录。避免任务重叠。如果 POST 超时，请先核对服务商记录，避免重复提交。

## 命令与参数

下列命令均支持 `--json`。

| 命令 | 用途 |
| --- | --- |
| `provider login` | 登录后访问受保护页面。加上 `--no-save` 时，仅在本次进程中验证登录，后续命令无法复用这次会话。 |
| `provider status` | 在线验证所选账号的会话，缺失或失效时返回非零退出码。 |
| `provider account` | 查询钱包、会员到期日、中继和专线流量、直连流量与使用时间。无法读取的字段在 JSON 中为 `null`。 |
| `provider checkin` | 使用已保存的会话签到一次。 |
| `provider logout` | 清除本机所选账号的会话，保留已保存的凭据。其他设备和浏览器的登录状态不受影响。 |

把公共选项放在子命令前，例如 `chatclash provider -e work --timeout 15 status --json -I`。完整命令树见 `chatclash --tree`。

| 公共选项 | 含义 |
| --- | --- |
| `-e`、`--env-profile NAME` | 选择命名配置，默认为 `xmrth`。不会切换全局活动配置。 |
| `--base-url URL` | 指定服务商的 HTTPS 站点地址。默认读取所选配置，未设置时使用 XMRth。 |
| `--timeout SECONDS` | 每次网络请求的超时秒数，默认 20 秒。 |
| `-i`、`-I` | 分别请求交互和禁用提示。使用 `-I` 且缺少必要输入时立即失败。 |

## 凭据与会话

`CHATARCH_HOME` 默认为 `~/.chatarch`。不同命名配置分别保存凭据和会话。

| 数据 | 位置 |
| --- | --- |
| 服务商地址、账号、密码 | `$CHATARCH_HOME/envs/chatclash/<profile>.env` 中的 `CHATCLASH_PROVIDER_URL`、`CHATCLASH_PROVIDER_EMAIL`、`CHATCLASH_PROVIDER_PASSWORD` |
| ChatEnv TokenStore 的会话 | `$CHATARCH_HOME/tokens/ChatClash/<profile>.json` |

凭据和会话文件都含有秘密，请勿写入日志、报告或版本库。客户端管理服务端返回的 Cookie，无需手动复制浏览器请求头。切换站点时，客户端拒绝复用原站点的账号凭据和会话。

## Python 接口

`SSPanelClient` 在进程内维护会话。下面的示例会实际签到一次。

```python
import os
from chatclash.provider import SSPanelClient

client = SSPanelClient("https://xmrth.lol", timeout=20)
client.login(os.environ["PROVIDER_EMAIL"], os.environ["PROVIDER_PASSWORD"])
state = client.status()
summary = client.account()
result = client.checkin()
```

独立客户端不写入 ChatEnv。会话适配层使用的 `export_cookies()` 会返回敏感内容，请勿打印或记录。
