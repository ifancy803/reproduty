# 沃德迁移交接说明

本文件用于回答部署端 harness 的迁移问题。最终方案是：

```text
沃德用户在沃德飞书组织中使用新应用
  ↓
阿里云公网 IP 101.37.12.137
沃德独立域名 reproduty-wode.101.37.12.137.sslip.io
  ↓
ECS 仅保留 Caddy 和端口 8788 的 SSH 反向隧道入口
  ↓
AutoDL 容器 /root/reproduty-wode
  ├─ FastAPI 控制台
  ├─ 飞书长连接事件桥
  ├─ 本地 Worker 和训练执行器
  ├─ SQLite、报告、证据
  └─ 飞书验收文档归档
```

不是只迁 Worker，也不是继续使用 Happy 组织旧应用。

## 一、三个前提

### Q1｜迁移后用户从哪个飞书组织发起任务？

**沃德组织。**

旧应用「纪易的飞书 CLI」属于 Happy，只用于开发测试。沃德必须创建新自建应用
「科研复刻Agent」，并使用沃德自己的：

- App ID
- App Secret
- tenant_key
- OAuth 用户身份
- 机器人长连接
- 验收文档文件夹

不能把 Happy 的 App ID、Secret、用户 Token 或 tenant_key 复制到沃德使用。

### Q2｜迁移完整系统，还是只迁 Worker？

**迁移完整系统。**

包括：

- FastAPI 网页控制台
- 飞书 OAuth
- 飞书机器人事件桥
- LangGraph 执行流程
- SQLite 数据层
- 本机 Worker 和执行器
- 验收文档生成
- 前端静态资源

旧版 `/root/reproduty` 保留作回滚参考，新版本并行部署到
`/root/reproduty-wode`。

### Q3｜控制面放在哪台机器？

**控制面运行在沃德目标的 AutoDL 容器中，阿里云 ECS 只做公网入口。**

AutoDL 没有公网入站，不能作为飞书网页应用主页。解决方式：

```text
飞书 / OAuth
  → 阿里云 ECS 443
  → ECS 127.0.0.1:8788
  → SSH 反向隧道
  → AutoDL 127.0.0.1:8787
```

阿里云公网 IP 不迁移，也不重新申请。继续使用同一个 IP，但增加沃德专用域名：

```text
https://reproduty-wode.101.37.12.137.sslip.io
```

现有 Happy 域名继续运行：

```text
https://reproduty.101.37.12.137.sslip.io
```

因此两套环境可以并行验收，互不停机。

## 二、拓扑与网络

### Q4｜方式 A、方式 B，还是其他？

最终采用第三种：

```text
目标机运行整套系统 + ECS 公网反向代理
```

不是旧文档中的“ECS 控制面 + 独立 Worker”。

沃德目标机的配置为：

```dotenv
REPRODUTY_WORKER_ENABLED=true
REPRODUTY_FEISHU_BRIDGE_ENABLED=true
REPRODUTY_HOST=127.0.0.1
```

飞书长连接和 Worker 在同一个 FastAPI 进程内启动，适合没有 systemd 的 AutoDL。

### Q5｜HTTPS 怎么获得？

使用阿里云 ECS 公网 IP 对应的 `sslip.io` 域名：

```text
reproduty-wode.101.37.12.137.sslip.io
```

已确认该 DNS 会解析到：

```text
101.37.12.137
```

ECS 上 Caddy 使用 TLS-ALPN 自动申请和续期证书。当前实际 Caddyfile 见
`Caddyfile.current.txt`；迁移时还要增加：

```caddyfile
https://reproduty-wode.101.37.12.137.sslip.io {
    encode zstd gzip
    reverse_proxy 127.0.0.1:8788
    log {
        output discard
    }
    header {
        Strict-Transport-Security "max-age=31536000; includeSubDomains"
        X-Content-Type-Options "nosniff"
        Referrer-Policy "strict-origin-when-cross-origin"
    }
}
```

`log output discard` 已加入，原因是 Caddy 默认访问日志可能记录请求头，而旧版
Worker 请求头中包含 Token。该 Token 已经轮换。

### Q6｜飞书后台 URL 的最终形态

沃德新应用填写：

```text
桌面端主页：
https://reproduty-wode.101.37.12.137.sslip.io

移动端主页：
https://reproduty-wode.101.37.12.137.sslip.io

OAuth 重定向 URL：
https://reproduty-wode.101.37.12.137.sslip.io/api/auth/feishu/callback

H5 可信域名：
reproduty-wode.101.37.12.137.sslip.io
```

环境变量：

```dotenv
REPRODUTY_AUTH_MODE=feishu
REPRODUTY_COOKIE_SECURE=true
REPRODUTY_PUBLIC_BASE_URL=https://reproduty-wode.101.37.12.137.sslip.io
FEISHU_REDIRECT_URI=https://reproduty-wode.101.37.12.137.sslip.io/api/auth/feishu/callback
FEISHU_ALLOWED_TENANT_KEYS=<沃德 tenant_key>
```

### Q7｜Worker 如何回连控制面？

最终方案没有独立的 Worker HTTP 回连。

Worker 由控制面进程内部启动，只访问目标机的：

```text
http://127.0.0.1:8787
```

外部流量通过目标机主动建立的 SSH 反向隧道：

```text
AutoDL → 101.37.12.137:22
远程端口 ECS 127.0.0.1:8788
转发到 AutoDL 127.0.0.1:8787
```

因此 AutoDL 只需出站 SSH 和出站 HTTPS，不需要开放任何入站端口。

如果未来退回分离 Worker，代码现有行为为：

- 默认轮询间隔：3 秒。
- HTTP 客户端基础超时：120 秒。
- 任务完成回传超时：300 秒。
- 轮询异常后至少等待 5 秒再重试。

但本次沃德迁移不使用这一模式。

## 三、版本与代码

### Q8｜确切 commit SHA

已验证的应用代码基线：

```text
ae5edd4f998b512d8ac8d3d62d54580079383b94
```

该提交包含完整版本、飞书验收文档、发起人记录、Caddy 日志脱敏和运行时路径脱敏。

GitHub：

```text
https://github.com/ifancy803/reproduty
```

### Q9｜是否有未提交本地改动

生成交接材料时，应用代码工作区无未提交改动。文档迁移指南随后可能单独增加提交，
但不改变应用代码基线。

### Q10｜部署 main、rel 还是 dev

部署：

```text
main
```

PR #1 是旧阶段改动，已在仓库演化过程中被后续版本覆盖；不要再单独 cherry-pick。
当前与迁移相关的 PR #1–#18 均已合并，没有需要先合的业务补丁。

目标机统一使用：

```bash
git clone --depth 1 --branch main \
  https://github.com/ifancy803/reproduty.git /root/reproduty-wode
```

## 四、配置与密钥边界

### Q11｜环境变量键名

完整键名清单见：

```text
env-keys.txt
```

与机器绑定的关键项：

```dotenv
REPRODUTY_PROJECT_ROOT
REPRODUTY_LARK_CLI
REPRODUTY_GRAPH_DB_PATH
```

与沃德组织绑定的关键项：

```dotenv
FEISHU_APP_ID
FEISHU_APP_SECRET
FEISHU_REDIRECT_URI
FEISHU_ALLOWED_TENANT_KEYS
REPRODUTY_ADMIN_OPEN_IDS
REPRODUTY_PUBLIC_BASE_URL
REPRODUTY_ACCEPTANCE_DOC_FOLDER_TOKEN
REPRODUTY_ACCEPTANCE_DOC_FOLDER_URL
REPRODUTY_GUIDE_USER_OPEN_ID
```

完整控制面的验收文档配置形态：

```dotenv
REPRODUTY_ACCEPTANCE_DOC_ENABLED=true
REPRODUTY_ACCEPTANCE_DOC_FOLDER_TOKEN=<沃德文件夹 token>
REPRODUTY_ACCEPTANCE_DOC_FOLDER_URL=<沃德文件夹 URL>
REPRODUTY_ACCEPTANCE_DOC_TIMEOUT_SECONDS=120
```

完整目标机模式不需要 `REPRODUTY_WORKER_TOKEN`。该变量仅保留用于未来分离 Worker。

### Q12｜密钥怎么交接

不在对话、Git、Markdown 或群聊中发送密钥值。

正确方式：

1. 沃德管理员在飞书后台创建应用并取得 App ID/Secret。
2. 密钥写入目标机本地文件，例如：

```text
/root/reproduty-wode/.env.production
```

3. 文件权限：

```bash
chmod 600 /root/reproduty-wode/.env.production
```

4. 对面 harness 只检查键名和校验和，不回显值。

推荐检查：

```bash
sed -n 's/^\([A-Z0-9_]*\)=.*/\1/p' .env.production
sha256sum .env.production
```

### Q13｜lark-cli 绑定状态

当前开发 ECS：

- App：Happy 开发应用。
- 用户：纪易。
- 用户 Token：ready。
- 文档服务账号已授权 `docs,drive,contact`。
- `reproduty-lark-auth-refresh.timer`：active，每 30 分钟续期。

沃德目标机不能复制这套绑定。必须在沃德目标机重新执行：

```bash
lark-cli config init --app-id <沃德 App ID> --app-secret-stdin --brand feishu
lark-cli auth login --domain docs,drive,contact
```

沃德服务账号必须是有权编辑沃德验收文档文件夹的账号。

## 五、飞书应用与验收文档

### Q14｜验收文档如何创建

沃德管理员在沃德云空间创建：

```text
科研复刻Agent文档集
```

文件夹 URL：

```text
https://<沃德域名>/drive/folder/<FOLDER_TOKEN>
```

服务账号权限要求：作为文件夹协作者可编辑，或由文件夹所有者明确授予编辑权限。

文档不是 `scripts/build_acceptance_docx.py` 的 Word 默认样式。正式运行时使用：

```text
backend/app/acceptance_docs.py
```

生成原生飞书 Docx Markdown 内容，标题格式：

```text
[ReproDuty][YYYY-MM-DD][任务号后8位] 任务标题
```

包含文档信息、复现结论、指标、命令、环境、轨迹、证据、论文一致性和风险边界。

样例见：

```text
sample-acceptance.md
```

### Q15｜当前 `/api/health`

完整脱敏返回见：

```text
health.current.json
```

当前开发控制面的关键基线：

```json
{
  "ok": true,
  "auth_mode": "feishu",
  "worker_enabled": false,
  "feishu_bridge_enabled": false,
  "acceptance_docs": {
    "enabled": true,
    "folder_configured": true
  }
}
```

沃德目标机迁移后预期改为：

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

## 六、数据与切换

### Q16｜历史数据是否迁移

默认：**不迁移 Happy 开发测试数据，从新库开始。**

原因：

- 旧任务发起人属于 Happy open_id。
- 旧验收文档在 Happy 云空间。
- 旧 workspace 包含开发机路径、依赖和缓存。
- Wode 正式环境不需要带开发测试状态。

如果必须保留：

- 可迁移 `/root/reproduty/data/reproduty.db`。
- 可迁移 `/root/reproduty/data/reports/`。
- 不建议迁移 `workspaces/`。
- 新版本启动时 `init_db()` 会自动补齐 schema。
- 旧验收文档需要在新沃德应用下重新生成，原 Happy 文档不能直接更换所有权。

当前 `tasks` 表字段见：

```text
tasks.schema.json
```

新增字段包括：

```text
created_by_name
acceptance_doc_token
acceptance_doc_url
acceptance_doc_status
acceptance_doc_error
acceptance_doc_created_at
```

### Q17｜切换方式

采用并行切换：

```text
旧：/root/reproduty + Happy 应用 + 现有公网域名
新：/root/reproduty-wode + 沃德应用 + 沃德独立域名
```

步骤：

1. 保留旧目录和旧应用，不删除。
2. 在 AutoDL 启动新目录。
3. 在 ECS 增加沃德 Caddy Host。
4. 建立 8788 反向隧道。
5. 发布沃德新应用。
6. 完成沃德 `/demo success` 验收。
7. 验收通过后再决定是否停用旧 Happy 环境。

回滚只需停止沃德隧道或停止新应用，旧 Happy 环境不受影响。

### Q18｜额外踩坑

1. `nip.io` 可能被飞书 OAuth 拒绝，使用 `sslip.io`。
2. 同一个公网 IP 可以配多个 sslip 域名，但要使用不同 Host 和 tunnel 端口。
3. AutoDL 通常没有 systemd，使用 `deploy/linux/start.sh` 和 `autossh`。
4. 同一个飞书事件只能有一个长连接消费者，否则消息可能重复。
5. Caddy 访问日志可能记录敏感请求头，现已关闭访问日志并轮换旧 Worker Token。
6. lark-cli 用户刷新令牌需要保活；ECS 使用 timer，AutoDL 需要定期执行 `lark-cli whoami --as user`。
7. GitHub clone 不稳定时使用 Gitee 镜像或上传无密钥部署包。
8. 目标机不要同时启动内置 Worker 和独立 Worker。
9. OAuth 的 client ID、redirect URI、主页域名和 H5 可信域名必须全部属于沃德新应用。
10. 旧 `/root/reproduty` 不要覆盖，避免回滚困难。

## 七、交付材料

本目录包含：

```text
README.md
env-keys.txt
Caddyfile.current.txt
health.current.json
tasks.schema.json
logs.sanitized.md
sample-acceptance.md
```

仓库中的 systemd 单元和安装脚本：

```text
deploy/ecs/bootstrap.sh
deploy/ecs/reproduty.service
deploy/ecs/reproduty-feishu.service
deploy/ecs/caddy.service
deploy/ecs/reproduty-lark-auth-refresh.service
deploy/ecs/reproduty-lark-auth-refresh.timer
```

本次迁移最重要的三点：

1. 用户和飞书应用都在沃德组织。
2. 整套应用迁到 AutoDL，阿里云 ECS 只做公网入口。
3. 两个组织的 App、tenant_key、Token、云文档和用户 open_id 完全隔离。
