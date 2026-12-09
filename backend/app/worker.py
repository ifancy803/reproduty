from __future__ import annotations

import asyncio
import traceback
from typing import Any

from .config import Settings
from .feishu import FeishuError, LarkCli
from .feishu_cards import task_card_json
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


def notification_key(task_id: str, run_id: str) -> str:
    return f"task-done-{task_id[-12:]}-{run_id[-12:]}"


class ReproWorker:
    def __init__(self, settings: Settings, graph: ReproGraph):
        self.settings = settings
        self.graph = graph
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
        try:
            await self.graph.resume_task(task, run_id)
            final = get_task(self.settings, task["id"])
            if final.get("feishu_chat_id") and final["status"] in {
                "SUCCEEDED",
                "FAILED",
                "NEEDS_HUMAN",
                "CANCELLED",
            }:
                try:
                    await LarkCli(self.settings.lark_cli).send_card(
                        final["feishu_chat_id"],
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
        except Exception as exc:
            self._record_unexpected_failure(task, run_id, exc)
        return True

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
