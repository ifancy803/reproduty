# 部署端 Worker

该服务只领取并执行复现任务，不提供公网 Web 服务。ECS 是控制面，部署端
Worker 负责克隆仓库、安装依赖、训练、评估并回传证据。

## 1. Worker 配置

复制模板：

```bash
cp .env.worker.example .env.worker
chmod 600 .env.worker
```

至少设置：

```dotenv
REPRODUTY_PROJECT_ROOT=/opt/reproduty
REPRODUTY_WORKER_CONTROL_URL=https://reproduty.example.org
REPRODUTY_WORKER_TOKEN=<与 ECS 的 REPRODUTY_WORKER_TOKEN 相同>
REPRODUTY_WORKER_ID=lab-gpu-workstation
```

ECS 控制面必须设置相同的 `REPRODUTY_WORKER_TOKEN`，并保持
`REPRODUTY_WORKER_ENABLED=false`，避免 ECS 再次本地执行任务。

## 2. Linux Worker

```bash
cd /opt/reproduty
python3.11 -m venv .venv
.venv/bin/python -m pip install ./backend
sudo useradd --system --home /opt/reproduty --shell /sbin/nologin reproduty || true
sudo chown -R reproduty:reproduty /opt/reproduty/data
sudo install -m 0644 deploy/worker/reproduty-worker.service \
  /etc/systemd/system/reproduty-worker.service
sudo systemctl daemon-reload
sudo systemctl enable --now reproduty-worker
```

## 3. Windows Worker

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -i https://pypi.tuna.tsinghua.edu.cn/simple .\backend
Copy-Item .env.worker.example .env.worker
# 编辑 .env.worker，填入控制面地址和 Worker Token
.\scripts\run_remote_worker.ps1
```

Windows 的 `.env.worker` 需要把项目根目录改为实际路径，例如：

```dotenv
REPRODUTY_PROJECT_ROOT=D:\reproduty
```

可通过任务计划程序设置登录后自动启动：

```powershell
$action = New-ScheduledTaskAction `
  -Execute "powershell.exe" `
  -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$PWD\scripts\run_remote_worker.ps1`"" `
  -WorkingDirectory $PWD
$trigger = New-ScheduledTaskTrigger -AtLogOn
Register-ScheduledTask `
  -TaskName "ReproDuty Deployment Worker" `
  -Action $action `
  -Trigger $trigger `
  -Description "Runs research reproduction tasks on this machine"
```

## 4. 验证

1. ECS 的 `/api/health` 应显示 `worker_enabled=false`。
2. 在飞书发送 `/demo success`。
3. 部署端 Worker 日志应出现 `claimed`、`stage=RUNNING`、`completed`。
4. ECS 任务详情的环境快照应包含部署端 `worker_id`。

## 5. 安全边界

- Worker Token 只保存在 ECS 与部署端环境文件中。
- Worker API 不接受浏览器会话替代令牌。
- 部署端仍受仓库主机、可执行文件和超时白名单约束。
- 当前为单 Worker 串行执行，不具备任务租约和断线自动恢复。

