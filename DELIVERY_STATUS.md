# 科研复现值班号交付状态

检查日期：2026-12-08

## 当前结论

产品、镜像、飞书 OAuth 和容器化运行链路已经完成开发机验收，可作为课题组内部试用版交付。
当前 Windows 机器上的正式入口由 F 盘 QEMU 虚拟机中的 Docker Engine 29.10.1
承载，容器状态为 healthy；该运行已通过多场景、公开仓库、真实飞书登录、
机器人消息、Card 2.0 和重启持久化测试。

飞书自建应用 `科研复现值班号` 已添加网页应用能力、重定向 URL、H5 可信域名、
`card.action.trigger` 回调并发布 `1.0.3` 版本。当前开发机使用临时公网 HTTPS
完成真实 OAuth；课题组正式部署时应将同一配置替换为内部 DNS 和可信证书。

## 已通过

- 后端测试 45 项通过。
- 前端 TypeScript 与 Vite 生产构建通过。
- 生产镜像在 Docker Desktop 4.101 / Docker Engine 29.10.1 中构建成功。
- 生产容器在 F 盘 Docker Engine 中构建并运行，健康检查为 healthy。
- 基础 API 验收 11 项通过。
- 扩展容器验收 24 项通过。
- 五个任务同时排队并全部执行成功。
- 成功、指标不符、依赖失败、超时、CV 深度学习和多指标时序预测均通过。
- 公开 GitHub 仓库克隆、科学计数法、多指标缺失与超差通过。
- setup 成功/失败、命令白名单、非法 URL、负容差、空指标和非法状态转换通过。
- 失败重试、人工升级、取消、报告下载和运行证据通过。
- 容器重启后，任务、runs、指标、证据和 Markdown 报告保持完整。
- 使用真实飞书账号完成 OAuth 授权、租户校验和登录会话创建。
- 飞书 CLI doctor、机器人身份和用户身份均通过。
- 真实机器人文本消息发送成功，并从飞书消息 API 读回。
- 真实 Card 2.0 交互卡片发送成功，链接不带共享令牌。
- 已订阅消息接收事件、消息已读、消息 reaction 和卡片按钮回调。
- 交付包不包含 `.env`、数据库、缓存、构建目录或模型/飞书密钥。

## 当前机器的运行方式

- 本地服务：`http://127.0.0.1:8787`
- 当前飞书 HTTPS 入口：`https://lnuora-ip-39-172-4-30.tunnelmole.net`
- Docker 数据、QEMU 磁盘和启动脚本位于 F 盘。
- Docker 数据卷：`reproduty_reproduty-data`。
- 容器策略：`unless-stopped`。
- Windows 登录计划任务 `ReproDuty Docker VM` 会自动启动虚拟机，且带有重复启动保护。
- Windows 登录计划任务 `ReproDuty HTTPS Tunnel` 会启动飞书联调 HTTPS 隧道。
- Docker Desktop 的 `docker-vmm` 当前可以构建镜像，但本机容器启动被其
  VSock/网络后端阻塞；因此交付运行使用同一标准镜像在独立 Docker Engine 中执行。

## 课题组启用前需要完成

1. 填写课题组自己的 `DEEPSEEK_API_KEY`。
2. 将当前临时 `REPRODUTY_PUBLIC_BASE_URL` 与 `FEISHU_REDIRECT_URI` 换成
   成员可访问的稳定内部 HTTPS 地址，并让成员设备信任对应证书。
3. 在飞书开发者后台把主页和回调 URL 同步改成稳定地址，再发布新版本。
4. 执行 `start_docker.ps1`、`healthcheck.ps1` 和两项验收脚本。
5. 用普通课题组成员从飞书工作台登录，跑通一个公开仓库任务。

## 安全边界

内置本地执行器用于可信科研仓库演示，不等同于强安全沙箱。运行来源不明的代码前，
应接入独立 Worker、容器沙箱或 Slurm，并配置 CPU、内存、GPU、网络和时限配额。
