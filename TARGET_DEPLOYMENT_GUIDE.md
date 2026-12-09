# 科研复刻Agent：目标 Linux 主机部署指南

本指南用于把“科研复刻Agent”部署到目标 Ubuntu 主机，并接入目标飞书组织。

目标环境信息来自现有终端：

- 主机类型：AutoDL 私有云容器
- 系统：Ubuntu 22.04.5 LTS
- 主机名：`autodl-container-d5c642a24e-d1cc3edc`
- SSH：`root@10.88.160.14`，端口 `9477`
- GPU：NVIDIA GeForce RTX 5090 × 2

## 1. 部署包

本地部署包：

`F:\A-2026\课程\26-27学年第1学期期末\科研复现值班号-Linux部署包.tar.gz`

SHA-256：

`32190D68E6ED09972FA065F32571920E0BA93376905575BE479E9BFF4A4CAF16`

部署包特点：

- 不含 `.env.production`，不会泄露飞书 Secret、DeepSeek Key 或访问令牌。
- 已包含生产前端，不需要目标机安装 Node.js 才能打开页面。
- 后端使用 Python 3.11+ 虚拟环境，不要求 Docker。
- 默认数据目录为部署目录下的 `data/`。

建议部署目录：

`/root/reproduty`

## 2. 在 Harness 中上传部署包

在目标机 Harness 中把本地部署包上传到：

`/root/科研复现值班号-Linux部署包.tar.gz`

如果 Harness 只支持英文文件名，可改名为：

`/root/reproduty-linux.tar.gz`

上传后先校验 SHA-256：

```bash
sha256sum /root/reproduty-linux.tar.gz
```

必须得到：

```text
32190D68E6ED09972FA065F32571920E0BA93376905575BE479E9BFF4A4CAF16  /root/reproduty-linux.tar.gz
```

不一致时不要继续部署。

## 3. 检查目标机环境

执行：

```bash
cat /etc/os-release
uname -a
nvidia-smi
python3 --version || true
node --version || true
npm --version || true
```

至少应确认：

- `nvidia-smi` 能看到两张 RTX 5090。
- Python 3.11+ 可用，或系统允许脚本自动安装 uv/Python 3.11。
- 目标机能够访问 `pypi.org` 和 GitHub。

## 4. 解压和安装

```bash
mkdir -p /root/reproduty
tar -xzf /root/reproduty-linux.tar.gz -C /root/reproduty
cd /root/reproduty
bash deploy/linux/install.sh
```

安装脚本会：

1. 查找 Python 3.11、3.12。
2. 如果找不到，安装 uv 并安装 Python 3.11。
3. 创建 `/root/reproduty/.venv`。
4. 安装后端依赖。
5. 首次运行时生成 `.env.production`。
6. 生成随机的共享访问令牌和会话密钥。

首次配置为 `token` 模式，先用于验证服务本身，不直接连接飞书。

## 5. 第一次启动和本机验证

启动：

```bash
cd /root/reproduty
bash deploy/linux/start.sh
```

健康检查：

```bash
curl http://127.0.0.1:8787/api/health
```

正常结果应包含：

```json
{"ok":true,"auth_mode":"token","worker_enabled":true}
```

查看令牌模式入口：

```bash
/root/reproduty/.venv/bin/python - <<'PY'
from pathlib import Path
values = {}
for line in Path("/root/reproduty/.env.production").read_text().splitlines():
    if "=" in line and not line.startswith("#"):
        key, value = line.split("=", 1)
        values[key] = value
print(f"http://127.0.0.1:8787/?token={values['REPRODUTY_ACCESS_TOKEN']}")
PY
```

不要把这个带令牌的 URL 发到公开群。

查看日志：

```bash
tail -f /root/reproduty/data/reproduty.log
```

停止：

```bash
cd /root/reproduty
bash deploy/linux/stop.sh
```

## 6. 检查目标机是否可被课题组成员访问

值班号当前监听 `0.0.0.0:8787`。

查看容器 IP：

```bash
hostname -I
```

在课题组成员设备上测试：

```text
http://目标机内网IP:8787/api/health
```

如果无法访问，需要课题组网络管理员完成以下任一配置：

1. AutoDL 私有云端口映射。
2. 校园网/VPN 路由放通。
3. Nginx/Caddy 反向代理和内网 DNS。

仅能 SSH 访问的机器无法作为飞书网页应用使用。

## 7. 在目标飞书组织创建应用

必须使用目标组织的飞书管理员或自建应用开发者账号创建应用。

当前个人组织里的 App ID 不能跨组织复用。

建议步骤：

1. 登录目标飞书组织：`沃德-纪易`。
2. 打开飞书开放平台开发者后台。
3. 创建“企业自建应用”。
4. 应用名称填写：`科研复刻Agent`。
5. 添加“机器人”能力。
6. 添加“网页应用”能力。
7. 记录 App ID 和 App Secret。
8. 在权限管理中至少开通：
   - `offline_access`
   - 获取用户基本信息
   - 获取与发送单聊、群组消息
   - 读取用户发给机器人的单聊消息
   - 获取群组中用户 @ 机器人的消息
9. 在“事件与回调”中订阅：
   - `im.message.receive_v1`
   - `card.action.trigger`
10. 在“安全设置”中登记网页应用主页和 OAuth 回调 URL。

把课题组管理员“沃德”的飞书 Open ID 写入：

```dotenv
REPRODUTY_ADMIN_OPEN_IDS=ou_沃德的实际OpenID
```

普通成员只应看到自己在当前飞书会话创建的任务；管理员可以查看当前会话的
全部任务。不要把所有成员的 Open ID 都加入管理员名单。

回调 URL 必须是公网或组员可访问的内网 HTTPS：

```text
https://你的地址/api/auth/feishu/callback
```

## 8. 切换到飞书登录模式

先备份当前配置：

```bash
cd /root/reproduty
cp .env.production .env.production.token.bak
chmod 600 .env.production.token.bak
```

设置环境变量。以下值必须替换，不要把真实 Secret 提交到 Git：

```bash
export TARGET_FEISHU_APP_ID='cli_xxxxxxxxxxxxxxxx'
export TARGET_FEISHU_APP_SECRET='xxxxxxxxxxxxxxxx'
export TARGET_TENANT_KEY='xxxxxxxxxxxxxxxx'
export TARGET_PUBLIC_BASE_URL='https://reproduty.example.edu.cn'
export TARGET_ADMIN_OPEN_IDS='ou_沃德的实际OpenID'
```

写入生产配置：

```bash
cd /root/reproduty
.venv/bin/python - <<'PY'
import os
from pathlib import Path

path = Path("/root/reproduty/.env.production")
updates = {
    "FEISHU_APP_ID": os.environ["TARGET_FEISHU_APP_ID"],
    "FEISHU_APP_SECRET": os.environ["TARGET_FEISHU_APP_SECRET"],
    "FEISHU_ALLOWED_TENANT_KEYS": os.environ["TARGET_TENANT_KEY"],
    "REPRODUTY_ADMIN_OPEN_IDS": os.environ["TARGET_ADMIN_OPEN_IDS"],
    "FEISHU_REDIRECT_URI": os.environ["TARGET_PUBLIC_BASE_URL"].rstrip("/")
        + "/api/auth/feishu/callback",
    "REPRODUTY_PUBLIC_BASE_URL": os.environ["TARGET_PUBLIC_BASE_URL"].rstrip("/"),
    "REPRODUTY_AUTH_MODE": "feishu",
    "REPRODUTY_COOKIE_SECURE": "true",
    "REPRODUTY_FEISHU_BRIDGE_ENABLED": "true",
    "REPRODUTY_PROACTIVE_GUIDE_ENABLED": "true",
}

lines = path.read_text(encoding="utf-8").splitlines()
seen = set()
result = []
for line in lines:
    key = line.split("=", 1)[0] if "=" in line and not line.startswith("#") else ""
    if key in updates:
        result.append(f"{key}={updates[key]}")
        seen.add(key)
    else:
        result.append(line)
for key, value in updates.items():
    if key not in seen:
        result.append(f"{key}={value}")
path.write_text("\n".join(result) + "\n", encoding="utf-8")
path.chmod(0o600)
PY
```

清除当前 shell 中的敏感变量：

```bash
unset TARGET_FEISHU_APP_SECRET
```

不要使用 `cat .env.production`，避免 Secret 出现在远程日志。

## 9. 安装飞书机器人 CLI

网页 OAuth 登录不依赖 Node.js，但机器人消息事件需要 `lark-cli`。

先检查：

```bash
node --version
npm --version
```

需要 Node.js 20 或更高版本。

如果目标机有 conda，但没有 Node：

```bash
conda create -y -n reproduty-node -c conda-forge nodejs=20
conda activate reproduty-node
```

安装固定版本 CLI：

```bash
npm install -g @larksuite/cli@1.0.100
lark-cli --version
```

初始化当前目标应用：

```bash
printf '%s' '真实AppSecret' |
  lark-cli config init \
    --app-id '真实AppID' \
    --app-secret-stdin \
    --brand feishu
```

不要将以上命令连同真实 Secret 保存到 shell 历史或日志。

检查：

```bash
lark-cli config show
lark-cli doctor
```

如果 `lark-cli` 不在启动进程的 PATH 中，需要在 `.env.production` 写入绝对路径：

```dotenv
REPRODUTY_LARK_CLI=/root/.local/bin/lark-cli
```

## 10. 重启服务并验证飞书

```bash
cd /root/reproduty
bash deploy/linux/stop.sh
bash deploy/linux/start.sh
curl http://127.0.0.1:8787/api/health
```

正常结果：

```json
{
  "ok": true,
  "auth_mode": "feishu",
  "feishu_bridge_enabled": true
}
```

验证未登录 API 被拒绝：

```bash
curl -i http://127.0.0.1:8787/api/tasks
```

应返回 HTTP 401。

验证 OAuth 跳转：

```bash
curl -I 'http://127.0.0.1:8787/api/auth/feishu/start?return_to=%2F'
```

应返回 302，并跳转到 `accounts.feishu.cn`。

## 11. 配置 HTTPS

飞书网页应用应使用 HTTPS。

如果单位已有 Nginx、Caddy 或统一网关，按以下反向代理目标配置：

```text
https://你的域名  ->  http://127.0.0.1:8787
```

反向代理必须保留：

- `Host`
- `X-Forwarded-Proto: https`
- Cookie

证书必须被组员设备信任。

个人测试可以使用 Cloudflare Tunnel、Tunnelmole 等临时 HTTPS，但地址变化后必须同步修改：

- `REPRODUTY_PUBLIC_BASE_URL`
- `FEISHU_REDIRECT_URI`
- 飞书网页应用主页
- 飞书安全设置中的重定向 URL

## 12. 启动持久化

先检查目标容器是否使用 systemd：

```bash
ps -p 1 -o comm=
```

如果结果是 `systemd`，可创建系统服务：

```bash
cat > /etc/systemd/system/reproduty.service <<'EOF'
[Unit]
Description=ReproDuty Research Reproduction Duty Agent
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=/root/reproduty
EnvironmentFile=/root/reproduty/.env.production
ExecStart=/root/reproduty/.venv/bin/uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8787
Restart=always
RestartSec=5
User=root

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable --now reproduty
systemctl status reproduty
```

如果 PID 1 不是 systemd，AutoDL 容器通常不适合直接写 systemd。应使用平台的常驻任务/Harness supervisor，或在实例启动脚本中执行：

```bash
cd /root/reproduty && bash deploy/linux/start.sh
```

## 13. 数据和备份

重要数据：

```text
/root/reproduty/data/reproduty.db
/root/reproduty/data/langgraph.db
/root/reproduty/data/reports/
/root/reproduty/data/workspaces/
```

备份：

```bash
backup_time=$(date +%Y%m%d-%H%M%S)
tar -czf "/root/reproduty-backup-${backup_time}.tar.gz" \
  /root/reproduty/data \
  /root/reproduty/.env.production
```

`.env.production` 含敏感凭据，备份文件必须限制权限：

```bash
chmod 600 /root/reproduty-backup-*.tar.gz
```

AutoDL 实例重建前必须确认数据是否在持久磁盘中。

## 14. 最终验收

依次完成：

### 14.1 服务健康

```bash
curl -s http://127.0.0.1:8787/api/health
```

### 14.2 token 模式验证

切换飞书前，应至少跑通一次后端测试：

```bash
cd /root/reproduty
.venv/bin/python -m pytest backend/tests -q
```

### 14.3 飞书 OAuth

用普通组员账号从飞书工作台打开应用，确认：

- 能进入登录页。
- 点击登录后跳转飞书授权。
- 授权后进入工作台。
- 非白名单租户无法登录。

### 14.4 机器人

在飞书私聊机器人发送：

```text
/help
```

应收到使用引导卡片。

随后发送：

```text
/demo success
```

应收到任务卡片，任务完成后再次收到结果卡片。

### 14.5 GPU 任务

提交一个 GPU 训练仓库时，在运行命令前确认：

```bash
nvidia-smi
```

任务命令由受控本地执行器启动，继承目标进程的 GPU 环境。第一版执行器不是强安全沙箱，只允许可信仓库。

## 15. 常见故障

### `python3` 版本低于 3.11

重新执行：

```bash
cd /root/reproduty
bash deploy/linux/install.sh
```

### `pip` 找不到包

检查网络：

```bash
curl -I https://pypi.org/simple/
```

必要时配置单位内部 PyPI 镜像。

### 8787 被占用

```bash
ss -lntp | grep 8787
```

停止旧进程后重新启动。

### 飞书 OAuth 报 `redirect_uri` 不合法

以下三个值必须逐字符一致：

- `.env.production` 中的 `FEISHU_REDIRECT_URI`
- 飞书安全设置中的重定向 URL
- 浏览器地址中的协议、域名、端口、路径

### 飞书登录成功但机器人无响应

检查：

```bash
lark-cli doctor
docker ps 2>/dev/null || true
tail -n 100 /root/reproduty/data/reproduty.log
```

确认：

- `REPRODUTY_FEISHU_BRIDGE_ENABLED=true`
- `REPRODUTY_LARK_CLI` 指向可执行文件
- `im.message.receive_v1` 已订阅
- `card.action.trigger` 已订阅
- 飞书应用版本已发布

## 16. 安全要求

- 不要把 `.env.production`、App Secret、DeepSeek Key 上传到 Git。
- 不要将含 token 的 URL 转发到公开群。
- 第一版执行器是“可信本地执行器”，不是强沙箱。
- 不要直接运行来源不明的科研代码。
- 面向不可信仓库时应接入隔离 Worker、Docker Sandbox 或 Slurm。
- 为训练任务配置 CPU、内存、GPU、网络和运行时间配额。

## 17. 交付截图建议

最终验收时保存以下证据：

1. `nvidia-smi` 显示两张 RTX 5090。
2. `/api/health` 返回 `auth_mode=feishu`。
3. 飞书 OAuth 登录成功页面。
4. 飞书 `/help` 卡片。
5. `/demo success` 任务创建卡片。
6. 任务完成卡片。
7. 复现详情页的多指标对比和执行证据。
8. Markdown 报告下载结果。
