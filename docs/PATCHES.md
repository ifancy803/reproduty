# 部署期本地补丁记录（非交付包原始内容）

## 2026-12-09 16:04 backend/app/feishu.py

问题：`deploy/linux/start.sh` 用 `nohup … > log 2>&1 &` 启动 uvicorn，其 stdin 为 /dev/null。
`feishu.py` 里 `asyncio.create_subprocess_exec` 未指定 stdin，子进程继承 /dev/null，
而 `lark-cli event consume` 把 stdin EOF 当作退出信号：

    [event] stdin closed — shutting down. consume treats stdin EOF as exit signal

结果：飞书事件桥每 2 秒自杀重试，`/api/health` 显示 feishu_bridge_enabled=true 但永远收不到消息。

修复：
- `FeishuBridge._consume_once` 的 create_subprocess_exec 增加 `stdin=asyncio.subprocess.PIPE`
  （父进程不关闭写端，子进程 stdin 不会 EOF）
- `LarkCli._send_to` 显式 `stdin=asyncio.subprocess.DEVNULL`（发送不依赖 stdin）

回滚：`cp backend/app/feishu.py.orig backend/app/feishu.py`

## 2026-12-09 17:2x 飞书为主入口的改造

- `backend/app/feishu_cards.py`：重写卡片。新增「任务已受理」卡、「复现进行中」进度卡、
  「科研复现报告」结果卡（状态/指标通过数/耗时三宫格 + 阶段条 + 仓库/commit/退出码/命令/论文
  + 指标逐项对比 + 自动归因与修复建议 + 证据代码块）。移除卡片中的工作台链接与 `token` 参数，
  控制台不再对普通用户暴露。
- `backend/app/worker.py`：新增 `_watch_progress`，按 0.8s 轮询任务状态，阶段变化且已运行 ≥1s
  时推送进度卡；任务结束后推送报告卡。修正 `last_status` 先更新导致短阶段被吞掉的问题。
- `backend/app/feishu.py`：`/demo`、`/cv` 改为创建即自动确认并执行（不再依赖卡片按钮）；
  新增 `/status`、`/report` 指令；仓库地址回复改为会话内补充信息引导。
- `backend/app/runner.py`：POSIX 下用 `start_new_session=True` 启动被测进程。
  原实现在超时清理时 `os.killpg(os.getpgid(child))` 会命中服务自身所在的进程组，
  导致任何一次任务超时都会把后端 SIGKILL（已复现 3 次）。
- `deploy/linux/start.sh`：改用 `setsid` 启动 uvicorn 并 `pgrep` 回填 PID，
  避免 SSH 会话结束时服务被回收（原 `nohup ... &` 在非交互会话下不可靠）。

回滚：`cp backend/app/<file>.pristine backend/app/<file>`（feishu.py.orig / *.v1 亦保留）

## 2026-12-09 17:3x 会话内复现任意公开仓库

- `backend/app/feishu.py`：新增 `/repro` 指令，语法
  `/repro <仓库地址> metrics=名字:数值[,..] cmd=<命令> [tol=名字:数值] [commit=<sha>] [timeout=秒]`，
  创建任务后自动确认执行；参数缺失或校验失败时把原因发回会话（不再返回 500）；
  `cmd` 后允许再跟 `timeout=`，不会污染命令。
- `backend/app/graph.py`：`_diagnose` 在 `state.error` 存在时直接按错误类型给结论，
  修掉「克隆失败却输出执行成功、指标满足容差」的误判。

环境事实（非代码问题）：
- 本容器 `git clone https://github.com/...` 不可用（HTTP/2 framing error / GnuTLS 中断 / 直接挂死），
  但 `curl https://github.com`、`codeload.github.com` 正常；`gitee.com` 的 git 访问正常。
- `/repro` 已用 `https://gitee.com/oschina/git-osc` 验证通过（clone → checkout → 执行 → 指标 → 报告卡）。

## 2026-12-09 PR review fixes

- 新增 `REPRODUTY_ADMIN_OPEN_IDS`：管理员身份由部署环境配置，不在源码中保存个人 Open ID。
- `/status` 和 `/report` 只查询当前飞书会话；普通成员进一步限制为本人任务，
  管理员可查看当前会话全部任务。
- Web API 的列表、详情、报告、日志和统计按角色过滤；成员无法读取其他成员任务，
  重试和转人工仅管理员可用。
- 移除 e2e 脚本中的真实 `chat_id` 和用户 `open_id`，改为环境变量；
  脚本改名为 `manual_*.py`，避免被 pytest 误收集后执行真实飞书操作。
- Linux 启动脚本不再使用宽泛的 `pkill/pgrep`，只管理和校验自己的 PID。
- 进度卡幂等键加入 `run_id`，保证任务重试后仍能推送新一轮进度。
- `/repro` 明确拒绝负容差；卡片测试同步到“无工作台链接、无 token”的新设计。
