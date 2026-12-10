# 沃德组织整套迁移与最快部署指南

> 适用场景：当前 Happy 组织中的 `科研复刻Agent` 仅用于开发测试。最终需要把
> **整套智能体、控制台、Worker、数据库和验收文档能力全部迁移到沃德组织与目标部署机**，
> 同时继续使用现有阿里云公网 IP 作为沃德控制台的公网入口。

配套的迁移问答、当前健康检查、Caddyfile、环境变量键名和数据 schema 见：

```text
docs/handoff/wode-migration/
```

## 0. 先看结论

不要在沃德组织复用 Happy 组织的 `FEISHU_APP_ID`、`FEISHU_APP_SECRET` 或
`tenant_key`。飞书自建应用属于创建它的组织，跨组织不能直接复用。

最终采用的不是“ECS 控制面 + 远端 Worker”，而是：

```text
飞书客户端
  │ HTTPS
  ▼
阿里云公网 IP 101.37.12.137
沃德专用域名：reproduty-wode.101.37.12.137.sslip.io
  │ 仅保留 Caddy + SSH/WireGuard 反向代理
  ▼
沃德目标部署机
  ├─ FastAPI 控制台
  ├─ 飞书事件 sidecar
  ├─ SQLite、日志、证据和云文档记录
  └─ 本机受控执行器（真实训练与评估）
```

阿里云公网 IP 绑定在 ECS 上，不能通过修改 `.env` 自动“搬到”另一台机器。保留现有
公网地址最简单、最稳定的方法是：

1. 将整套应用部署到沃德目标机。
2. 目标机只监听 `127.0.0.1:8787`。
3. 目标机主动建立到阿里云 ECS 的安全反向隧道。
4. 阿里云 ECS 只保留现有 Caddy，将 HTTPS 请求转发给隧道。

这样沃德控制台使用同一个阿里云公网 IP，但拥有独立域名，不影响当前 Happy 开发测试
环境：

```text
https://reproduty-wode.101.37.12.137.sslip.io
```

现有 Happy 环境继续使用：

```text
https://reproduty.101.37.12.137.sslip.io
```

沃德组织需要完成一套独立配置：

1. 新建沃德自建应用 `科研复刻Agent`。
2. 在沃德目标机运行完整 ReproDuty，包括控制台、sidecar 和本地执行器。
3. 将沃德成员 OAuth、机器人事件和验收文档文件夹绑定到新租户。
4. 阿里云 ECS 迁移完成后不再运行 ReproDuty，只承担公网入口。

## 1. 选择最省事的部署方式

### 本次采用：目标机跑全套 + 阿里云独立域名反向隧道

适合：

- 目标机通过 dsh harness、SSH 或内网管理。
- 不能给目标机单独分配公网 IP。
- 必须继续使用当前阿里云公网 IP。

最终配置：

- 目标机：运行控制台、sidecar、SQLite 和本地 Worker。
- ECS：Caddy 增加沃德专用域名，通过反向隧道转发到目标机。
- 两个组织使用不同的 sslip.io 域名和不同飞书 App，不会串租户。
- `REPRODUTY_WORKER_ENABLED=true`。
- 不再需要单独的 `.env.worker` 或 `reproduty-worker.service`。

### 备选：阿里云 EIP 直接绑定到目标机

仅当目标机与 ECS 属于同一云账号、同一地域，且目标机可以直接承接公网 EIP 时使用。
绑定期间原 ECS 会失去该公网 IP，飞书会出现短暂不可用。普通课题组网络通常不适合
这个方案，优先使用反向隧道。

## 2. 实施前需要准备

### 2.1 沃德组织侧

需要以下至少一项权限：

- 企业自建应用创建权限；或
- 能联系沃德组织管理员代为创建和发布应用。

如果只能使用普通员工账号，不能完成新应用的发布、权限申请和可用范围设置。

### 2.2 沃德目标部署机

目标机需要运行整套系统：

- Linux x86_64。
- 2 vCPU、2 GiB 内存、20 GiB 磁盘。
- Python 3.11+、Git、curl。
- 能够出站访问阿里云 ECS、GitHub、Gitee 和 PyPI。
- 不需要公网 IP，也不需要开放入站端口。
- 若要执行 GPU 项目，提前安装正确的 NVIDIA 驱动。

### 2.3 阿里云公网入口

继续使用当前 ECS 公网 IP `101.37.12.137`，沃德环境使用独立域名：

```text
https://reproduty-wode.101.37.12.137.sslip.io
```

需准备：

- 阿里云安全组允许 TCP `22`、`443`。
- ECS 上现有 Caddy 和 Happy 开发环境保留，不停止现有 `reproduty` 服务。
- 目标机能够 SSH 到 ECS。
- 沃德隧道使用 ECS 的 `127.0.0.1:8788`，现有 Happy 服务继续占用 `8787`。

如果已有课题组自有域名，保持不变即可：

```text
https://reproduty-wode.101.37.12.137.sslip.io
```

`nip.io` 可能被飞书 OAuth 拒绝，不要使用。

### 2.4 数据迁移范围

本次操作迁移的是**整套应用能力**，不是强制迁移 Happy 开发测试数据：

- 迁移：源码、前端构建、后端、飞书 sidecar、Worker、数据库结构、配置模板和部署脚本。
- 建议不迁移：Happy 开发阶段的 `data/reproduty.db`、工作区、旧任务和旧云文档链接。
- 如必须保留开发任务，可迁移 `data/reproduty.db` 和 `data/reports`；旧验收文档位于
  Happy 组织，沃德服务账号无法直接接管。
- `data/workspaces` 可能包含大量依赖和模型文件，通常不需要迁移。

从干净数据库开始可避免旧的 Happy `open_id`、会话、任务归属和云文档权限混入沃德正式
环境。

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
https://reproduty-wode.101.37.12.137.sslip.io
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
桌面端主页：https://reproduty-wode.101.37.12.137.sslip.io
移动端主页：https://reproduty-wode.101.37.12.137.sslip.io
OAuth 重定向 URL：
https://reproduty-wode.101.37.12.137.sslip.io/api/auth/feishu/callback
H5 可信域名：
reproduty-wode.101.37.12.137.sslip.io
```

三个地址的协议、域名和路径必须完全一致。

### 3.5 发布应用

将可用范围设置为：

- 先限定“测试人员”完成联调；或
- 直接设置为“所有员工”。

提交沃德组织管理员审核并发布。发布前，网页应用主页、OAuth 回调和机器人能力必须
全部已配置。

## 4. 准备沃德目标机应用目录

以下命令以 AutoDL Linux 容器为例。新目录固定使用 `/root/reproduty-wode`，不会
覆盖旧的 `/root/reproduty`，也可以减少环境变量和
systemd 配置的修改。

```bash
mkdir -p /root/reproduty-wode
git clone --depth 1 --branch main \
  https://github.com/ifancy803/reproduty.git /root/reproduty-wode
cd /root/reproduty-wode
```

如果目录已存在：

```bash
cd /root/reproduty-wode
sudo git fetch origin main
sudo git checkout main
sudo git pull --ff-only origin main
```

不要使用 `git reset --hard`。如果机器上已有未提交改动，先备份再处理。

## 5. 在目标机初始化沃德飞书 CLI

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
cd /root/reproduty-wode
sudo cp .env.production.example .env.production
sudo chmod 600 .env.production
sudo nano .env.production
```

最少需要填写：

```dotenv
DEEPSEEK_API_KEY=<沃德可用的 DeepSeek Key>
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_MODEL=deepseek-chat

REPRODUTY_PROJECT_ROOT=/root/reproduty-wode
REPRODUTY_HOST=127.0.0.1
REPRODUTY_PORT=8787
REPRODUTY_PUBLIC_BASE_URL=https://reproduty-wode.101.37.12.137.sslip.io
REPRODUTY_COOKIE_SECURE=true

FEISHU_APP_ID=<沃德新应用 App ID>
FEISHU_APP_SECRET=<沃德新应用 App Secret>
FEISHU_REDIRECT_URI=https://reproduty-wode.101.37.12.137.sslip.io/api/auth/feishu/callback
FEISHU_ALLOWED_TENANT_KEYS=<沃德 tenant_key>
REPRODUTY_ADMIN_OPEN_IDS=<沃德管理员 open_id，多个用逗号分隔>

REPRODUTY_AUTH_MODE=feishu
REPRODUTY_SESSION_SECRET=<至少 48 字节随机串>
REPRODUTY_LLM_SECRET_KEY=<至少 32 字节随机串>
REPRODUTY_ACCESS_TOKEN=<sidecar 内部随机串>

REPRODUTY_FEISHU_BRIDGE_ENABLED=true
REPRODUTY_WORKER_ENABLED=true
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

本方案由目标机同时运行控制面和执行器，因此必须设置：

```dotenv
REPRODUTY_WORKER_ENABLED=true
```

## 8. 在目标机启动整套应用

本节所有命令都在沃德目标机运行。目标是完整替代 ECS 上的 ReproDuty 应用。

### 8.1 安装依赖

RHEL / Alibaba Cloud Linux：

```bash
sudo dnf install -y ca-certificates curl git python3 python3-pip nodejs npm openssh-clients autossh
sudo npm install -g @larksuite/cli@1.0.100
```

Ubuntu / Debian：

```bash
sudo apt-get update
sudo apt-get install -y ca-certificates curl git python3 python3-venv python3-pip \
  nodejs npm openssh-client autossh
sudo npm install -g @larksuite/cli@1.0.100
```

### 8.2 安装 Python 环境

AutoDL 容器使用独立目录，避免覆盖旧的 `/root/reproduty`：

```bash
cd /root/reproduty-wode
python3.11 -m venv .venv
.venv/bin/python -m pip install --upgrade pip setuptools wheel
PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple \
  .venv/bin/python -m pip install ./backend
```

### 8.3 AutoDL 容器启动（本次目标环境）

AutoDL 容器通常没有 systemd。不要执行 `systemctl enable reproduty`。

当前配置已经设置为：

```dotenv
REPRODUTY_FEISHU_BRIDGE_ENABLED=true
REPRODUTY_WORKER_ENABLED=true
REPRODUTY_HOST=127.0.0.1
```

因此飞书长连接和本地 Worker 都由同一个 FastAPI 进程启动，不需要额外 sidecar
服务。

```bash
cd /root/reproduty-wode
chmod +x deploy/linux/install.sh deploy/linux/start.sh
./deploy/linux/install.sh
./deploy/linux/start.sh
```

检查：

```bash
curl -fsS http://127.0.0.1:8787/api/health
tail -n 100 data/reproduty.log
```

期望健康返回包含：

```json
{
  "ok": true,
  "auth_mode": "feishu",
  "worker_enabled": true,
  "feishu_bridge_enabled": true,
  "acceptance_docs": {
    "enabled": true,
    "folder_configured": true
  }
}
```

停止：

```bash
kill "$(cat data/reproduty.pid)"
```

### 8.4 普通 Linux 主机使用 systemd（可选）

仅当目标机是正常 systemd Linux 时使用。AutoDL 容器跳过本节。
systemd 单元把路径固定为 `/opt/reproduty`；使用本节时，应把代码放到该目录，
或同步修改单元文件中的 `WorkingDirectory`、`EnvironmentFile` 和 `ExecStart`。

目标机不再安装 Caddy；公网 TLS 由阿里云 ECS 处理。

```bash
sudo install -m 0644 deploy/ecs/reproduty.service \
  /etc/systemd/system/reproduty.service
sudo install -m 0644 deploy/ecs/reproduty-feishu.service \
  /etc/systemd/system/reproduty-feishu.service
sudo systemctl daemon-reload
sudo systemctl enable --now reproduty reproduty-feishu
```

本机检查：

```bash
curl -fsS http://127.0.0.1:8787/api/health
```

应包含：

```json
{
  "ok": true,
  "auth_mode": "feishu",
  "worker_enabled": true,
  "feishu_bridge_enabled": false,
  "acceptance_docs": {
    "enabled": true,
    "folder_configured": true
  }
}
```

`worker_enabled=true` 表示训练就在这台沃德目标机执行，不再使用独立 Worker。

## 9. 用阿里云公网 IP 暴露沃德控制台

### 9.1 为什么不能直接把公网 IP 填到目标机

`101.37.12.137` 是绑定在阿里云 ECS 上的公网地址。目标机不能仅在
`REPRODUTY_PUBLIC_BASE_URL` 中填写这个 IP 就接收公网流量。

本次方案是在同一个公网 IP 下新增沃德专用子域名：

```text
https://reproduty-wode.101.37.12.137.sslip.io
```

它和现有 Happy 开发域名解析到同一个公网 IP，但由 Caddy 使用不同 Host 转发：

```text
Happy:
reproduty.101.37.12.137.sslip.io
  → ECS 127.0.0.1:8787

Wode:
reproduty-wode.101.37.12.137.sslip.io
  → ECS 127.0.0.1:8788
  → SSH 反向隧道
  → 沃德目标机 127.0.0.1:8787
```

现有 Happy 开发测试环境不需要停机。

### 9.2 在 ECS 增加沃德域名

先备份 Caddy 配置：

```bash
sudo cp /etc/caddy/Caddyfile /etc/caddy/Caddyfile.before-wode
```

在 Caddyfile 末尾追加：

```caddyfile
https://reproduty-wode.101.37.12.137.sslip.io {
    encode zstd gzip
    reverse_proxy 127.0.0.1:8788
    header {
        Strict-Transport-Security "max-age=31536000; includeSubDomains"
        X-Content-Type-Options "nosniff"
        Referrer-Policy "strict-origin-when-cross-origin"
    }
}
```

验证并重载：

```bash
sudo caddy validate --config /etc/caddy/Caddyfile
sudo systemctl reload caddy
```

不要删除原有 `reproduty.101.37.12.137.sslip.io` 配置。

### 9.3 建立目标机到 ECS 的反向隧道

在沃德目标机生成专用密钥：

```bash
sudo ssh-keygen -t ed25519 \
  -f /root/.ssh/reproduty-wode-edge \
  -N '' \
  -C 'reproduty-wode-edge'
```

将公钥加入 ECS 的 `root` 授权列表：

```bash
sudo cat /root/.ssh/reproduty-wode-edge.pub
```

在 ECS 上将该公钥追加到：

```text
/root/.ssh/authorized_keys
```

回到目标机，预置 ECS Host Key：

```bash
sudo mkdir -p /root/.ssh
sudo chmod 700 /root/.ssh
sudo ssh-keyscan -H 101.37.12.137 >> /root/.ssh/known_hosts
```

测试隧道：

```bash
ssh -NT \
  -i /root/.ssh/reproduty-wode-edge \
  -R 127.0.0.1:8788:127.0.0.1:8787 \
  root@101.37.12.137
```

另开一个终端，在 ECS 检查：

```bash
curl -fsS http://127.0.0.1:8788/api/health
```

成功后按 `Ctrl+C`。

#### AutoDL 容器启动隧道

AutoDL 无法使用 systemd，使用 `autossh` 在后台自动重连：

```bash
cd /root/reproduty-wode
mkdir -p data

nohup autossh -M 0 -NT \
  -o ExitOnForwardFailure=yes \
  -o ServerAliveInterval=30 \
  -o ServerAliveCountMax=3 \
  -i /root/.ssh/reproduty-wode-edge \
  -R 127.0.0.1:8788:127.0.0.1:8787 \
  root@101.37.12.137 \
  >> data/edge-tunnel.log 2>&1 &

echo $! > data/edge-tunnel.pid
```

检查：

```bash
ps -ef | grep '[a]utossh'
tail -n 50 data/edge-tunnel.log
```

#### 普通 systemd Linux 启动隧道（可选）

AutoDL 跳过本节。普通 Linux 可以创建：

```bash
sudo tee /etc/systemd/system/reproduty-edge-tunnel.service >/dev/null <<'EOF'
[Unit]
Description=ReproDuty Wode edge reverse tunnel
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
ExecStart=/usr/bin/ssh -NT \
  -o ExitOnForwardFailure=yes \
  -o ServerAliveInterval=30 \
  -o ServerAliveCountMax=3 \
  -i /root/.ssh/reproduty-wode-edge \
  -R 127.0.0.1:8788:127.0.0.1:8787 \
  root@101.37.12.137
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable --now reproduty-edge-tunnel
sudo journalctl -u reproduty-edge-tunnel -f
```

### 9.4 公网检查

```bash
curl -fsS \
  https://reproduty-wode.101.37.12.137.sslip.io/api/health \
  | python3 -m json.tool
```

打开：

```text
https://reproduty-wode.101.37.12.137.sslip.io
```

该地址只接受配置在 `FEISHU_ALLOWED_TENANT_KEYS` 中的沃德租户登录。

### 9.5 回滚

沃德隧道是独立域名和独立端口，不影响现有 Happy 环境。

AutoDL 容器停止隧道：

```bash
kill "$(cat /root/reproduty-wode/data/edge-tunnel.pid)"
```

普通 systemd 主机停止隧道：

```bash
sudo systemctl stop reproduty-edge-tunnel
```

Wode 域名会暂时不可用，但现有 Happy 开发环境仍正常运行。修复后重新：

```bash
cd /root/reproduty-wode
nohup autossh -M 0 -NT \
  -o ExitOnForwardFailure=yes \
  -o ServerAliveInterval=30 \
  -o ServerAliveCountMax=3 \
  -i /root/.ssh/reproduty-wode-edge \
  -R 127.0.0.1:8788:127.0.0.1:8787 \
  root@101.37.12.137 \
  >> data/edge-tunnel.log 2>&1 &
echo $! > data/edge-tunnel.pid
```

普通 systemd 主机也可以：

```bash
sudo systemctl start reproduty-edge-tunnel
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
6. AutoDL 的 `/root/reproduty-wode/data/reproduty.log` 包含：

```text
claimed task=...
stage=RUNNING
stage=EVALUATING
completed ... status=SUCCEEDED
```

查看：

```bash
tail -f /root/reproduty-wode/data/reproduty.log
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
cd /root/reproduty-wode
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
| 控制面能打开但任务不运行 | 目标机 `worker_enabled` 是否为 `true`、`reproduty` 服务是否 active、任务是否已确认 |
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
