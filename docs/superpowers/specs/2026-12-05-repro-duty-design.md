# 科研复现值班号设计

日期：2026-12-05

项目代号：复证 ReproDuty

## 1. 背景与目标

### 1.1 问题

科研代码复现通常依赖个人经验：需要查找论文、确认代码版本、准备 Python/GPU 环境、寻找正确启动命令、处理依赖冲突，并在结果不一致时判断问题来源。这个过程重复、耗时，而且复现证据往往散落在终端记录和个人笔记里。

### 1.2 产品目标

第一版做一个聚焦的科研代码复现智能体：

- 用户可以在飞书中提交公开论文仓库的复现任务。
- 系统创建隔离任务工作区，检查代码与依赖，执行预定义命令并采集日志和指标。
- 系统将复现结果与用户填写的论文指标进行比较。
- 失败时给出有证据的分类、修复建议和人工升级入口。
- 成功时归档代码版本、环境、命令、指标和复现报告。
- 提供一个可视化工作台，展示任务状态、执行轨迹、结果和统计指标。

### 1.3 成功标准

- 从飞书提交一个复现任务后，用户能收到可交互的飞书卡片。
- 系统至少能稳定执行 4 个本地测试场景：成功、指标不一致、依赖失败、执行超时。
- 系统能在飞书和 Web 工作台同步展示同一任务的状态与结果。
- 复现报告包含代码 commit、环境锁、执行命令、日志摘要、指标对比和证据链接。
- 失败结果可升级为人工处理，并保留完整执行上下文。
- 课程演示可在 5 分钟内完成完整流程。

## 2. 范围

### 2.1 第一版范围

- 单个课题组工作空间。
- 第一版 Web 工作台只在本机运行和访问，不开放公网。
- 公开 GitHub 仓库和受控的本地演示仓库。
- 受信任本地执行器。
- Python 项目优先。
- 用户手工提供论文结果或指标，不自动解析论文全文。
- 飞书机器人单聊和测试群。
- Web 工作台、任务详情、执行日志和结果报告。
- Feishu 多维表格镜像任务台账。
- DeepSeek 的 OpenAI-compatible 大模型接口；本地 `.env` 配置，密钥不进入版本库。
- 可插拔 Docker 和 Slurm 执行器接口，第一版不实现真实 GPU 作业。

### 2.2 非目标

- 不允许执行任意不可信代码作为生产级沙箱。
- 不自动下载或解析受限论文 PDF。
- 不自动判断论文的全部科研结论。
- 不直接访问课题组私有代码、数据或模型权重。
- 不实现多租户、计费或正式工单系统。
- 不在第一版自动训练大型模型或消耗真实 GPU 配额。

### 2.3 反目标

- 不做只会回答 README 问题的知识库机器人。
- 不让大模型自由拼接 Shell 命令。
- 不只展示“执行成功”，却没有证据和结果一致性检查。
- 不把本地开发执行器包装成安全沙箱。
- 不将飞书作为任务调度和状态存储的唯一系统。

## 3. 方案选择

### 方案 A：本地控制面 + 飞书交互 + Web 工作台

后端维护任务、执行器和报告，飞书负责消息和审批，Web 负责完整可视化。

优点：

- 能真实执行代码并读取运行反馈。
- 飞书接入成本低，适合课程演示。
- Web 工作台便于展示技术深度和完整状态。
- 执行器可逐步扩展到 Docker、Slurm 或 Kubernetes。

缺点：

- 需要同时开发后端、飞书适配和 Web 界面。
- 本地执行器只能运行受信任项目。

### 方案 B：多维表格优先的低代码流程

以飞书多维表格作为任务数据库，自动化流程触发执行脚本。

优点：

- 初期搭建快，运营视图直观。
- 飞书内操作路径短。

缺点：

- 不适合复杂状态机、日志流和失败恢复。
- 难以保证执行隔离与可测试性。
- 容易演变成表格自动化，而不是科研复现智能体。

### 方案 C：纯 Web 产品

只提供 Web 工作台，飞书仅发送结果通知。

优点：

- 技术栈简单，界面控制力强。

缺点：

- 没充分利用已经完成的飞书接入。
- 日常值班体验弱，课程展示缺少对话入口。

### 选定方案

采用方案 A。它最符合聚焦版目标，也能自然扩展到真实集群和组内私有仓库。

## 4. 总体架构

```text
飞书客户端
  ├─ 单聊/群聊消息
  └─ 交互卡片操作
          │
          ▼
lark-cli 事件桥
  ├─ im.message.receive_v1
  └─ card.action.trigger
          │ NDJSON
          ▼
FastAPI 控制面
  ├─ Feishu Gateway
  ├─ Task Orchestrator
  ├─ Agent Runtime
  ├─ Policy / Permission Guard
  ├─ Job Queue
  └─ Report Service
          │
    ┌─────┼───────────────┐
    ▼     ▼               ▼
SQLite  本地执行器     Feishu Base
任务库    Git/venv/run   任务台账镜像
          │
          ▼
日志、指标、报告与证据
          │
          ▼
React 工作台
```

飞书凭据由 `lark-cli` 使用系统密钥存储管理，后端不读取或打印 App Secret。

## 5. 关键流程

### 5.1 创建复现任务

1. 用户在飞书单聊或测试群发送公开仓库 URL。
2. 系统解析仓库 URL，创建草稿任务。
3. 机器人回复任务表单卡片，要求补充：
   - 论文链接或论文标题；
   - commit/tag；
   - 预期指标与允许误差；
   - 启动命令；
   - 预计运行时间和资源要求；
   - 是否允许安装依赖。
4. 后端校验 URL、commit、命令和资源上限。
5. 系统生成执行计划，用户确认后入队。

### 5.2 受控复现

1. 创建独立任务目录。
2. 克隆仓库并切换到指定 commit。
3. 检查项目清单、README 和启动命令。
4. 创建 Python 虚拟环境并安装锁定依赖。
5. 在超时和资源上限内执行任务。
6. 实时采集 stdout、stderr、退出码、耗时和产物。
7. 解析 JSON 或指定正则格式的指标。
8. 与预期指标比较，生成结果状态。

### 5.3 失败归因

失败类型至少包括：

- 仓库或 commit 不存在；
- 项目结构不完整；
- 依赖安装失败；
- Python/系统版本冲突；
- 启动命令错误；
- 数据或模型文件缺失；
- 运行时异常；
- 超时；
- 指标不一致；
- 非确定性结果。

规则引擎先提取确定性证据，再由诊断智能体生成解释。诊断结果必须引用日志片段和运行记录。

### 5.4 人工接管

以下情况自动进入 `NEEDS_HUMAN`：

- 置信度低于配置阈值；
- 需要访问私有数据或凭据；
- 需要超出资源上限；
- 检测到潜在恶意代码；
- 连续两次自动修复失败；
- 用户点击“转人工”。

值班人员可在 Web 工作台或飞书卡片中：

- 查看完整日志和证据；
- 修改启动命令；
- 延长超时；
- 重新运行；
- 标记无法复现；
- 填写人工结论。

### 5.5 报告与归档

每次运行生成 Markdown 报告：

- 任务信息；
- 论文与代码来源；
- commit 和仓库摘要；
- 环境锁；
- 执行命令；
- 指标对比；
- 失败分类；
- 证据片段；
- 自动诊断；
- 人工结论；
- 可复现性结论和下一步建议。

报告可保存到本地，并同步为飞书文档。

## 6. 智能体设计

### 6.1 设计原则

- 大模型负责理解、规划和解释，不直接拥有 Shell 权限。
- 所有外部操作通过结构化 Tool Gateway。
- 执行参数必须通过 schema、白名单和资源策略校验。
- 每个自动结论必须关联日志或运行证据。
- 不确定时转入人工处理。

### 6.2 Agent 角色

第一版采用 LangGraph 编排多个能力节点，不为了“多智能体”而拆分角色。

#### Intake Agent

- 提取仓库、论文、commit、指标和资源需求。
- 判断缺失字段并生成表单。

#### Planner Agent

- 阅读 README 和项目结构。
- 推荐安装与运行命令。
- 生成可审阅的执行计划。

#### Diagnostician Agent

- 在失败后读取日志摘要。
- 选择失败类别。
- 给出证据、置信度和最多三个修复建议。

#### Report Agent

- 将结构化执行数据写入固定报告模板。
- 不自行修改指标或隐藏失败。

### 6.3 Tool Gateway

允许的工具：

```text
validate_repo_url
clone_repository
checkout_commit
list_repository_files
read_repository_file
create_python_environment
install_dependencies
run_command
read_run_log
extract_metrics
compare_metrics
create_report
send_feishu_card
create_human_escalation
```

禁止：

- 任意 Shell 字符串直接来自模型；
- 访问环境变量中的密钥；
- 修改系统目录；
- 读取任务目录以外的用户文件；
- 自动执行删除、提权或持久化命令。

## 7. 执行器设计

### 7.1 接口

```python
class Runner(Protocol):
    def prepare(task, workspace) -> PreparationResult: ...
    def run(task, workspace, limits) -> RunResult: ...
    def collect_artifacts(task, workspace) -> list[Artifact]: ...
```

### 7.2 本地可信执行器

用于课程演示和受信任公开仓库：

- 每次任务使用独立目录；
- 使用独立 Python 虚拟环境；
- 设置超时和日志大小上限；
- 清理敏感环境变量；
- 只允许配置中标记为 trusted 的仓库；
- 不使用 shell=True；
- 保存完整命令参数和退出码。

本地执行器不被描述为安全沙箱。

### 7.3 后续执行器

- DockerRunner：容器、非 root、资源限制、默认禁网。
- SlurmRunner：生成受控 batch 文件并读取 Slurm 状态。
- KubernetesRunner：Pod/Job 和资源配额。

第一版只定义接口和配置，不要求安装 Docker 或连接真实集群。

## 8. 数据设计

### 8.1 核心实体

#### Project

- id
- name
- owner_open_id
- trusted_repo_hosts
- default_model
- created_at

#### ReproductionTask

- id
- project_id
- title
- repository_url
- paper_url
- commit_sha
- expected_metrics_json
- metric_tolerance_json
- setup_plan_json
- run_command_json
- resource_limits_json
- status
- created_by_open_id
- feishu_chat_id
- feishu_message_id
- created_at
- updated_at

#### Run

- id
- task_id
- attempt
- state
- workspace_path
- environment_snapshot
- started_at
- finished_at
- exit_code
- duration_seconds
- failure_category
- diagnosis_json
- confidence

#### Evidence

- id
- run_id
- kind
- locator
- content
- created_at

#### MetricObservation

- id
- run_id
- name
- observed_value
- expected_value
- tolerance
- passed

#### HumanEscalation

- id
- task_id
- run_id
- assignee_open_id
- reason
- resolution
- status
- created_at
- resolved_at

### 8.2 状态机

```text
DRAFT
→ QUEUED
→ PREPARING
→ RUNNING
→ EVALUATING
→ SUCCEEDED
  or FAILED
  or NEEDS_HUMAN
  or CANCELLED
```

状态转换由后端校验，飞书卡片不能直接写数据库。

## 9. 飞书集成

### 9.1 已完成的连接

- 自建应用 App ID：`<target-tenant-app-id>`
- 应用机器人身份：ready
- 用户身份：ready
- 飞书消息：已验证可发送
- `im.message.receive_v1`：事件预检通过
- 本地凭据位置：`C:\Users\纪易\.lark-cli\config.json`
- App Secret：由 CLI 安全管理，不写入项目代码

### 9.2 事件桥

后端启动 `lark-cli event consume`：

- 订阅 `im.message.receive_v1`
- 订阅 `card.action.trigger`
- 读取 NDJSON
- 按 `message_id` 去重
- 在后台队列处理，不阻塞事件流

交互卡片回调当前尚未在开发者后台订阅，初始化时需要用户完成一次扫码确认。

### 9.3 飞书交互

机器人支持：

- 接收仓库 URL；
- 回复任务表单卡片；
- 展示执行计划；
- 确认或取消任务；
- 显示运行状态；
- 查看报告；
- 转人工、重试和取消。

飞书用于日常操作，Web 工作台用于完整任务管理和证据查看。

### 9.4 主动引导

- 服务启动时检查引导记录。
- 默认最多每 12 小时向配置的飞书用户发送一次使用引导卡片。
- 用户发送 `/help` 时随时返回同版引导。
- 引导卡片提供演示命令、证据存储说明和工作台入口。
- 发送成功后将时间写入本地 `notice_state` 表，防止重启重复打扰。

应用名称已于 2026-12-06 在飞书开发者后台修改为“科研复现值班号”，
并发布 1.0.1 版本。

### 9.5 对话式快速复现

- 用户发送 `/cv` 或包含“复现 CV/计算机视觉/深度学习”的自然语言时，
  系统直接创建 TinyVision CNN 任务并自动进入执行流程。
- TinyVision CNN 使用 16×16 合成图像、卷积层、池化和全连接层进行训练，
  输出测试精度与训练耗时。
- 远程浏览器入口使用临时 HTTPS 隧道；所有任务 API 需要访问令牌。

### 9.6 飞书租户登录

- 生产模式支持 `disabled`、`token` 和 `feishu` 三种认证方式。
- `feishu` 模式使用飞书 OAuth 授权码流程。
- 后端交换 `user_access_token` 后调用用户信息接口。
- 只允许 `tenant_key` 位于 `FEISHU_ALLOWED_TENANT_KEYS` 的成员登录。
- 登录会话使用带 HMAC 签名的 HttpOnly Cookie。
- 未登录用户只能访问登录页；所有任务 API 返回 401。
- OAuth `state` 使用短时效签名载荷，防止回调伪造。
- `token` 模式继续保留给本地调试和临时演示。

## 10. Windows 私有化部署

课题组可在一台 Windows 机器上通过 Docker Compose 部署：

- `reproduty` 容器运行 API、Worker、前端静态资源和飞书事件桥。
- 命名卷保留数据库、报告和任务工作区。
- Docker 重启策略为 `unless-stopped`。
- 不要求固定公网域名，允许通过校园局域网或课题组 VPN 访问。
- 飞书网页应用要求可信 HTTPS，可使用内部 DNS 加学校证书，或 Caddy 内部 CA。
- `.env.production` 保存部署方自己的 App ID、App Secret、租户 Key、
  DeepSeek Key、内部 HTTPS 地址和会话密钥。

## 11. Web 工作台

### 10.1 页面

#### Overview

- 今日任务数；
- 成功、失败、待人工数量；
- 平均复现耗时；
- 常见失败类型；
- 最近任务列表。

#### New Task

- 仓库与 commit；
- 论文来源；
- 预期指标；
- 执行计划预览；
- 风险提示和确认。

#### Task Detail

- 状态时间线；
- 每次尝试；
- 命令与退出码；
- 日志查看器；
- 指标对比；
- 证据卡片；
- 失败归因；
- 人工处理；
- 报告导出。

#### Runs

- 筛选和比较多次运行；
- 查看环境变化、指标变化和失败趋势。

### 10.2 视觉方向

- 深色控制台风格但保持高可读性。
- 顶部显示任务状态和当前阶段。
- 左侧为执行步骤时间线。
- 中间为日志与证据。
- 右侧为指标对比和待人工操作。
- 不使用装饰性机器人头像或聊天式主页。

## 12. API 草图

```text
POST /api/tasks
GET  /api/tasks
GET  /api/tasks/{id}
POST /api/tasks/{id}/confirm
POST /api/tasks/{id}/retry
POST /api/tasks/{id}/cancel
POST /api/tasks/{id}/escalate
GET  /api/runs/{id}
GET  /api/runs/{id}/logs
GET  /api/tasks/{id}/report
GET  /api/metrics/overview
POST /api/feishu/events
```

## 13. 技术栈

- 后端：Python 3.12、FastAPI、Pydantic、sqlite3。
- 前端：React、Vite、TypeScript、Recharts。
- 数据库：SQLite，使用迁移脚本保证结构可升级。
- 队列：数据库任务队列 + 独立 worker 进程。
- 飞书：官方 `@larksuite/cli` 和事件 NDJSON 桥。
- 执行：受控本地 Python 执行器。
- 编排：LangGraph StateGraph、检查点和人工中断恢复。
- 模型适配：LangChain 的 OpenAI-compatible ChatOpenAI 接入 DeepSeek。
- 数据和工具：Pydantic、SQLite、受控 Python Tool Gateway。
- 测试：pytest + Vitest。

不使用大型工作流框架，第一版用显式状态机和结构化工具调用，便于测试与讲解。

## 14. 安全与隐私

- 项目代码不得硬编码 App Secret、模型密钥或用户 token。
- 日志展示前过滤 API Key、Cookie、Authorization 和常见凭据格式。
- 仓库 URL 只允许 HTTPS 和配置中的可信域名。
- 禁止访问任务工作区以外的本地路径。
- 命令以参数数组执行，不通过 Shell 拼接。
- 每次运行限制超时、日志大小和进程数。
- 前端不展示绝对工作区路径。
- 删除任务和删除工作区属于高风险操作，第一版只提供归档。
- 飞书写操作均记录事件来源和操作者。

## 15. 测试与验收

### 14.1 自动化测试

- URL、commit 和命令参数校验。
- 状态机非法转换。
- 日志脱敏。
- 指标容差判断。
- 超时和进程清理。
- 任务重试和幂等。
- 飞书事件去重。
- 模拟事件桥的端到端流程。

### 14.2 演示场景

项目内置 4 个小型样例：

1. 成功复现，指标在容差内。
2. 运行成功，但指标低于论文值。
3. 缺少依赖，诊断后人工处理。
4. 模拟长时间任务，超时后被终止。

4 个内置样例是第一版的验收基线。选择一个稳定的公开仓库做额外演示属于加分项，不作为第一版验收硬条件。

### 14.3 验收清单

- 飞书发送仓库 URL 后收到表单卡片。
- 卡片提交后任务出现在 Web 工作台。
- worker 执行成功后两边状态一致。
- 失败任务展示分类、证据和修复建议。
- 用户可转人工并填写结论。
- 可导出 Markdown 复现报告。
- 指标看板反映任务数据。
- 所有测试通过。

## 16. 分阶段交付

### Phase 1：控制面与样例

- 项目骨架、SQLite、任务状态机。
- 本地执行器。
- 4 个确定性样例。
- Web 任务列表和详情。

### Phase 2：飞书

- 事件桥。
- 消息转任务草稿。
- 表单、确认和状态卡片。
- 卡片回调订阅。

### Phase 3：智能体

- 模型适配器。
- 计划生成。
- 失败归因和证据引用。
- 报告生成。

### Phase 4：完善

- 飞书多维表格镜像。
- 看板统计。
- 演示视频和作业文档。
- Docker/Slurm 适配接口文档。

## 17. 待确认事项

模型服务已确定使用 DeepSeek。默认 Base URL 为 `https://api.deepseek.com`，默认模型为 `deepseek-chat`，API Key 由用户在本地 `.env` 中填写。
