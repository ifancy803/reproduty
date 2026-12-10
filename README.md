# 复证 ReproDuty

> A Feishu-native research reproduction duty agent built with LangGraph, FastAPI,
> SQLite and a trusted local execution gateway.

科研复刻Agent：从飞书或 Web 提交公开论文代码，使用 LangGraph 编排复现流程，在受控本地执行器中运行代码，并将论文指标、运行日志、失败归因和人工接管记录整理为可审计的复现报告。

当前仓库是课题组内部试用版，已经验证飞书 OAuth、机器人文本消息、Card 2.0、
DeepSeek 调用、容器运行、真实 GitHub 仓库复刻、多指标评估和重启持久化。

## 当前能力

- 飞书自建应用机器人接入，支持消息事件和结果通知。
- 飞书应用名称为“科研复刻Agent”，支持启动主动引导和 `/help`。
- 自然语言任务草案：无需记忆 `/repro` 参数，可读取公开仓库 README、依赖和入口文件，
  生成可审阅草案；用户回复“确认”后才进入现有执行状态机。
- LangGraph 有状态流程，包含计划、人工确认、准备、执行、评估、诊断和报告节点。
- LangChain `ChatOpenAI` 适配 DeepSeek，未配置 Key 时自动使用规则回退。
- SQLite 任务库与 LangGraph SQLite checkpointer。
- 受控本地执行器：任务目录隔离、命令白名单、日志脱敏、超时终止。
- 论文解析：arXiv/网页/PDF 文本提取，生成结构化复现要求清单。
- 论文-代码一致性：逐项把清单映射到仓库证据，标记已核验/不一致/待确认。
- 冒烟验证：主实验前默认执行语法编译检查，支持自定义冒烟命令。
- 自动修复循环：预算内生成安全修复命令并重跑，超限转人工。
- 模型配置台：管理员可新增、测试、启停模型，密钥加密保存，任务级模型快照。
- Docker 运行模式与 CPU/内存配额适配器；实验溯源清单记录文件哈希、commit 与命令。
- 6 个确定性演示场景，覆盖通用流程、CV 和多指标时间序列；产品本身不限定学科。
- Web 工作台：总览、任务创建、执行轨迹、日志、指标对比、报告下载。
- 支持本机模式、共享令牌模式和强制飞书租户登录模式。
- 目标飞书组织的全部成员均可通过飞书登录打开 Web 工作台；普通成员按本人任务隔离，
  管理员额外拥有全局查看、重试和转人工权限。
- 飞书会话按角色隔离：成员只能查看本人在当前会话的任务，管理员可查看当前会话全部任务。
- Web 管理员可查看全局任务；管理员由 `REPRODUTY_ADMIN_OPEN_IDS` 配置。

## 技术结构

```text
飞书 / React
    ↓
FastAPI
    ↓
LangGraph StateGraph + SQLite Checkpointer
    ↓
DeepSeek / Rule Fallback
    ↓
Tool Gateway
    ├─ Git repository preparation
    ├─ Trusted local runner
    ├─ Metric extraction
    └─ Report generation
```

## 环境要求

- Python 3.11+。当前开发环境使用 Python 3.12 的 `.venv312`。
- Node.js 20+。
- Git。
- 飞书官方 CLI `lark-cli`，且已完成应用配置和用户授权。
- 生产部署使用 Docker Engine 24+，本项目镜像已在 Docker Engine 29 上构建通过。
- Linux 主机也可以直接使用 `deploy/linux/install.sh` 部署，不要求 Docker。
- Slurm 和 GPU 调度不是第一版必需项；接入真实算力时建议把执行器替换为独立 Worker。

## 安装

```powershell
# 在项目根目录
python -m venv .venv312
.\.venv312\Scripts\python.exe -m pip install -e ".\backend[dev]"

Set-Location frontend
npm install
npm run build
Set-Location ..

Copy-Item .env.example .env -ErrorAction SilentlyContinue
```

项目开发目录已经生成本地 `.env`。随后直接在其中填写：

```dotenv
DEEPSEEK_API_KEY=你的密钥
```

不要提交 `.env`。

部署到课题组时，模型可以在“模型配置”管理页动态新增，密钥加密保存在本地数据库，
不会回传给浏览器。加密主密钥使用：

```dotenv
REPRODUTY_LLM_SECRET_KEY=一段足够长的随机字符串
```

自动修复与执行模式可通过以下环境变量调整：

```dotenv
REPRODUTY_REPAIR_ENABLED=true
REPRODUTY_REPAIR_MAX_ATTEMPTS=3
REPRODUTY_RUNNER_MODE=local
REPRODUTY_RUNNER_DOCKER_IMAGE=python:3.12-slim
REPRODUTY_RUNNER_RESOURCE_CPUS=
REPRODUTY_RUNNER_RESOURCE_MEMORY_MB=0
```

## 启动

开发模式需要两个终端：

```powershell
.\scripts\start_backend.ps1
```

```powershell
.\scripts\start_frontend.ps1
```

Web 工作台：`http://127.0.0.1:5173`

前端构建后，后端也会在 `http://127.0.0.1:8787` 提供静态工作台。

如果飞书成员需要从自己的电脑或手机打开工作台，请将
`REPRODUTY_PUBLIC_BASE_URL` 设置为该成员可访问的局域网地址或 HTTPS 域名。
留空时使用 `http://<REPRODUTY_HOST>:<REPRODUTY_PORT>`。

课程演示也可以使用临时 HTTPS 隧道：

```powershell
.\scripts\start_tunnel.ps1
```

脚本会输出一个可用 HTTPS 地址，将其写入
`REPRODUTY_PUBLIC_BASE_URL` 后重启后端。
临时隧道地址在进程退出后失效，不用于正式交付。

## Windows 课题组 Docker 部署

生产部署不要求公网域名。推荐把项目放在课题组的一台 Windows 机器上，
通过校园局域网或课题组 VPN 访问；但飞书内嵌网页需要可信 HTTPS，
建议配置内部 DNS 名称和可信证书，例如：

```text
https://reproduty.lab.internal
https://reproduty.lab.internal/api/auth/feishu/callback
```

首次安装 Docker Desktop 时使用项目脚本。默认安装到
`F:\Docker\DockerDesktop`，WSL 数据放在 `F:\Docker\Data\WSL`：

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\install_windows_docker.ps1
```

Windows 可能需要经过不止一次重启才能完成组件事务。脚本返回 `3010` 时，
重启后再次运行同一命令；确认 `wsl --version` 可用且
`VirtualMachinePlatform` 已启用后，脚本才会开始安装 Docker Desktop。

初始化生产配置：

```powershell
Copy-Item .env.production.example .env.production
```

在 `.env.production` 中填写飞书应用凭证、租户 Key、内部 HTTPS 地址、
DeepSeek Key 和会话密钥。会话密钥可这样生成：

管理员飞书 Open ID 使用逗号分隔：

```dotenv
REPRODUTY_ADMIN_OPEN_IDS=ou_admin_1,ou_admin_2
```

```powershell
.\.venv312\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
```

启动：

```powershell
.\scripts\start_docker.ps1
docker compose ps
```

`docker-compose.yml` 使用持久卷保存 `data/`，容器重启不会丢失任务和报告。
Docker Desktop 应设置为开机启动，容器策略为 `unless-stopped`。
镜像基于普通 Linux 容器，在 Windows Docker Desktop、Linux Docker Engine
或课题组虚拟机中的 Docker Engine 均可运行。
默认启动包含内部 HTTPS。若只在本机做 HTTP 调试，可使用
`.\scripts\start_docker.ps1 -NoTls`，同时将
`REPRODUTY_COOKIE_SECURE` 设为 `false`。

若没有学校签发的内部证书，可启用 Caddy 内部 HTTPS：

```powershell
.\scripts\export_caddy_ca.ps1
```

然后将 `deploy/caddy-root.crt` 安装到所有组员设备的受信任根证书存储。
没有安装该根证书时，飞书 WebView 可能拒绝打开页面。

### Linux 主机直接部署

Ubuntu/Linux 主机可以使用免 Docker 部署流程：

```bash
mkdir -p /opt/reproduty
tar -xzf reproduty-linux.tar.gz -C /opt/reproduty
cd /opt/reproduty
bash deploy/linux/install.sh
bash deploy/linux/start.sh
curl http://127.0.0.1:8787/api/health
```

安装脚本会检查 Python 3.11+、创建虚拟环境、安装后端并生成首次启动配置。
目标 Linux、NVIDIA GPU 和飞书组织的完整部署步骤见：

- [`TARGET_DEPLOYMENT_GUIDE.md`](TARGET_DEPLOYMENT_GUIDE.md)
- [`ACCEPTANCE_REPORT.md`](ACCEPTANCE_REPORT.md)
- [`docs/deployment/WODE_FAST_DEPLOY.md`](docs/deployment/WODE_FAST_DEPLOY.md)
- [`docs/handoff/wode-migration/README.md`](docs/handoff/wode-migration/README.md)

生成 Linux 部署包：

```powershell
.\scripts\package_linux_bundle.ps1
```

阿里云 ECS 的生产部署使用 systemd、本地 Python、独立的飞书事件 sidecar
和 Caddy 自动 HTTPS。完整步骤见
[`deploy/ecs/README.md`](deploy/ecs/README.md)。

### 飞书网页应用配置

1. 在飞书开发者后台的“添加应用能力”中添加“网页应用”。
2. PC 和移动端主页地址都设置为 `REPRODUTY_PUBLIC_BASE_URL`。
3. 在“安全设置 > 重定向 URL”中加入 `FEISHU_REDIRECT_URI`。
4. 应用权限需要包含 `offline_access`。
5. 创建并发布新版本。

用户从飞书打开网页应用后会先进行 OAuth。后端校验 `tenant_key` 与
`FEISHU_ALLOWED_TENANT_KEYS`，成功后写入 HttpOnly 会话 Cookie。
未登录用户只能看到登录页，无法访问任务 API。

### 飞书验收文档自动归档

任务进入 `SUCCEEDED`、`FAILED`、`NEEDS_HUMAN` 或 `CANCELLED` 后，
系统会生成统一格式的飞书云文档并写入指定 Drive 文件夹。文档记录任务发起人、
执行计划、指标验收、执行轨迹、证据链、论文一致性和风险边界；最终报告卡、
任务列表和任务详情页都会提供文档入口。

服务端使用一次授权后的用户身份创建文档，因此飞书聊天发起的任务也能自动归档。
在部署机完成授权：

```bash
lark-cli auth login --domain docs,drive,contact
```

ECS 部署会安装 `reproduty-lark-auth-refresh.timer`，每 30 分钟使用
`offline_access` 自动续期文档服务授权，避免刷新令牌过期后归档中断。

生产环境配置：

```dotenv
REPRODUTY_ACCEPTANCE_DOC_ENABLED=true
REPRODUTY_ACCEPTANCE_DOC_FOLDER_TOKEN=<Drive 文件夹 token>
REPRODUTY_ACCEPTANCE_DOC_FOLDER_URL=<Drive 文件夹 URL>
REPRODUTY_ACCEPTANCE_DOC_TIMEOUT_SECONDS=120
```

历史任务补档：

```bash
.venv/bin/python scripts/backfill_acceptance_docs.py
```

完整性和发起人审计：

```bash
.venv/bin/python scripts/audit_acceptance_docs.py --strict
```

## 飞书

首次使用：

```powershell
lark-cli config init --new
lark-cli auth login --recommend
lark-cli doctor
```

在 `.env` 中启用事件桥：

```dotenv
REPRODUTY_FEISHU_BRIDGE_ENABLED=true
```

当前机器人支持：

```text
/cv
/demo success
/demo metric-mismatch
/demo dependency-failure
/demo timeout
/demo time-series-forecasting
```

也可以直接用自然语言描述任务，例如：

```text
复现 https://github.com/octocat/Hello-World，accuracy 0.95，
命令 {python} main.py，超时 120
```

Agent 会读取公开仓库的 README、依赖文件和入口文件，返回一张草案卡片，并明确区分
用户指定、自动推断、待补充和风险提示。回复“确认”才开始执行；继续发送自然语言会修改
当前草案；回复“取消”只取消尚未执行的任务草案。

`/cv` 会直接创建并启动一个简单 CV 深度学习任务：
16×16 灰度图形分类、卷积神经网络、训练与精度验证，全程约数秒。

`/demo time-series-forecasting` 会启动一个非 CV 的多指标示例：
季节性自回归预测，并同时核对 MAE 与 RMSE。

发送 `/help` 可随时获取使用引导。服务启动时还会通过
`REPRODUTY_PROACTIVE_GUIDE_ENABLED` 和
`REPRODUTY_GUIDE_MIN_INTERVAL_HOURS` 控制低打扰欢迎卡片，
默认最多每 12 小时发送一次。

飞书交互卡片按钮还需要在开发者后台订阅 `card.action.trigger`。消息接收使用：

```powershell
lark-cli event consume im.message.receive_v1 --as bot
```

## 演示场景

| 场景 | 预期结果 |
|---|---|
| `success` | 指标在容差内，任务成功 |
| `metric-mismatch` | 程序完成，但指标低于论文值 |
| `dependency-failure` | 缺少依赖，自动归因并转人工 |
| `timeout` | 超时进程被终止并转人工 |
| `cv-deep-learning` | TinyVision CNN 训练完成并报告测试精度 |
| `time-series-forecasting` | 时序预测完成，MAE 与 RMSE 均在容差内 |

Web 新建任务，或运行：

```powershell
.\scripts\demo.ps1 -Fixture success
```

## 测试

```powershell
.\scripts\check.ps1
```

或分别运行：

```powershell
.\.venv312\Scripts\python.exe -m pytest -q backend\tests
Set-Location frontend
npm run build
```

后端启动后，可运行可重复的多场景 API 验收：

```powershell
.\scripts\test_api_scenarios.ps1 `
  -BaseUrl http://127.0.0.1:8787 `
  -TokenFile .\.env
```

脚本会覆盖鉴权拒绝/放行、无效任务校验、成功复现、指标不符、依赖失败、
超时、CNN 和多指标时序预测，并检查运行证据与报告是否生成。

运行容器级扩展验收：

```powershell
.\scripts\test_container_acceptance.ps1 `
  -BaseUrl http://127.0.0.1:8787 `
  -Token acceptance-token
```

扩展验收覆盖公开 GitHub 仓库克隆、科学计数法、多指标缺失/超差、
环境准备成功/失败、非法命令、非法 URL、并发排队、失败重试、
人工升级、状态边界和报告下载。当前版本在上述 24 项扩展用例中全部通过。

## 安全边界

本地执行器只适合可信演示仓库，不能视为强安全沙箱。不得在未隔离环境中执行来源不明的科研代码。Windows Docker 部署可用于 Web/API 和 Agent 控制面，真实科研代码建议通过独立 Worker、Docker 沙箱或 Slurm 执行，并设置 CPU、内存、显存、网络和运行时间配额。

## 数据存储位置

第一版所有复现数据均保存在本机项目目录：

| 内容 | 位置 |
|---|---|
| 任务、运行、指标、证据和飞书消息去重 | `data/reproduty.db` |
| LangGraph 中断点与流程状态 | `data/langgraph.db` |
| 每次复现的 Markdown 报告 | `data/reports/<task_id>.md` |
| 仓库副本、运行目录和生成产物 | `data/workspaces/<task_id>/<run_id>/` |

飞书中保留任务卡片和状态通知，但代码副本、执行日志、指标证据和报告正文不以附件形式上传。使用 DeepSeek 时，任务元数据和经过脱敏的有限日志片段会发送给 DeepSeek 用于规划和诊断。

生产模式通过飞书 OAuth 登录，并使用 HttpOnly 签名会话 Cookie。
共享令牌模式只用于课程演示、临时联调或尚未接入飞书的局域网部署；
不要把含令牌的链接转发给无关人员。

## 目录

```text
backend/app/graph.py       LangGraph 流程
backend/app/runner.py      受控本地执行器
backend/app/llm.py         DeepSeek 与规则回退
backend/app/feishu.py      飞书事件桥
backend/app/natural.py     自然语言任务草案规划器
backend/app/main.py        FastAPI 接口与静态前端
frontend/src/              React 工作台
fixtures/                  六个复现演示仓库
docs/superpowers/          设计文档与实施计划
deploy/linux/              Linux 免 Docker 部署脚本
deploy/ecs/                阿里云 ECS + systemd + Caddy 部署
TARGET_DEPLOYMENT_GUIDE.md 目标 Linux/飞书组织部署指南
```
