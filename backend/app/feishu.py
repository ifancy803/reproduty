from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import shutil
from pathlib import Path
from typing import TYPE_CHECKING, Any, Awaitable, Callable

from .config import Settings
from .feishu_cards import guide_card_json, task_card_json
from .fixtures import FIXTURES
from .models import FeishuInbound, TaskCreate
from .service import confirm_task, create_task, get_task, mark_feishu_processed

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


async def handle_feishu_message(
    settings: Settings,
    inbound: FeishuInbound,
    graph: "ReproGraph | None" = None,
) -> None:
    text = inbound.text.strip()
    if text.lower() in {"/help", "/guide", "帮助", "怎么用"}:
        client = LarkCli(settings.lark_cli)
        await client.send_card(
            inbound.chat_id,
            guide_card_json(settings),
            message_key("guide", inbound.message_id),
        )
        return
    if CV_PATTERN.search(text):
        fixture = FIXTURES["cv-deep-learning"]
        task = create_task(
            settings,
            TaskCreate(
                title=str(fixture["title"]),
                fixture_key="cv-deep-learning",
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
            task_card_json(settings, queued),
            message_key("cv-started", task["id"]),
        )
        return
    demo_match = DEMO_PATTERN.search(text)
    if demo_match:
        key = demo_match.group(1)
        fixture = FIXTURES[key]
        task = create_task(
            settings,
            TaskCreate(
                title=str(fixture["title"]),
                fixture_key=key,  # type: ignore[arg-type]
                feishu_chat_id=inbound.chat_id,
                feishu_message_id=inbound.message_id,
                created_by_open_id=inbound.sender_open_id,
            ),
        )
        if graph is not None:
            await graph.initialize_task(task["id"])
        client = LarkCli(settings.lark_cli)
        await client.send_card(
            inbound.chat_id,
            task_card_json(settings, task),
            message_key("task-created", task["id"]),
        )
        return

    repo_match = REPO_URL_PATTERN.search(text)
    if repo_match:
        client = LarkCli(settings.lark_cli)
        await client.send_markdown(
            inbound.chat_id,
            (
                "**已识别公开仓库**\n\n"
                f"{repo_match.group(0)}\n\n"
                "复现任务还需要补充 commit、论文指标和启动命令。"
                f"请打开 Web 工作台继续填写：{settings.public_base_url}/new"
            ),
            message_key("repo-detected", inbound.message_id),
        )
        return

    client = LarkCli(settings.lark_cli)
    await client.send_card(
        inbound.chat_id,
        guide_card_json(settings),
        message_key("help", inbound.message_id),
    )
