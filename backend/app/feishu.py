from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import shlex
import shutil
from pathlib import Path
from typing import TYPE_CHECKING, Any, Awaitable, Callable
from urllib.parse import urlparse

from .config import Settings
from .feishu_cards import (
    ack_card_json,
    draft_card_json,
    guide_card_json,
    tasks_card_json,
    task_card_json,
)
from .fixtures import FIXTURES
from .models import FeishuInbound, TaskCreate
from .natural import INTENT_PATTERN, plan_task_description
from .paper import PaperError, build_paper_spec, fetch_paper, paper_spec_payload
from .permissions import is_admin_open_id
from .service import (
    cancel_active_repro_draft,
    confirm_task,
    create_task,
    get_active_repro_draft,
    get_task,
    list_tasks,
    mark_feishu_processed,
    mark_repro_draft_created,
    save_paper_spec,
    save_repro_draft,
)

if TYPE_CHECKING:
    from .graph import ReproGraph


REPO_URL_PATTERN = re.compile(r"https://(?:github\.com|gitee\.com)/[^\s]+")
DEMO_PATTERN = re.compile(
    r"(?:/demo|演示)\s+"
    r"(success|metric-mismatch|dependency-failure|timeout|time-series-forecasting)"
)
CV_PATTERN = re.compile(
    r"(?:/cv(?:\s|$)|(?:复刻|复现|运行).{0,16}(?:cv|计算机视觉|深度学习))",
    re.IGNORECASE,
)
REPRO_PATTERN = re.compile(r"^/repro\b", re.IGNORECASE)

REPRO_USAGE = (
    "**用法**\n"
    "`/repro <仓库地址> metrics=名字:数值[,名字:数值] cmd=<启动命令> "
    "[tol=名字:数值] [commit=<sha>] [timeout=秒] [paper=<论文URL>] [smoke=<冒烟命令>]`\n\n"
    "**示例**\n"
    "`/repro https://github.com/octocat/Hello-World metrics=accuracy:0.95 "
    'cmd={python} -c "print(\'accuracy=0.95\')"`\n\n'
    "说明：`cmd=` 必须放在最后；`{python}` 会被替换成受控解释器；"
    "未给 `tol=` 时按指标值的 2% 计算容差；只接受 github.com / gitee.com 的公开仓库。"
)


def parse_repro_command(text: str) -> tuple[dict[str, Any] | None, str | None]:
    """解析 /repro 指令，返回 (task 参数, 错误信息)。"""
    rest = text[len("/repro"):].strip()
    url_match = re.match(r"(https://(?:github\.com|gitee\.com)/\S+)", rest)
    if not url_match:
        return None, "缺少公开仓库地址（https://github.com/... 或 https://gitee.com/...）"
    repo_url = url_match.group(1)
    tail = rest[url_match.end():].strip()

    # cmd 之后允许再跟一个 timeout=，否则会被吞进命令里
    timeout_override: str | None = None
    trailing_timeout = re.search(r"\s+timeout=(\d+)\s*$", tail)
    if trailing_timeout:
        timeout_override = trailing_timeout.group(1)
        tail = tail[: trailing_timeout.start()].rstrip()

    cmd_match = re.search(r"(?:^|\s)cmd=(.+)$", tail, re.S)
    if not cmd_match:
        return None, "缺少 `cmd=` 启动命令（必须放在最后）"
    cmd_raw = cmd_match.group(1).strip()
    head = tail[: cmd_match.start()].strip()

    def grab(key: str) -> str | None:
        match = re.search(rf"(?:^|\s){key}=(\S+)", head)
        return match.group(1).strip() if match else None

    metrics_raw = grab("metrics")
    if not metrics_raw:
        return None, "缺少 `metrics=` 预期指标，例如 metrics=accuracy:0.95"

    metrics: dict[str, float] = {}
    for chunk in re.split(r"[,;]", metrics_raw):
        chunk = chunk.strip()
        if not chunk:
            continue
        if ":" not in chunk:
            return None, f"指标格式应为 `名字:数值`，收到 `{chunk}`"
        name, value = chunk.split(":", 1)
        name = name.strip()
        if not name:
            return None, f"指标名不能为空（`{chunk}`）"
        try:
            metrics[name] = float(value)
        except ValueError:
            return None, f"指标数值无法解析：`{chunk}`"
    if not metrics:
        return None, "至少需要一个预期指标"

    tolerances: dict[str, float] = {}
    tol_raw = grab("tol")
    if tol_raw:
        for chunk in re.split(r"[,;]", tol_raw):
            chunk = chunk.strip()
            if not chunk:
                continue
            if ":" not in chunk:
                return None, f"容差格式应为 `名字:数值`，收到 `{chunk}`"
            name, value = chunk.split(":", 1)
            try:
                tolerance = float(value)
            except ValueError:
                return None, f"容差数值无法解析：`{chunk}`"
            if tolerance < 0:
                return None, f"容差不能为负数：`{chunk}`"
            tolerances[name.strip()] = tolerance
    # 未显式给容差时默认按指标值的 2% 计（至少 1e-6）
    for name, value in metrics.items():
        tolerances.setdefault(name, max(abs(value) * 0.02, 1e-6))

    try:
        command = shlex.split(cmd_raw)
    except ValueError as exc:
        return None, f"命令解析失败：{exc}"
    if not command:
        return None, "`cmd=` 为空"

    commit = grab("commit")
    if commit and not re.fullmatch(r"[0-9a-fA-F]{7,64}", commit):
        return None, "`commit=` 必须是一段十六进制 sha"

    paper_url = grab("paper")
    if paper_url and not re.match(r"^https?://\S+$", paper_url, re.IGNORECASE):
        return None, "`paper=` 必须是 http(s) 论文地址"

    smoke_match = re.search(r'(?:^|\s)smoke=(?:"([^"]+)"|(\S+))', head)
    smoke_command: list[str] = []
    if smoke_match:
        smoke_raw = (smoke_match.group(1) or smoke_match.group(2)).strip()
        try:
            smoke_command = shlex.split(smoke_raw)
        except ValueError as exc:
            return None, f"`smoke=` 命令解析失败：{exc}"
        head = head[: smoke_match.start()] + " " + head[smoke_match.end() :]

    timeout_raw = timeout_override or grab("timeout")
    timeout = 120
    if timeout_raw:
        try:
            timeout = max(10, min(900, int(timeout_raw)))
        except ValueError:
            return None, "`timeout=` 必须是整数秒"

    title = f"复现 {urlparse(repo_url).path.strip('/') or repo_url}"
    return (
        {
            "title": title[:120],
            "repo_url": repo_url,
            "commit_sha": commit,
            "expected_metrics": metrics,
            "metric_tolerances": tolerances,
            "run_command": command,
            "smoke_command": smoke_command,
            "timeout_seconds": timeout,
            "paper_url": paper_url,
        },
        None,
    )


async def _start_repro(
    settings: Settings,
    graph: "ReproGraph | None",
    spec: dict[str, Any],
    inbound: FeishuInbound,
) -> dict[str, Any]:
    task = create_task(
        settings,
        TaskCreate(
            title=spec["title"],
            repo_url=spec["repo_url"],
            commit_sha=spec["commit_sha"],
            paper_url=spec.get("paper_url"),
            expected_metrics=spec["expected_metrics"],
            metric_tolerances=spec["metric_tolerances"],
            setup_commands=spec.get("setup_commands") or [],
            run_command=spec["run_command"],
            smoke_command=spec.get("smoke_command") or [],
            timeout_seconds=spec["timeout_seconds"],
            feishu_chat_id=inbound.chat_id,
            feishu_message_id=inbound.message_id,
            created_by_open_id=inbound.sender_open_id,
        ),
    )
    if graph is not None:
        await graph.initialize_task(task["id"])
    confirm_task(settings, task["id"])
    queued = get_task(settings, task["id"])
    paper_note = ""
    if spec.get("paper_url"):
        try:
            source = await fetch_paper(str(spec["paper_url"]))
            paper_spec, generated_by = await build_paper_spec(settings, source)
            stored = paper_spec_payload(
                source.paper_url,
                source.source_kind,
                source.text,
                source.title or str(paper_spec.get("title") or ""),
                paper_spec,
                generated_by,
            )
            save_paper_spec(
                settings,
                task["id"],
                paper_url=stored["paper_url"],
                paper_title=stored["paper_title"],
                source_kind=stored["source_kind"],
                source_text=stored["source_text"],
                spec=stored["spec"],
                generated_by=stored["generated_by"],
            )
            paper_note = f"论文要求清单已生成（{len(paper_spec.get('requirements', []))} 项要求）。"
        except PaperError as exc:
            paper_note = f"论文解析失败：{exc}"
    await LarkCli(settings.lark_cli).send_card(
        inbound.chat_id,
        ack_card_json(settings, queued),
        message_key("ack", task["id"]),
    )
    if paper_note:
        await LarkCli(settings.lark_cli).send_markdown(
            inbound.chat_id,
            paper_note,
            message_key("paper", task["id"]),
        )
    return task


def message_key(prefix: str, value: str) -> str:
    digest = hashlib.sha256(value.encode("utf-8")).hexdigest()[:16]
    return f"{prefix}-{digest}"[:50]


class FeishuError(RuntimeError):
    pass


class LarkCli:
    def __init__(self, cli_path: str):
        self.cli_path = shutil.which(cli_path) or cli_path
        self.command_prefix = [self.cli_path]
        if os.name == "nt" and self.cli_path.lower().endswith(".cmd"):
            runner = (
                Path(self.cli_path).parent
                / "node_modules"
                / "@larksuite"
                / "cli"
                / "scripts"
                / "run.js"
            )
            node = shutil.which("node")
            if runner.is_file() and node:
                self.command_prefix = [node, str(runner)]

    async def send_markdown(self, chat_id: str, markdown: str, idempotency_key: str) -> dict[str, Any]:
        return await self._send_to(
            "--chat-id",
            chat_id,
            "--markdown",
            markdown,
            idempotency_key,
        )

    async def send_card(self, chat_id: str, card_json: str, idempotency_key: str) -> dict[str, Any]:
        return await self._send_to(
            "--chat-id",
            chat_id,
            "--content",
            card_json,
            idempotency_key,
            msg_type="interactive",
        )

    async def send_card_to_user(
        self, user_open_id: str, card_json: str, idempotency_key: str
    ) -> dict[str, Any]:
        return await self._send_to(
            "--user-id",
            user_open_id,
            "--content",
            card_json,
            idempotency_key,
            msg_type="interactive",
        )

    async def _send_to(
        self,
        recipient_flag: str,
        recipient_id: str,
        content_flag: str,
        content: str,
        idempotency_key: str,
        msg_type: str | None = None,
    ) -> dict[str, Any]:
        command = [
            *self.command_prefix,
            "im",
            "+messages-send",
            "--as",
            "bot",
            recipient_flag,
            recipient_id,
            content_flag,
            content,
        ]
        if msg_type:
            command.extend(["--msg-type", msg_type])
        command.extend(
            [
                "--idempotency-key",
                idempotency_key,
                "--format",
                "json",
            ]
        )
        process = await asyncio.create_subprocess_exec(
            *command,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await process.communicate()
        if process.returncode != 0:
            raise FeishuError(stderr.decode("utf-8", errors="replace"))
        return json.loads(stdout.decode("utf-8", errors="replace"))


class FeishuBridge:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.client = LarkCli(settings.lark_cli)
        self.process: asyncio.subprocess.Process | None = None
        self._stderr_task: asyncio.Task[None] | None = None
        self._stopping = asyncio.Event()

    async def run_forever(
        self,
        on_message: Callable[[FeishuInbound], Awaitable[None]],
    ) -> None:
        while not self._stopping.is_set():
            try:
                await self._consume_once(on_message)
            except asyncio.CancelledError:
                raise
            except Exception:
                if self._stopping.is_set():
                    return
                try:
                    await asyncio.wait_for(self._stopping.wait(), timeout=2)
                except asyncio.TimeoutError:
                    pass

    async def _consume_once(
        self,
        on_message: Callable[[FeishuInbound], Awaitable[None]],
    ) -> None:
        self.process = await asyncio.create_subprocess_exec(
            *self.client.command_prefix,
            "event",
            "consume",
            "im.message.receive_v1",
            "--as",
            "bot",
            "--quiet",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        self._stderr_task = asyncio.create_task(self._drain_stderr())
        assert self.process.stdout is not None
        while True:
            line = await self.process.stdout.readline()
            if not line:
                code = await self.process.wait()
                raise FeishuError(f"飞书事件桥已退出，代码 {code}")
            try:
                payload = json.loads(line.decode("utf-8", errors="replace"))
            except json.JSONDecodeError:
                continue
            if payload.get("sender_type") == "bot":
                continue
            message_id = payload.get("message_id") or payload.get("id")
            chat_id = payload.get("chat_id")
            content = payload.get("content")
            sender_id = payload.get("sender_id")
            if not message_id or not chat_id or not isinstance(content, str):
                continue
            if not mark_feishu_processed(self.settings, message_id):
                continue
            await on_message(
                FeishuInbound(
                    text=content,
                    chat_id=chat_id,
                    message_id=message_id,
                    sender_open_id=sender_id,
                )
            )

    async def _drain_stderr(self) -> None:
        if self.process is None or self.process.stderr is None:
            return
        while True:
            line = await self.process.stderr.readline()
            if not line:
                return
            # The event bus writes routine diagnostics to stderr. Keep it drained
            # so long-running subprocesses cannot block on a full pipe.

    async def stop(self) -> None:
        self._stopping.set()
        if self.process and self.process.returncode is None:
            self.process.terminate()
            try:
                await asyncio.wait_for(self.process.wait(), timeout=5)
            except asyncio.TimeoutError:
                self.process.kill()
        if self._stderr_task:
            self._stderr_task.cancel()


async def _start_fixture(
    settings: Settings,
    graph: "ReproGraph | None",
    fixture_key: str,
    inbound: FeishuInbound,
) -> None:
    """创建并自动确认一条复现任务，受理卡片直接回到会话。"""
    fixture = FIXTURES[fixture_key]
    task = create_task(
        settings,
        TaskCreate(
            title=str(fixture["title"]),
            fixture_key=fixture_key,  # type: ignore[arg-type]
            feishu_chat_id=inbound.chat_id,
            feishu_message_id=inbound.message_id,
            created_by_open_id=inbound.sender_open_id,
        ),
    )
    if graph is not None:
        await graph.initialize_task(task["id"])
    confirm_task(settings, task["id"])
    queued = get_task(settings, task["id"])
    await LarkCli(settings.lark_cli).send_card(
        inbound.chat_id,
        ack_card_json(settings, queued),
        message_key("ack", task["id"]),
    )


async def _confirm_natural_draft(
    settings: Settings,
    graph: "ReproGraph | None",
    inbound: FeishuInbound,
    draft: dict[str, Any],
) -> None:
    client = LarkCli(settings.lark_cli)
    if draft["status"] != "READY":
        await client.send_card(
            inbound.chat_id,
            draft_card_json(settings, draft),
            message_key("draft-incomplete", draft["id"]),
        )
        return
    try:
        task = await _start_repro(settings, graph, draft, inbound)
        mark_repro_draft_created(settings, draft["id"], task["id"])
    except Exception as exc:
        await client.send_markdown(
            inbound.chat_id,
            (
                "**草案确认失败**\n"
                f"{str(exc)[:500]}\n\n"
                "草案仍保留，请补充或修正命令、指标后再次回复“确认”。"
            ),
            message_key("draft-confirm-error", inbound.message_id),
        )


async def handle_feishu_message(
    settings: Settings,
    inbound: FeishuInbound,
    graph: "ReproGraph | None" = None,
    planner=plan_task_description,
) -> None:
    text = inbound.text.strip()
    lowered = text.lower()
    client = LarkCli(settings.lark_cli)
    admin = is_admin_open_id(settings, inbound.sender_open_id)
    visible_tasks = lambda limit: list_tasks(
        settings,
        limit,
        chat_id=inbound.chat_id,
        created_by_open_id=None if admin else inbound.sender_open_id,
    )
    active_draft = get_active_repro_draft(
        settings,
        inbound.chat_id,
        inbound.sender_open_id,
    )

    if lowered in {"确认", "确认执行", "开始执行", "ok", "execute"}:
        if active_draft is None:
            await client.send_markdown(
                inbound.chat_id,
                "当前没有待确认的任务草案。请先描述要复现的公开仓库、论文或预期指标。",
                message_key("draft-confirm-empty", inbound.message_id),
            )
            return
        await _confirm_natural_draft(settings, graph, inbound, active_draft)
        return

    if lowered in {"取消", "取消草案", "cancel"}:
        cancelled = cancel_active_repro_draft(
            settings,
            inbound.chat_id,
            inbound.sender_open_id,
        )
        if cancelled is not None:
            await client.send_markdown(
                inbound.chat_id,
                f"已取消任务草案 `{cancelled['id']}`。已经进入执行队列的任务不受影响。",
                message_key("draft-cancelled", inbound.message_id),
            )
        return

    if lowered in {"/help", "/guide", "帮助", "怎么用", "/start"}:
        await client.send_card(
            inbound.chat_id,
            guide_card_json(settings),
            message_key("guide", inbound.message_id),
        )
        return

    if lowered in {"/status", "/tasks", "状态", "进度"}:
        await client.send_card(
            inbound.chat_id,
            tasks_card_json(settings, visible_tasks(8)),
            message_key("status", inbound.message_id),
        )
        return

    if lowered.startswith("/report") or text.startswith("报告"):
        tasks = visible_tasks(1)
        if not tasks:
            await client.send_markdown(
                inbound.chat_id,
                "还没有复现记录。发送 `/cv` 或 `/demo success` 可以先跑一条。",
                message_key("report-empty", inbound.message_id),
            )
            return
        detail = get_task(settings, tasks[0]["id"])
        await client.send_card(
            inbound.chat_id,
            task_card_json(settings, detail),
            message_key("report", inbound.message_id),
        )
        return

    if REPRO_PATTERN.match(text):
        spec, error = parse_repro_command(text)
        if error or spec is None:
            await client.send_markdown(
                inbound.chat_id,
                f"**/repro 参数不完整**\n{error}\n\n{REPRO_USAGE}",
                message_key("repro-usage", inbound.message_id),
            )
            return
        try:
            await _start_repro(settings, graph, spec, inbound)
        except Exception as exc:  # 任务参数校验失败要回到会话里，而不是 500
            await client.send_markdown(
                inbound.chat_id,
                f"**/repro 创建任务失败**\n{exc}\n\n{REPRO_USAGE}",
                message_key("repro-error", inbound.message_id),
            )
        return


    if CV_PATTERN.search(text):
        await _start_fixture(settings, graph, "cv-deep-learning", inbound)
        return

    demo_match = DEMO_PATTERN.search(text)
    if demo_match:
        await _start_fixture(settings, graph, demo_match.group(1), inbound)
        return

    natural_trigger = bool(
        REPO_URL_PATTERN.search(text)
        or re.search(r"https?://", text, re.IGNORECASE)
        or INTENT_PATTERN.search(text)
        or (active_draft is not None and text)
    )
    if natural_trigger:
        plan = await planner(
            settings,
            text,
            active_draft,
        )
        draft = save_repro_draft(
            settings,
            chat_id=inbound.chat_id,
            sender_open_id=inbound.sender_open_id,
            source_text=text,
            plan=plan,
        )
        await client.send_card(
            inbound.chat_id,
            draft_card_json(settings, draft),
            message_key("draft", f"{draft['id']}:{inbound.message_id}"),
        )
        return

    repo_match = REPO_URL_PATTERN.search(text)
    if repo_match:
        await client.send_markdown(
            inbound.chat_id,
            (
                "**已识别公开仓库**\n\n"
                f"{repo_match.group(0)}\n\n"
                "直接在会话里复现，请补成一条 `/repro` 指令：\n"
                "`/repro <仓库地址> metrics=名字:数值 cmd=<启动命令>`\n\n"
                "示例：\n"
                "`/repro https://github.com/octocat/Hello-World metrics=accuracy:0.95 "
                'cmd={python} -c "print(\'accuracy=0.95\')"`\n\n'
                "想先看效果可以发 `/demo success` 或 `/cv`。"
            ),
            message_key("repo-detected", inbound.message_id),
        )
        return

    await client.send_card(
        inbound.chat_id,
        guide_card_json(settings),
        message_key("help", inbound.message_id),
    )
