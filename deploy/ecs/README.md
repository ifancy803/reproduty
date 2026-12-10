# 阿里云 ECS 部署指南

该流程面向一台运行 Alibaba Cloud Linux 3 的 ECS，使用 systemd 托管后端、
飞书事件 sidecar 和 Caddy。它不要求 Docker，也不会占用已有的 `80` 端口。

推荐拓扑：

```text
飞书网页应用 / 浏览器
        │ HTTPS 443
        ▼
      Caddy
        │ 127.0.0.1:8787
        ▼
     FastAPI
        ▲
        │ 内部 HTTP + 签名会话
  Feishu sidecar
        │
        └─ lark-cli event consume
```

## 1. 准备 ECS 和网络

至少需要：

- 2 vCPU、2 GiB 内存、20 GiB 以上磁盘。
- 公网 IPv4。
- 安全组开放 TCP `22`、`80`、`443`。
- 安装包中包含已经构建好的 `frontend/dist`。

如果公网 IP 为 `101.37.12.137`，没有自有域名时使用：

```text
https://reproduty.101.37.12.137.sslip.io
```

`sslip.io` 会把主机名解析到公网 IP。飞书 OAuth 会拒绝 `nip.io` 这类回调域名，
因此本流程使用 `sslip.io`；生产环境更推荐绑定课题组自有域名。

先检查端口占用：

```bash
sudo ss -lntp | grep -E ':(80|443|8787)\b' || true
sudo ps -eo pid,ppid,etime,args | grep -E 'node|express|nginx|caddy|uvicorn' | grep -v grep || true
```

本部署为兼容 ECS 上已有的 `:80` Express 服务，Caddy 的 HTTP 监听端口设为
`8080`，只对外提供 `443` HTTPS。证书通过 TLS-ALPN 获取，不要求接管 `80`。
不要在没有确认的情况下停止原有 Express 服务。

## 2. 上传并解压部署包

在本机项目目录生成 Linux 包：

```powershell
.\scripts\package_linux_bundle.ps1 `
  -OutputPath .\reproduty-ecs.tar.gz
```

上传后校验并解压：

```bash
sha256sum /root/reproduty-ecs.tar.gz
sudo mkdir -p /opt/reproduty
sudo tar -xzf /root/reproduty-ecs.tar.gz -C /opt/reproduty
```

部署包不能包含 `.env`、`.env.production`、虚拟环境、数据库、工作区和 Git 元数据。

## 3. 写入生产环境文件

从模板创建：

```bash
sudo cp /opt/reproduty/.env.production.example /opt/reproduty/.env.production
sudo chmod 600 /opt/reproduty/.env.production
sudo chown root:root /opt/reproduty/.env.production
```

文件必须是标准的一行一个 `KEY=VALUE`，值内不要包含换行。至少确认：

```dotenv
REPRODUTY_HOST=127.0.0.1
REPRODUTY_PORT=8787
REPRODUTY_PUBLIC_BASE_URL=https://reproduty.101.37.12.137.sslip.io
REPRODUTY_AUTH_MODE=feishu
REPRODUTY_COOKIE_SECURE=true
REPRODUTY_WORKER_ENABLED=true
REPRODUTY_FEISHU_BRIDGE_ENABLED=false
REPRODUTY_LARK_CLI=/usr/local/bin/lark-cli
REPRODUTY_RUNNER_MODE=local
FEISHU_REDIRECT_URI=https://reproduty.101.37.12.137.sslip.io/api/auth/feishu/callback
FEISHU_ALLOWED_TENANT_KEYS=<目标组织 tenant_key>
REPRODUTY_ADMIN_OPEN_IDS=<管理员 open_id，多个用逗号分隔>
```

同时填写飞书应用凭证、随机会话密钥、模型加密主密钥和可选的初始
DeepSeek 配置。正式运行后，模型也可以由管理员在工作台动态新增和切换。

注意：`reproduty.service` 会强制设置
`REPRODUTY_FEISHU_BRIDGE_ENABLED=false`，避免后端和 sidecar 同时消费同一条
飞书长连接事件。`reproduty-feishu.service` 负责唯一的事件消费。sidecar 使用
`REPRODUTY_ACCESS_TOKEN` 作为内部回推凭据；该值必须是长随机串，不能发给普通用户。

## 4. 执行安装

```bash
sudo chmod +x /opt/reproduty/deploy/ecs/bootstrap.sh
sudo SITE_ADDRESS=reproduty.101.37.12.137.sslip.io \
  /opt/reproduty/deploy/ecs/bootstrap.sh
```

脚本会完成：

1. 安装系统依赖。
2. 安装 Node.js 22 和飞书官方 `lark-cli`。
3. 准备 Python 3.11+ 虚拟环境。
4. 安装后端依赖和已构建的前端。
5. 写入 `lark-cli` 应用配置，不打印 App Secret。
6. 安装系统软件源中的 Caddy，自动申请和续期 HTTPS 证书。
7. 安装并启动三个 systemd 服务。

## 5. 服务和健康检查

```bash
sudo systemctl enable --now reproduty reproduty-feishu caddy
sudo systemctl status reproduty reproduty-feishu caddy --no-pager
```

本机健康检查：

```bash
curl -fsS http://127.0.0.1:8787/api/health | python3 -m json.tool
```

应包含：

```json
{
  "ok": true,
  "auth_mode": "feishu",
  "feishu_bridge_enabled": false
}
```

公网检查：

```bash
curl -fsS https://reproduty.101.37.12.137.sslip.io/api/health | python3 -m json.tool
```

也可以执行自动验收：

```bash
sudo chmod +x /opt/reproduty/deploy/ecs/verify.sh
sudo /opt/reproduty/deploy/ecs/verify.sh
```

脚本会检查环境文件权限、必需变量、三个 systemd 服务、本机健康接口与公网
HTTPS，并在输出中避免打印任何密钥。

查看日志：

```bash
sudo journalctl -u reproduty -n 150 --no-pager
sudo journalctl -u reproduty-feishu -n 150 --no-pager
sudo journalctl -u caddy -n 150 --no-pager
```

## 6. 飞书开放平台配置

在目标组织的飞书开放平台中打开“科研复刻Agent”：

1. 添加“网页应用”能力。
2. PC 和移动端主页填写：

   ```text
   https://reproduty.101.37.12.137.sslip.io
   ```

3. “安全设置 > 重定向 URL”填写：

   ```text
   https://reproduty.101.37.12.137.sslip.io/api/auth/feishu/callback
   ```

4. “安全设置 > H5 可信域名”填写：

   ```text
   reproduty.101.37.12.137.sslip.io
   ```

5. 机器人事件订阅使用长连接，订阅
   `im.message.receive_v1`。
6. 应用权限至少包含单聊消息读取/发送、用户身份信息和 `offline_access`。
   用户身份还需要 `contact:user.base:readonly`，用于 OAuth 读取登录用户基本信息。
7. 将版本可用范围设置为“全部成员”或“所有员工”，发布新版本并确认审批通过。

本项目的 Web 工作台面向目标组织的全部飞书登录成员开放。普通成员只能查看和操作
自己的任务；管理员由 `REPRODUTY_ADMIN_OPEN_IDS` 指定，可查看会话全部任务并执行
重试、转人工和模型配置等管理操作。

在 ECS 上初始化 CLI：

```bash
sudo /usr/local/bin/lark-cli config init \
  --app-id "$FEISHU_APP_ID" \
  --app-secret-stdin \
  --brand feishu
```

Secret 应从环境文件读取后通过标准输入传入，不要写在命令历史或聊天记录中。

## 7. 验收

在飞书机器人单聊中依次发送：

```text
/help
/status
/demo success
```

确认能看到引导卡、状态卡、受理卡、进度卡和最终报告卡。

然后发送自然语言任务，例如：

```text
复现 https://github.com/octocat/Hello-World，accuracy 0.95，
命令 {python} main.py，超时 120
```

应先生成“复现任务草案”，不会立即执行。回复：

```text
确认
```

任务才进入现有 LangGraph 状态机，并在同一会话中回推执行结果。

最后从飞书工作台打开网页应用，确认经过飞书 OAuth 后可以访问任务列表；
未登录或非白名单租户不能访问 API。

## 8. 升级

```bash
sudo systemctl stop reproduty-feishu reproduty
sudo tar -xzf /root/reproduty-ecs-new.tar.gz -C /opt/reproduty
sudo chmod 600 /opt/reproduty/.env.production
cd /opt/reproduty
sudo .venv/bin/python -m pip install ./backend
sudo systemctl start reproduty reproduty-feishu
sudo systemctl reload caddy
```

升级前备份：

```bash
sudo tar -czf /root/reproduty-data-$(date +%F).tar.gz \
  /opt/reproduty/data /opt/reproduty/.env.production
```

## 9. 常见问题

### HTTPS 证书申请失败

确认公网 `443` 可从外部访问，`sslip.io` 解析到当前公网 IP，并检查：

```bash
getent hosts reproduty.101.37.12.137.sslip.io
sudo journalctl -u caddy -n 200 --no-pager
```

如果 `:80` 已被其他服务占用，保持 Caddy 的 `http_port 8080` 配置，不要删除。

### 后端提示认证配置不完整

检查环境文件是否每行一个变量，且 `REPRODUTY_SESSION_SECRET`、
`FEISHU_REDIRECT_URI`、`FEISHU_ALLOWED_TENANT_KEYS` 均非空。

### 飞书消息没有回复

```bash
sudo systemctl status reproduty-feishu --no-pager
sudo journalctl -u reproduty-feishu -f
/usr/local/bin/lark-cli doctor
```

确认只运行一个事件消费者，且开放平台已发布包含机器人能力和事件订阅的版本。

### 数据在哪里

- SQLite 任务和草案：`/opt/reproduty/data/reproduty.db`
- LangGraph checkpoints：`/opt/reproduty/data/langgraph.db`
- 工作区：`/opt/reproduty/data/workspaces/`
- 报告：`/opt/reproduty/data/reports/`

不要把 `.env.production` 或 `data/` 提交到 Git。
