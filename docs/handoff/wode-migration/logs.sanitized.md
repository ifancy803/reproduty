# 脱敏运行记录

以下记录用于迁移验收，不包含 Token、App Secret、DeepSeek Key 或用户 open_id。

## 控制面

```text
reproduty.service: active
GET /api/health 200 OK
GET /api/tasks 200 OK
acceptance_docs.enabled=true
acceptance_docs.folder_configured=true
```

## 飞书事件桥

```text
sidecar ready
event consumer started
lark-cli: [event] consuming as <redacted-app>
lark-cli: [event] ready event_key=im.message.receive_v1
lark-cli: [source] feishu-websocket: connected
```

## 部署端任务示例

```text
[2026-12-11 02:00:33] claimed task=<task-id> run=<run-id>
[2026-12-11 02:00:33] stage=RUNNING run=<run-id>
[2026-12-11 02:00:34] stage=EVALUATING run=<run-id>
[2026-12-11 02:00:38] completed task=<task-id> run=<run-id> status=SUCCEEDED
```

## 验收结果

```text
terminal tasks: 12
acceptance docs CREATED: 12
acceptance docs FAILED: 0
```
