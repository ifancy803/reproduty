# [ReproDuty][2026-12-11][0056ad44] 示例复现任务

> 本验收文档由科研复刻Agent在任务进入终态后自动生成。

## 1. 文档信息

| 字段 | 内容 |
|---|---|
| 任务 ID | `rt_example0056ad44` |
| 发起人 | 示例用户 |
| 发起人 open_id | `ou_example` |
| 发起时间 | 2026-12-11T02:00:00+08:00 |
| 文档生成时间 | 2026-12-11T02:01:00+08:00 |
| 当前状态 | 已复现 |
| 控制台 | `https://reproduty-wode.101.37.12.137.sslip.io/tasks/rt_example0056ad44` |

## 2. 复现结论

- 任务状态：`SUCCEEDED`
- 退出码：`0`
- 执行耗时：`125.6` 秒

复现成功，评估指标满足论文值容差。

## 3. 验收指标

| 指标 | 论文值 | 复现值 | 容差 | 结果 |
|---|---:|---:|---:|---|
| accuracy | 0.93 | 0.934 | ±0.01 | 通过 |

## 4. 复现对象与命令

- 仓库：`https://github.com/example/research-project`
- Commit：`0123456789abcdef`
- 运行命令：`{python} train.py`

## 5. 执行轨迹

1. 任务创建
2. 执行计划确认
3. 部署端开始执行
4. 指标评估
5. 验收文档归档

## 6. 证据链

```text
training_completed=true
test_samples=10000
accuracy=0.934
```

## 7. 风险、限制与后续动作

- 自动判定不能替代论文作者确认或完整的科研审稿。
- 如果指标依赖随机种子或数据版本，应结合证据链人工复核。

---

生成器：ReproDuty Acceptance Document v1

## 卡片跳转形态

最终飞书报告卡同时提供：

```text
[查看飞书验收文档] → https://<tenant>.feishu.cn/docx/<document-token>
```

以及正文链接：

```text
**飞书验收文档**：[打开云文档](https://<tenant>.feishu.cn/docx/<document-token>)
```
