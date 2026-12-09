# 科研复现值班号实施计划

日期：2026-12-05

依据：`docs/superpowers/specs/2026-12-05-repro-duty-design.md`

## 当前状态

2026-12-05 首版开发状态：

- 已完成：项目骨架、SQLite 数据层、LangGraph 编排、DeepSeek/LangChain 适配、规则回退、本地执行器、四个演示场景、FastAPI API、Web 工作台、飞书 CLI 身份验证、飞书 Card 2.0、飞书消息事件桥。
- 已验证：14 个后端测试通过、前端生产构建通过、四类任务状态在 API 中正确产生、飞书机器人消息和卡片可发送。
- 已验证：DeepSeek 实际模型参与任务规划和失败诊断；四个演示场景均返回预期分类。
- 已验证：飞书用户消息实时事件可创建任务，应用名称“科研复现值班号”已发布。
- 已验证：`/cv` 可在对话中自动创建并启动 TinyVision CNN 复现任务。
- 已验证：公网 HTTPS 地址可访问，API 访问令牌保护生效。
- 已完成：启动主动引导、`/help` 引导、12 小时防重复机制。
- 已完成：飞书 OAuth 登录、租户白名单、签名会话 Cookie 和登录页。
- 已完成：Windows Docker 镜像、Compose、持久卷和内部 HTTPS 模板。
- 已完成：公开仓库配置入口与通用 Agent 提示，CV 仅作为示例模板。
- 待部署方完成：填写 `.env.production` 中的应用密钥、租户 Key 和内部 HTTPS 地址。
- 待部署方完成：在飞书后台添加网页应用、配置重定向 URL 并发布。
- 后续增强：`card.action.trigger` 按钮回调、正式飞书多维表格同步、公开论文仓库展示样例。

## 1. 实施原则

- 优先交付可运行的核心闭环，再补充视觉和扩展能力。
- DeepSeek 通过 OpenAI-compatible HTTP 接口接入。
- 未配置 DeepSeek Key 时，系统使用确定性规则回退，保证演示和测试不依赖外部服务。
- 飞书调用通过官方 `lark-cli` 子进程适配，项目不保存 App Secret。
- 本地执行器只允许运行测试样例和配置中明确信任的仓库。
- 所有高副作用操作先实现后端能力，再加入界面。

## 2. 目标目录

```text
科研复现值班号/
├─ backend/
│  ├─ app/
│  ├─ tests/
│  └─ pyproject.toml
├─ frontend/
│  ├─ src/
│  ├─ package.json
│  └─ vite.config.ts
├─ fixtures/
│  ├─ success/
│  ├─ metric-mismatch/
│  ├─ dependency-failure/
│  └─ timeout/
├─ scripts/
├─ data/                  # 运行时数据库和日志，不提交
├─ .env.example
├─ .gitignore
└─ README.md
```

## 3. 实施步骤

### Step 1：项目骨架与配置

- [ ] 初始化 Git 仓库。
- [ ] 创建 Python 后端目录与 `pyproject.toml`。
- [ ] 创建 React/Vite/TypeScript 前端目录。
- [ ] 添加 `.gitignore`、`.env.example` 和运行说明。
- [ ] 配置 DeepSeek 环境变量：
  - `DEEPSEEK_API_KEY`
  - `DEEPSEEK_BASE_URL=https://api.deepseek.com`
  - `DEEPSEEK_MODEL=deepseek-chat`
- [ ] 配置飞书 CLI 路径和任务数据目录。

验收：

- 后端和前端均可安装依赖。
- 无模型密钥时应用可以启动，并明确显示“规则回退模式”。

### Step 2：数据库与状态机

- [ ] 建立 SQLite schema 与迁移执行器。
- [ ] 实现 Project、Task、Run、Evidence、MetricObservation、Escalation 表。
- [ ] 实现任务状态机与合法转换校验。
- [ ] 实现任务事件时间线。
- [ ] 添加测试：非法状态转换、重试、取消和人工接管。

验收：

- 任务状态只能按设计文档中的状态机转换。
- 重启服务后任务和事件不会丢失。

### Step 3：本地执行器与演示样例

- [ ] 定义 Runner 协议。
- [ ] 实现 LocalTrustedRunner。
- [ ] 使用 argv 数组执行，不使用 `shell=True`。
- [ ] 隔离任务目录，限制日志大小和执行时间。
- [ ] 清理敏感环境变量。
- [ ] 创建四个 fixture：
  - 成功复现；
  - 指标不一致；
  - 缺少依赖；
  - 超时。
- [ ] 添加 runner 单元测试与超时清理测试。

验收：

- 四个 fixture 产生预期状态和证据。
- 超时进程能够被终止。

### Step 4：DeepSeek 与规则回退

- [ ] 定义结构化 `LLMClient`。
- [ ] 使用 LangChain `ChatOpenAI` 接入 DeepSeek。
- [ ] 实现无密钥 RuleBasedClient。
- [ ] 计划生成输出固定 JSON schema。
- [ ] 失败诊断输出类别、置信度、证据和修复建议。
- [ ] 禁止模型输出任意 Shell 命令；命令必须经过校验器。
- [ ] 添加模型返回异常、超时和 JSON 损坏测试。

验收：

- 配置真实 Key 后调用 DeepSeek。
- 未配置 Key 时仍能完成四个演示场景。

### Step 5：后台 Worker 与 API

- [ ] 使用 LangGraph StateGraph 编排计划和执行节点。
- [ ] 使用 SQLite checkpointer 保存任务状态。
- [ ] 在人工确认节点使用 LangGraph interrupt。
- [ ] 实现数据库任务领取机制。
- [ ] 实现 PREPARING、RUNNING、EVALUATING 阶段。
- [ ] 实现指标提取与容差比较。
- [ ] 实现 Markdown 报告生成。
- [ ] 实现以下 API：
  - `POST /api/tasks`
  - `GET /api/tasks`
  - `GET /api/tasks/{id}`
  - `POST /api/tasks/{id}/confirm`
  - `POST /api/tasks/{id}/retry`
  - `POST /api/tasks/{id}/cancel`
  - `POST /api/tasks/{id}/escalate`
  - `GET /api/runs/{id}/logs`
  - `GET /api/tasks/{id}/report`
  - `GET /api/metrics/overview`
- [ ] 添加 API 集成测试。

验收：

- 可通过 API 完成创建、确认、执行、失败、重试和人工接管。

### Step 6：飞书网关与卡片

- [ ] 实现 `lark-cli` 子进程封装。
- [ ] 启动并解析 `event consume im.message.receive_v1` 的 NDJSON。
- [ ] 按 message_id 去重。
- [ ] 将仓库 URL 消息转换为任务草稿。
- [ ] 生成任务表单、执行计划和状态卡片。
- [ ] 实现报告发送。
- [ ] 补充 `card.action.trigger` 回调订阅引导。
- [ ] 为飞书网关编写 fake CLI 测试。

验收：

- 在飞书机器人单聊发送仓库 URL，可收到任务卡片。
- 任务状态变化能够发送到原会话。

### Step 7：Web 工作台

- [ ] 建立总览页。
- [ ] 建立新建任务页。
- [ ] 建立任务详情页和执行时间线。
- [ ] 建立日志查看器。
- [ ] 建立指标对比和证据展示。
- [ ] 建立人工接管、重试、取消操作。
- [ ] 建立单次运行的 Markdown 报告预览与下载。
- [ ] 使用 Recharts 展示任务状态和失败分类。

验收：

- 桌面和常见窄屏宽度下无溢出。
- 不显示本地绝对路径和敏感环境变量。

### Step 8：飞书多维表格镜像

- [ ] 创建“复现任务台账”多维表格。
- [ ] 同步任务、状态、负责人、指标结果和更新时间。
- [ ] 将表格链接显示在 Web 工作台。
- [ ] 同步失败不阻塞主任务。

验收：

- 任务创建和状态更新可在多维表格中查看。

### Step 9：端到端验证

- [ ] 启动后端、worker、飞书事件桥和前端。
- [ ] 用四个 fixture 跑完整流程。
- [ ] 验证飞书消息、卡片、Web 状态和报告一致。
- [ ] 检查日志脱敏。
- [ ] 执行后端测试与前端构建。
- [ ] 生成演示说明。

验收：

- 按设计文档第 14 节完成全部验收项目。

## 4. 风险与处理

### 无 Docker/WSL

第一版本地执行器只运行受信任仓库。界面明确标出非强沙箱。DockerRunner 接口保留。

### DeepSeek 密钥尚未配置

使用规则回退完成开发和测试；密钥写入 `.env` 后切换真实模型并补跑测试。

### 飞书卡片回调尚未订阅

先完成消息入口和非交互卡片；初始化脚本输出扫码订阅提示，完成订阅后接入按钮动作。

### 公开科研仓库依赖复杂

验收使用四个内置样例；公开仓库用于演示或后续扩展，不把复杂下载和环境问题放进关键路径。

## 5. 完成定义

项目完成需同时满足：

- 核心闭环可运行。
- 前端可用且视觉完整。
- 飞书机器人可接收任务并回复状态。
- 四个内置场景通过。
- 后端测试通过。
- 前端生产构建通过。
- README 包含启动和演示步骤。
- `.env` 和运行数据未进入 Git。
