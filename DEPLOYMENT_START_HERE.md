# ReproDuty 完整部署包

## 先读哪一份

沃德组织整套迁移：

```text
docs/deployment/WODE_FAST_DEPLOY.md
```

迁移问答、当前基线、Caddyfile、schema 和脱敏材料：

```text
docs/handoff/wode-migration/README.md
```

一般 Linux / Docker / ECS 部署：

```text
README.md
TARGET_DEPLOYMENT_GUIDE.md
deploy/ecs/README.md
```

## 本包包含

- FastAPI 后端和 LangGraph 执行流程
- React 已构建前端
- 飞书机器人、OAuth、网页应用配置代码
- 本地 Worker 与可选远程 Worker
- 飞书验收文档自动归档
- Linux 部署脚本和 systemd 单元
- Windows Worker 启动脚本
- 沃德迁移指南和脱敏交接材料
- `.env` 配置模板
- 后端测试和演示 fixtures

## 本包不包含

- `.env`、`.env.production`、`.env.worker`
- App Secret、DeepSeek Key、Worker Token
- SQLite 数据库、报告和工作区
- Python/Node 虚拟环境和依赖缓存
- Git 元数据

密钥由部署方在目标机现场填写，文件权限建议为 `600`。

## AutoDL 容器最短入口

```bash
mkdir -p /root/reproduty-wode
tar -xzf reproduty-*.tar.gz -C /root/reproduty-wode
cd /root/reproduty-wode
cp .env.production.example .env.production
chmod 600 .env.production
nano .env.production
```

然后严格按以下文档执行：

```text
docs/deployment/WODE_FAST_DEPLOY.md
```

AutoDL 通常没有 systemd。使用 `deploy/linux/start.sh`，不要直接照搬 ECS 的
`systemctl` 流程。

## 安全提醒

- 不要复用 Happy 组织的飞书 App 凭证。
- 沃德必须创建新的企业自建应用。
- 不要让控制面和远端 Worker 同时消费同一个飞书事件。
- 不要在公网日志中记录 Worker Token；Caddy access log 已配置为丢弃。
- 不要将目标机的真实 `.env.production` 回传到聊天或 Git。
