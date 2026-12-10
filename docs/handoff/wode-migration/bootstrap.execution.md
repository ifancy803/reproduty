# ECS 实际执行记录

## 执行基线

- 操作系统：Alibaba Cloud Linux。
- 应用目录：`/opt/reproduty`。
- 使用 `deploy/ecs/bootstrap.sh` 安装 Node.js、lark-cli、Python 环境、
  FastAPI、飞书 sidecar 和 Caddy。
- `reproduty.service`、`reproduty-feishu.service`、`caddy.service` 均使用仓库内
  systemd 单元。

## 在基础安装后额外执行的调整

1. 启用飞书网页应用 OAuth，切换为 `REPRODUTY_AUTH_MODE=feishu`。
2. 将 OAuth 回调域名切换为 `sslip.io`。
3. 新增飞书验收文档归档配置。
4. 新增 `reproduty-lark-auth-refresh.timer`，每 30 分钟刷新文档服务账号授权。
5. 在 Caddy site 中加入 `log { output discard }`，防止访问日志记录 Worker Token。
6. 轮换旧 `REPRODUTY_WORKER_TOKEN`。

## 当前服务

```text
reproduty.service                  active
reproduty-feishu.service           active
caddy.service                      active
reproduty-lark-auth-refresh.timer  active
```

`deploy/ecs/verify.sh` 当前输出：

```text
OK 生产环境变量完整
OK reproduty 正在运行
OK reproduty-feishu 正在运行
OK caddy 正在运行
OK 本机 API、飞书登录模式和事件 sidecar 隔离正常
OK 公网 HTTPS 可访问
验证通过：https://reproduty.101.37.12.137.sslip.io
```

## 迁移时无需照搬的 ECS 细节

AutoDL 目标机没有 systemd，不安装 Caddy，也不使用 ECS 的端口 `8787`。

- AutoDL 应用：`/root/reproduty-wode`。
- AutoDL 应用监听：`127.0.0.1:8787`。
- ECS 沃德隧道入口：`127.0.0.1:8788`。
- ECS Caddy：对沃德域名反向代理到 `127.0.0.1:8788`。
