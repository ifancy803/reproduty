# 沃德组织最快部署指南

> 适用场景：当前 Happy 组织中的 `科研复刻Agent` 仅用于开发测试，需要把系统部署到沃德组织，并因当前账号权限有限而创建新的飞书自建应用。

## 0. 先看结论

不要在沃德组织复用 Happy 组织的 `FEISHU_APP_ID`、`FEISHU_APP_SECRET` 或
`tenant_key`。飞书自建应用属于创建它的组织，跨组织不能直接复用。

沃德组织需要完成一套独立配置：

1. 新建沃德自建应用 `科研复刻Agent`。
2. 使用沃德应用凭证启动一套独立的 ReproDuty 控制面。
3. 将沃德成员 OAuth 登录、机器人事件和验收文档文件夹绑定到新租户。
4. 训练任务由目标部署机 Worker 执行。

推荐拓扑：

```text
沃德飞书
  │ 网页应用 OAuth / 机器人长连接
  ▼
公网 HTTPS 控制面（FastAPI + lark-cli sidecar + SQLite）
  ▲
  │ 出站 HTTPS + Worker Token
  │
目标部署机 Worker（GPU/CPU 训练、评估、回传日志）
```

控制面只保存状态、日志、证据和云文档链接，不在 ECS 上训练。目标部署机只需能够
出站访问控制面，不需要开放公网端口。

## 1. 选择最省事的部署方式

### 方式 A：目标 Linux 机有公网 80/443（一台机器完成）

适合目标机本身有公网 IP，或学校能把一个 HTTPS 域名反向代理到该机器。

- 控制面和 Worker 都在这台机器。
- 配置简单，不依赖额外 ECS。
- `REPRODUTY_WORKER_ENABLED=true`，任务在本机受控执行器运行。

### 方式 B：目标机只有内网/SSH（推荐当前实施）

适合目标机只能通过 dsh harness、SSH 或内网访问。

- 公网控制面部署在一台可访问的 Linux 主机。
- 目标机只安装 Worker。
- 控制面 `REPRODUTY_WORKER_ENABLED=false`。
- 目标机通过出站 HTTPS 领取任务并执行。

如果目标机没有对飞书客户端可达的 HTTPS 地址，必须使用方式 B；仅 SSH 可达的地址
不能作为飞书网页应用主页，也不能作为 OAuth 回调。

## 2. 实施前需要准备

### 2.1 沃德组织侧

需要以下至少一项权限：

- 企业自建应用创建权限；或
- 能联系沃德组织管理员代为创建和发布应用。

如果只能使用普通员工账号，不能完成新应用的发布、权限申请和可用范围设置。

### 2.2 服务器侧

控制面最低配置：

- Linux x86_64。
- 2 vCPU、2 GiB 内存、20 GiB 磁盘。
- Python 3.11+、Git、curl。
- 公网 IPv4，开放 TCP `80`、`443`。
- 一个能够被飞书客户端访问的 HTTPS 地址。

没有自有域名时，可先用 `sslip.io`：

```text
https://reproduty.<公网IP>.sslip.io
```

`nip.io` 可能被飞书 OAuth 拒绝，不要使用。

### 2.3 目标 Worker 侧

- Linux 或 Windows 10/11。
- Python 3.11+。
- Git。
- 能够访问 GitHub、Gitee、PyPI 和控制面 HTTPS。
- 若要训练 GPU 项目，宿主机需要提前安装正确的 NVIDIA 驱动。

## 3. 在沃德组织创建新智能体

进入沃德组织的飞书开放平台，创建企业自建应用：

```text
应用名称：科研复刻Agent
应用描述：面向课题组的科研复现 Agent，接收公开论文代码仓库，自动执行可审计复现、
记录证据、生成飞书验收文档并回传任务报告。
```

创建后记录以下信息，不要发到群聊或提交到 Git：

```text
FEISHU_APP_ID=cli_xxx
FEISHU_APP_SECRET=xxx
```

### 3.1 添加应用能力

在“添加应用能力”中启用：

- 机器人
- 网页应用

网页应用的 PC 主页和移动端主页稍后填写：

```text
https://reproduty.<沃德域名或公网地址>
```

### 3.2 添加权限

在“权限管理”中搜索并添加以下最小功能集。后台显示名称可能因版本不同而变化，
以权限标识为准：

| 权限标识 | 用途 |
|---|---|
| `im:message` | 机器人接收、发送单聊和群消息 |
| `contact:user.base:readonly` | OAuth 获取登录成员基本信息 |
| `profile:user_profile:read` | 读取用户资料 |
| `docx:document:create` | 创建验收云文档 |
| `docx:document:readonly` | 读取验收文档 |
| `docx:document:write_only` | 覆盖更新验收文档 |
| `docs:document.content:read` | 读取文档正文 |
| `docs:permission.member:create` | 将验收文档授权给任务发起人 |
| `drive:drive.metadata:readonly` | 查询验收文档文件夹 |
| `offline_access` | 自动续期文档服务授权 |

如果需要接收卡片行为回调，再添加卡片事件订阅能力。当前卡片主要使用
`open_url` 链接，正常查看卡片和打开控制台不依赖额外服务端回调。

### 3.3 配置事件与回调

在“事件与回调”中：

1. 使用**长连接**接收事件。
2. 订阅机器人事件：

```text
im.message.receive_v1
```

3. 如需处理卡片按钮回调，再订阅：

```text
card.action.trigger
```

不要在控制面和 sidecar 同时开启两套事件消费者，否则同一条消息可能被处理两次。

### 3.4 配置网页应用安全项

在网页应用与安全设置中填写：

```text
桌面端主页：https://reproduty.<沃德域名或公网地址>
移动端主页：https://reproduty.<沃德域名或公网地址>
OAuth 重定向 URL：
https://reproduty.<沃德域名或公网地址>/api/auth/feishu/callback
H5 可信域名：
reproduty.<沃德域名或公网地址>
```

三个地址的协议、域名和路径必须完全一致。

### 3.5 发布应用

将可用范围设置为：

- 先限定“测试人员”完成联调；或
- 直接设置为“所有员工”。

提交沃德组织管理员审核并发布。发布前，网页应用主页、OAuth 回调和机器人能力必须
全部已配置。

## 4. 准备控制面机器

以下命令以 Linux 为例。目标路径固定使用 `/opt/reproduty`，可以减少环境变量和
systemd 配置的修改。

```bash
sudo mkdir -p /opt/reproduty
sudo git clone --depth 1 --branch main \
  https://github.com/ifancy803/reproduty.git /opt/reproduty
cd /opt/reproduty
```

如果目录已存在：

```bash
cd /opt/reproduty
sudo git fetch origin main
sudo git checkout main
sudo git pull --ff-only origin main
```

不要使用 `git reset --hard`。如果机器上已有未提交改动，先备份再处理。

## 5. 初始化沃德飞书 CLI

安装 `lark-cli`：

```bash
sudo dnf install -y nodejs npm git python3 python3-pip
sudo npm install -g @larksuite/cli@1.0.100
```

Ubuntu/Debian 使用：

```bash
sudo apt-get update
sudo apt-get install -y nodejs npm git python3 python3-venv python3-pip
sudo npm install -g @larksuite/cli@1.0.100
```

初始化沃德应用，不要在命令行直接写 App Secret：

```bash
sudo /usr/local/bin/lark-cli config init \
  --app-id '<沃德 FEISHU_APP_ID>' \
  --app-secret-stdin \
  --brand feishu
```

命令等待输入时，从密码输入、临时文件或 harness 安全输入框传入沃德应用 Secret。

授权一个沃德文档服务账号：

```bash
sudo /usr/local/bin/lark-cli auth login \
  --domain docs,drive,contact
```

按终端提示打开授权地址，使用沃德组织中有权访问目标文档文件夹的账号确认。

读取并记录该账号的 `tenant_key` 和 `open_id`：

```bash
sudo /usr/local/bin/lark-cli api GET \
  /open-apis/authen/v1/user_info \
  --as user \
  --format json
```

结果示例：

```json
{
  "data": {
    "name": "沃德管理员",
    "open_id": "ou_xxx",
    "tenant_key": "沃德 tenant_key"
  }
}
```

`tenant_key` 必须填写到 `FEISHU_ALLOWED_TENANT_KEYS`，不能继续使用 Happy 组织的值。

## 6. 创建验收文档文件夹

在沃德账号的飞书云空间创建文件夹：

```text
科研复刻Agent文档集
```

确保第 5 步授权的文档服务账号可以编辑该文件夹。浏览器 URL 通常类似：

```text
https://<沃德域名>/drive/folder/<FOLDER_TOKEN>
```

记录：

```text
REPRODUTY_ACCEPTANCE_DOC_FOLDER_TOKEN=<FOLDER_TOKEN>
REPRODUTY_ACCEPTANCE_DOC_FOLDER_URL=<完整文件夹 URL>
```

## 7. 生成生产配置

```bash
cd /opt/reproduty
sudo cp .env.production.example .env.production
sudo chmod 600 .env.production
sudo nano .env.production
```

最少需要填写：

```dotenv
DEEPSEEK_API_KEY=<沃德可用的 DeepSeek Key>
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_MODEL=deepseek-chat

REPRODUTY_PROJECT_ROOT=/opt/reproduty
REPRODUTY_HOST=127.0.0.1
REPRODUTY_PORT=8787
REPRODUTY_PUBLIC_BASE_URL=https://reproduty.<沃德域名或公网地址>
REPRODUTY_COOKIE_SECURE=true

FEISHU_APP_ID=<沃德新应用 App ID>
FEISHU_APP_SECRET=<沃德新应用 App Secret>
FEISHU_REDIRECT_URI=https://reproduty.<沃德域名或公网地址>/api/auth/feishu/callback
FEISHU_ALLOWED_TENANT_KEYS=<沃德 tenant_key>
REPRODUTY_ADMIN_OPEN_IDS=<沃德管理员 open_id，多个用逗号分隔>

REPRODUTY_AUTH_MODE=feishu
REPRODUTY_SESSION_SECRET=<至少 48 字节随机串>
REPRODUTY_LLM_SECRET_KEY=<至少 32 字节随机串>
REPRODUTY_ACCESS_TOKEN=<sidecar 内部随机串>

REPRODUTY_FEISHU_BRIDGE_ENABLED=false
REPRODUTY_WORKER_ENABLED=false
REPRODUTY_WORKER_TOKEN=<独立 Worker 长随机 Token>
REPRODUTY_LARK_CLI=/usr/local/bin/lark-cli

REPRODUTY_ACCEPTANCE_DOC_ENABLED=true
REPRODUTY_ACCEPTANCE_DOC_FOLDER_TOKEN=<沃德验收文件夹 token>
REPRODUTY_ACCEPTANCE_DOC_FOLDER_URL=<沃德验收文件夹 URL>
REPRODUTY_ACCEPTANCE_DOC_TIMEOUT_SECONDS=120
```

生成随机密钥：

```bash
python3 -c 'import secrets; print(secrets.token_urlsafe(48))'
python3 -c 'import secrets; print(secrets.token_urlsafe(32))'
```

如果控制面和训练在同一台目标机，并且该机器有公网 HTTPS，可设置：

```dotenv
REPRODUTY_WORKER_ENABLED=true
```

如果采用独立的公网控制面 + 目标 Worker，保持：

```dotenv
REPRODUTY_WORKER_ENABLED=false
```

## 8. 启动控制面

Alibaba Cloud Linux / RHEL 系：

```bash
cd /opt/reproduty
sudo SITE_ADDRESS='reproduty.<沃德域名或公网地址>' \
  bash deploy/ecs/bootstrap.sh
```

如果目标系统不是 `dnf` 系列，改用 Python 环境、Caddy/Nginx HTTPS 反向代理和
systemd 手工安装；关键是：

```text
HTTPS 443 → Caddy/Nginx → 127.0.0.1:8787
```

检查：

```bash
sudo systemctl status reproduty reproduty-feishu caddy --no-pager
curl -fsS http://127.0.0.1:8787/api/health
curl -fsS https://reproduty.<沃德域名或公网地址>/api/health
```

期望包含：

```json
{
  "ok": true,
  "auth_mode": "feishu",
  "worker_enabled": false,
  "feishu_bridge_enabled": false,
  "acceptance_docs": {
    "enabled": true,
    "folder_configured": true
  }
}
```

## 9. 部署目标机 Worker

### 9.1 Linux 目标机

```bash
sudo mkdir -p /opt/reproduty
sudo git clone --depth 1 --branch main \
  https://github.com/ifancy803/reproduty.git /opt/reproduty

cd /opt/reproduty
python3.11 -m venv .venv
.venv/bin/python -m pip install \
  -i https://pypi.tuna.tsinghua.edu.cn/simple ./backend

cp .env.worker.example .env.worker
chmod 600 .env.worker
nano .env.worker
```

填写：

```dotenv
REPRODUTY_PROJECT_ROOT=/opt/reproduty
REPRODUTY_WORKER_CONTROL_URL=https://reproduty.<沃德域名或公网地址>
REPRODUTY_WORKER_TOKEN=<与控制面完全一致>
REPRODUTY_WORKER_ID=wode-lab-gpu-01
REPRODUTY_WORKER_POLL_SECONDS=3
```

启动：

```bash
chmod +x deploy/worker/reproduty-worker.service
mkdir -p /opt/reproduty/data
useradd --system --home /opt/reproduty --shell /sbin/nologin reproduty || true
chown -R reproduty:reproduty /opt/reproduty/data

sudo install -m 0644 deploy/worker/reproduty-worker.service \
  /etc/systemd/system/reproduty-worker.service
sudo systemctl daemon-reload
sudo systemctl enable --now reproduty-worker
sudo journalctl -u reproduty-worker -f
```

### 9.2 Windows 目标机

```powershell
git clone --depth 1 --branch main `
  https://github.com/ifancy803/reproduty.git D:\reproduty

cd D:\reproduty
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install `
  -i https://pypi.tuna.tsinghua.edu.cn/simple .\backend

Copy-Item .env.worker.example .env.worker
notepad .env.worker
.\scripts\run_remote_worker.ps1
```

Windows 的 `.env.worker` 中必须写：

```dotenv
REPRODUTY_PROJECT_ROOT=D:\reproduty
REPRODUTY_WORKER_CONTROL_URL=https://reproduty.<沃德域名或公网地址>
REPRODUTY_WORKER_TOKEN=<与控制面完全一致>
REPRODUTY_WORKER_ID=wode-lab-windows-01
REPRODUTY_WORKER_POLL_SECONDS=3
```

设置登录后自动运行：

```powershell
$action = New-ScheduledTaskAction `
  -Execute "powershell.exe" `
  -Argument "-NoProfile -ExecutionPolicy Bypass -File `"D:\reproduty\scripts\run_remote_worker.ps1`"" `
  -WorkingDirectory "D:\reproduty"

$trigger = New-ScheduledTaskTrigger -AtLogOn

Register-ScheduledTask `
  -TaskName "ReproDuty Deployment Worker" `
  -Action $action `
  -Trigger $trigger `
  -Description "Runs research reproduction jobs on this workstation"
```

## 10. 最短联调流程

在沃德飞书中打开 `科研复刻Agent`，完成 OAuth 登录，然后依次发送：

```text
/help
/status
/demo success
```

成功标准：

1. 网页应用能打开控制台。
2. 机器人能够回复帮助卡和最终报告卡。
3. 最终报告卡出现“查看飞书验收文档”。
4. 文档出现在沃德组织的目标文件夹。
5. 控制台任务列表和详情页显示沃德任务发起人。
6. Worker 日志包含：

```text
claimed task=...
stage=RUNNING
stage=EVALUATING
completed ... status=SUCCEEDED
```

再测试失败场景：

```text
/demo metric-mismatch
/demo dependency-failure
```

确认失败任务同样生成验收文档，且文档链接可以打开。

## 11. 历史任务补档与审计

控制面执行：

```bash
cd /opt/reproduty
.venv/bin/python scripts/backfill_acceptance_docs.py
.venv/bin/python scripts/audit_acceptance_docs.py --strict
```

成功标准：

```text
failed = 0
missing_names = 0
missing_urls = 0
document_status = CREATED
```

## 12. 常见问题

| 现象 | 优先检查 |
|---|---|
| 网页应用打不开 | HTTPS 证书、443 端口、沃德域名 DNS、飞书 H5 可信域名 |
| OAuth 返回 `redirect_uri` 错误 | 环境变量、飞书安全设置、网页应用主页三处 URL 必须完全相同 |
| 机器人不回复 | 是否发布新版本、`im.message.receive_v1` 是否订阅、sidecar 是否只有一个实例 |
| 控制面能打开但任务不运行 | 控制面是否 `worker_enabled=false`、Worker Token 是否一致、Worker 是否在线 |
| 验收文档生成失败 | `lark-cli whoami` 用户身份、目标文件夹权限、文档权限 scope、文件夹 token |
| 发起人显示 open_id | 文档权限不足以读取姓名；补 `contact:user.base:readonly` 后重新生成 |
| 卡片没有验收文档按钮 | 任务是否已进入终态、`acceptance_doc_status` 是否为 `CREATED` |
| 任务重复执行 | 不要同时启动内置 worker 和远端 Worker |
| 刷新令牌过期 | 确认 `reproduty-lark-auth-refresh.timer` 为 active |

## 13. 不要泄露的配置

以下内容不得提交到 GitHub、写入部署说明正文或发送到群聊：

- `FEISHU_APP_SECRET`
- `DEEPSEEK_API_KEY`
- `REPRODUTY_WORKER_TOKEN`
- `REPRODUTY_SESSION_SECRET`
- `REPRODUTY_LLM_SECRET_KEY`
- `REPRODUTY_ACCESS_TOKEN`

交付给沃德实施人员时，只提供本 Markdown、公开仓库地址和部署包；密钥由沃德管理员在
目标机现场填写。
