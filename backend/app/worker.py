from __future__ import annotations

import asyncio
import contextlib
import time
import traceback
from typing import Any

from .acceptance_docs import AcceptanceDocumentService
from .config import Settings
from .feishu import FeishuError, LarkCli
from .feishu_cards import progress_card_json, task_card_json
from .graph import ReproGraph
from .reporting import write_report
from .service import (
    add_evidence,
    add_task_event,
    claim_next_task,
    finish_run,
    get_task,
    set_task_status,
)
from .state import TaskStatus
from .utils import redact_secrets, truncate_text

# 只有运行超过这个秒数的阶段才会推送进度卡，避免演示场景刷屏
PROGRESS_MIN_SECONDS = 1.0
PROGRESS_POLL_SECONDS = 0.8
PROGRESS_STATUSES = {"PREPARING", "RUNNING", "EVALUATING"}


def notification_key(task_id: str, run_id: str) -> str:
    return f"task-done-{task_id[-12:]}-{run_id[-12:]}"


class ReproWorker:
    def __init__(self, settings: Settings, graph: ReproGraph):
        self.settings = settings
        self.graph = graph
        self.acceptance_docs = AcceptanceDocumentService(settings)
        self._stopping = asyncio.Event()

    async def run_forever(self) -> None:
        while not self._stopping.is_set():
            processed = await self.run_once()
            delay = 0.25 if processed else 1.0
            try:
                await asyncio.wait_for(self._stopping.wait(), timeout=delay)
            except asyncio.TimeoutError:
                pass

    def stop(self) -> None:
        self._stopping.set()

    async def run_once(self) -> bool:
        claimed = claim_next_task(self.settings)
        if claimed is None:
            return False
        task, run_id = claimed
        stop = asyncio.Event()
        watcher = asyncio.create_task(self._watch_progress(task, run_id, stop))
        try:
            await self.graph.resume_task(task, run_id)
        except Exception as exc:
            self._record_unexpected_failure(task, run_id, exc)
        finally:
            stop.set()
            watcher.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await watcher
        await self.acceptance_docs.ensure(task["id"])
        await self._notify_result(task["id"], run_id)
        return True

    async def _watch_progress(
        self, task: dict[str, Any], run_id: str, stop: asyncio.Event
    ) -> None:
        """轮询任务状态，阶段变化时推送实时进度卡片。"""
        started = time.monotonic()
        last_status = task.get("status")
        while not stop.is_set():
            try:
                await asyncio.wait_for(stop.wait(), PROGRESS_POLL_SECONDS)
                return
            except asyncio.TimeoutError:
                pass
            try:
                detail = get_task(self.settings, task["id"])
            except Exception:
                continue
            status = detail["status"]
            if status == last_status:
                continue
            elapsed = time.monotonic() - started
            if status in PROGRESS_STATUSES and elapsed < PROGRESS_MIN_SECONDS:
                # 尚未达到推送阈值：保留 last_status，下一轮再判断，避免短阶段被吞掉
                continue
            last_status = status
            if status not in PROGRESS_STATUSES:
                continue
            chat_id = detail.get("feishu_chat_id")
            if not chat_id:
                continue
            try:
                await LarkCli(self.settings.lark_cli).send_card(
                    chat_id,
                    progress_card_json(self.settings, detail, elapsed),
                    f"progress-{detail['id'][-8:]}-{run_id[-8:]}-{status.lower()}",
                )
            except FeishuError:
                # 进度推送失败不影响复现本身
                pass

    async def _notify_result(self, task_id: str, run_id: str) -> None:
        final = get_task(self.settings, task_id)
        chat_id = final.get("feishu_chat_id")
        if not chat_id:
            return
        if final["status"] not in {"SUCCEEDED", "FAILED", "NEEDS_HUMAN", "CANCELLED"}:
            return
        try:
            await LarkCli(self.settings.lark_cli).send_card(
                chat_id,
                task_card_json(self.settings, final),
                notification_key(final["id"], run_id),
            )
        except FeishuError as exc:
            # A notification failure must not roll back the reproduction result.
            add_task_event(
                self.settings,
                final["id"],
                "FEISHU_NOTIFY_FAILED",
                f"结果卡片发送失败：{str(exc)[:200]}",
            )

    def _record_unexpected_failure(
        self, task: dict[str, Any], run_id: str, exc: Exception
    ) -> None:
        error_text = truncate_text(
            redact_secrets(f"{exc}\n{traceback.format_exc()}"), self.settings.max_log_bytes
        )
        add_evidence(self.settings, run_id, "INTERNAL_ERROR", error_text)
        diagnosis = {
            "category": "INTERNAL_ERROR",
            "confidence": 1.0,
            "summary": "LangGraph 编排流程异常中断。",
            "evidence_snippets": [],
            "suggestions": ["检查后端日志与 LangGraph checkpoint"],
            "mode": "internal",
        }
        finish_run(
            self.settings,
            run_id,
            state=TaskStatus.NEEDS_HUMAN,
            exit_code=None,
            duration_seconds=None,
            failure_category="INTERNAL_ERROR",
            diagnosis=diagnosis,
            confidence=1.0,
        )
        try:
            set_task_status(
                self.settings,
                task["id"],
                TaskStatus.NEEDS_HUMAN,
                "LangGraph 编排异常，任务已转人工",
                "请查看内部错误证据",
            )
            write_report(self.settings, get_task(self.settings, task["id"]))
        except Exception:
            pass
