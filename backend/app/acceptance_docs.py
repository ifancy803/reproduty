from __future__ import annotations

import ast
import asyncio
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .config import Settings
from .feishu import LarkCli
from .service import (
    get_paper_spec,
    get_task,
    update_acceptance_doc,
    update_task_creator_name,
)
from .utils import redact_secrets, truncate_text


TERMINAL_STATUSES = {"SUCCEEDED", "FAILED", "NEEDS_HUMAN", "CANCELLED"}
CHINA_TZ = timezone(timedelta(hours=8))
STATUS_LABELS = {
    "DRAFT": "草案",
    "QUEUED": "排队中",
    "PREPARING": "准备中",
    "RUNNING": "执行中",
    "EVALUATING": "评估中",
    "SUCCEEDED": "已复现",
    "FAILED": "未通过",
    "NEEDS_HUMAN": "待人工",
    "CANCELLED": "已取消",
}
WORKSPACE_PATH_PATTERN = re.compile(
    r"""(?ix)
    (?:
        [A-Z]:\\
        |
        /
    )
    [^\r\n"']*?
    [\\/]data[\\/]workspaces[\\/]
    [^\s"']+
    """
)


def _sanitize(value: Any) -> str:
    text = redact_secrets(str(value or ""))
    return WORKSPACE_PATH_PATTERN.sub("[deployment-workspace]", text)


def _inline(value: Any, limit: int = 500) -> str:
    text = _sanitize(value).replace("|", "\\|")
    text = re.sub(r"\s+", " ", text).strip()
    return truncate_text(text, limit)


def _fence(value: Any, limit: int = 2500) -> str:
    text = _sanitize(value).strip()
    return truncate_text(text, limit).replace("```", "｀｀｀")


def _display_time(value: Any) -> str:
    raw = str(value or "").strip()
    if not raw:
        return "未记录"
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(CHINA_TZ).isoformat(timespec="seconds")
    except ValueError:
        return raw


def _display_date(value: Any) -> str:
    return _display_time(value)[:10]


def _command_preview(command: list[str], limit: int = 650) -> str:
    compact = " ".join(command or []).strip()
    if len(compact) <= limit:
        return compact
    return (
        compact[: limit - 32].rstrip()
        + "\n\n[命令过长，完整内容请在任务控制台查看]"
    )


def _safe_environment(snapshot: Any) -> dict[str, Any] | None:
    if not snapshot:
        return None
    if isinstance(snapshot, str):
        try:
            snapshot = json.loads(snapshot)
        except json.JSONDecodeError:
            return {"snapshot": _inline(snapshot, 1200)}
    if not isinstance(snapshot, dict):
        return None
    allowed = (
        "python",
        "platform",
        "timeout_seconds",
        "execution_mode",
        "commit_sha",
        "worker_id",
    )
    safe = {key: snapshot[key] for key in allowed if key in snapshot}
    if "python" in safe:
        safe["python"] = re.split(r"[\\/]", str(safe["python"]))[-1]
    return safe


def _safe_evidence_content(item: dict[str, Any]) -> str:
    content = str(item.get("content") or "")
    if item.get("kind") != "PROVENANCE_MANIFEST":
        return _fence(content, 2500)
    try:
        payload = ast.literal_eval(content)
    except (ValueError, SyntaxError):
        return _fence(content, 2500)
    if not isinstance(payload, dict):
        return _fence(content, 2500)
    summary = {
        key: payload[key]
        for key in (
            "repo_url",
            "commit_sha",
            "runner_mode",
            "resource_limits",
        )
        if key in payload
    }
    return _fence(json.dumps(summary, ensure_ascii=False, indent=2), 2500)


def acceptance_doc_title(task: dict[str, Any]) -> str:
    stamp = _display_date(task.get("created_at"))
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", stamp):
        stamp = datetime.now(timezone.utc).date().isoformat()
    task_ref = str(task.get("id") or "").replace("rt_", "")[-8:] or "unknown"
    title = _inline(task.get("title") or "未命名复现任务", 80)
    return f"[ReproDuty][{stamp}][{task_ref}] {title}"


def render_acceptance_markdown(
    settings: Settings,
    task: dict[str, Any],
    paper_payload: dict[str, Any] | None = None,
) -> str:
    latest = (task.get("runs") or [None])[-1]
    diagnosis = (latest or {}).get("diagnosis") or {}
    creator_name = _inline(task.get("created_by_name") or "未记录")
    creator_open_id = _inline(task.get("created_by_open_id") or "未记录")
    generated_at = datetime.now(CHINA_TZ).isoformat(timespec="seconds")
    console_url = (
        f"{settings.public_base_url.rstrip('/')}/tasks/{task['id']}"
        if settings.public_base_url
        else ""
    )
    lines = [
        f"# {acceptance_doc_title(task)}",
        "",
        "> 本验收文档由科研复刻Agent在任务进入终态后自动生成。"
        "结论仅基于本次代码、命令、日志与指标证据。",
        "",
        "## 1. 文档信息",
        "",
        "| 字段 | 内容 |",
        "|---|---|",
        f"| 任务 ID | `{_inline(task.get('id'))}` |",
        f"| 发起人 | {creator_name} |",
        f"| 发起人 open_id | `{creator_open_id}` |",
        f"| 发起时间 | {_display_time(task.get('created_at'))} |",
        f"| 文档生成时间 | {generated_at} |",
        f"| 当前状态 | {STATUS_LABELS.get(str(task.get('status')), task.get('status') or '未知')} |",
        f"| 控制台 | {console_url or '未配置公网地址'} |",
        "",
        "## 2. 复现结论",
        "",
        f"- 任务状态：**{_inline(task.get('status'))}**",
        f"- 当前说明：{_inline(task.get('status_detail') or '无')}",
    ]
    if latest:
        lines.extend(
            [
                f"- 执行尝试：第 {latest.get('attempt')} 次",
                f"- 退出码：`{latest.get('exit_code')}`",
                f"- 执行耗时：{latest.get('duration_seconds')} 秒",
                f"- 失败分类：`{_inline(latest.get('failure_category') or '无')}`",
                f"- 诊断模式：`{_inline(diagnosis.get('mode') or '未记录')}`",
                f"- 诊断置信度：{diagnosis.get('confidence', '未记录')}",
                "",
                _inline(diagnosis.get("summary") or "没有额外诊断摘要。", 1200),
            ]
        )
    else:
        lines.append("- 尚未产生运行记录。")

    metrics = (latest or {}).get("metrics") or []
    lines.extend(
        [
            "",
            "## 3. 验收指标",
            "",
            "| 指标 | 论文值 | 复现值 | 容差 | 结果 |",
            "|---|---:|---:|---:|---|",
        ]
    )
    if metrics:
        for metric in metrics:
            observed = (
                "未检测到"
                if metric.get("observed_value") is None
                else f"{float(metric['observed_value']):.8g}"
            )
            lines.append(
                f"| {_inline(metric.get('name'))} | "
                f"{float(metric.get('expected_value', 0)):.8g} | {observed} | "
                f"±{float(metric.get('tolerance', 0)):.8g} | "
                f"{'通过' if metric.get('passed') else '未通过'} |"
            )
    else:
        lines.append("| - | - | - | - | 无指标观测 |")

    lines.extend(
        [
            "",
            "## 4. 复现对象与命令",
            "",
            "| 字段 | 内容 |",
            "|---|---|",
            f"| 仓库 | {_inline(task.get('repo_url'))} |",
            f"| Commit | `{_inline(task.get('commit_sha') or '未指定')}` |",
            f"| 论文 | {_inline(task.get('paper_url') or '未指定')} |",
            f"| 执行超时 | {task.get('timeout_seconds')} 秒 |",
            "",
            "运行命令：",
            "",
            "```text",
            _fence(_command_preview(task.get("run_command") or []), 1200),
            "```",
        ]
    )

    snapshot = _safe_environment((latest or {}).get("environment_snapshot"))
    if snapshot:
        if not isinstance(snapshot, str):
            snapshot = json.dumps(snapshot, ensure_ascii=False, indent=2)
        lines.extend(
            [
                "",
                "## 5. 执行环境",
                "",
                "```json",
                _fence(snapshot, 3000),
                "```",
            ]
        )

    lines.extend(["", "## 6. 执行轨迹", ""])
    events = task.get("events") or []
    if events:
        for event in events[-30:]:
            transition = ""
            if event.get("to_status"):
                transition = f"（{event.get('from_status') or '-'} → {event['to_status']}）"
            lines.append(
                f"- `{_display_time(event.get('created_at'))}` "
                f"{_inline(event.get('message'), 500)}{transition}"
            )
    else:
        lines.append("- 暂无任务事件。")

    lines.extend(["", "## 7. 证据链", ""])
    evidence = (latest or {}).get("evidence") or []
    if evidence:
        for index, item in enumerate(evidence[:8], start=1):
            lines.extend(
                [
                    f"### 7.{index} {_inline(item.get('kind'), 80)}"
                    + (f" · {_inline(item.get('locator'), 200)}" if item.get("locator") else ""),
                    "",
                    "```text",
                    _safe_evidence_content(item),
                    "```",
                    "",
                ]
            )
    else:
        lines.append("- 暂无执行证据。")

    requirements = ((paper_payload or {}).get("spec") or {}).get("requirements") or []
    if requirements:
        lines.extend(
            [
                "",
                "## 8. 论文-代码一致性",
                "",
                "| 要求 | 状态 | 论文位置 | 说明 |",
                "|---|---|---|---|",
            ]
        )
        for item in requirements[:30]:
            lines.append(
                f"| {_inline(item.get('claim'), 500)} | "
                f"{_inline(item.get('status') or 'unverified', 80)} | "
                f"{_inline(item.get('section') or '-', 120)} | "
                f"{_inline(item.get('notes') or '-', 500)} |"
            )

    suggestions = diagnosis.get("suggestions") or []
    lines.extend(["", "## 9. 风险、限制与后续动作", ""])
    if suggestions:
        lines.extend(f"- {_inline(item, 500)}" for item in suggestions[:10])
    else:
        lines.append("- 无额外自动修复建议。")
    lines.extend(
        [
            "- 自动判定不能替代论文作者确认或完整的科研审稿。",
            "- 若复现指标依赖随机种子、数据版本或外部模型，请结合证据链人工复核。",
            "",
            "---",
            "",
            "生成器：ReproDuty Acceptance Document v1",
            f"任务控制台：{console_url or '未配置'}",
        ]
    )
    return "\n".join(lines).strip() + "\n"


class AcceptanceDocumentService:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._locks: dict[str, asyncio.Lock] = {}
        self._current_user_open_id: str | None = None

    async def ensure(
        self,
        task_id: str,
        *,
        force: bool = False,
    ) -> dict[str, Any]:
        task = get_task(self.settings, task_id)
        if task["status"] not in TERMINAL_STATUSES:
            return task
        if not self.settings.acceptance_doc_enabled:
            if task.get("acceptance_doc_status") != "DISABLED":
                update_acceptance_doc(self.settings, task_id, status="DISABLED")
            return get_task(self.settings, task_id)
        if not self.settings.acceptance_doc_folder_token:
            update_acceptance_doc(
                self.settings,
                task_id,
                status="FAILED",
                error="未配置验收文档文件夹 token",
            )
            return get_task(self.settings, task_id)
        if task.get("acceptance_doc_url") and task.get("acceptance_doc_status") == "CREATED" and not force:
            return task

        lock = self._locks.setdefault(task_id, asyncio.Lock())
        async with lock:
            task = get_task(self.settings, task_id)
            if task.get("acceptance_doc_url") and task.get("acceptance_doc_status") == "CREATED" and not force:
                return task
            update_acceptance_doc(self.settings, task_id, status="PENDING")
            try:
                if not task.get("created_by_name") and task.get("created_by_open_id"):
                    name = await self._lookup_user_name(str(task["created_by_open_id"]))
                    if name:
                        update_task_creator_name(self.settings, task_id, name)
                        task = get_task(self.settings, task_id)
                updated_existing = bool(task.get("acceptance_doc_url"))
                if updated_existing:
                    created = await self._update_document(task, str(task["acceptance_doc_url"]))
                else:
                    created = await self._create_document(task)
                token = str(created.get("document_id") or task.get("acceptance_doc_token") or "")
                url = str(created.get("url") or task.get("acceptance_doc_url") or "")
                if not url:
                    raise RuntimeError("飞书文档创建成功但未返回 URL")
                errors: list[str] = []
                if updated_existing:
                    title_error = await self._rename_document(url, acceptance_doc_title(task))
                    if title_error:
                        errors.append(title_error)
                share_error = await self._share_document(
                    url,
                    str(task.get("created_by_open_id") or ""),
                )
                if share_error:
                    errors.append(share_error)
                update_acceptance_doc(
                    self.settings,
                    task_id,
                    status="CREATED",
                    token=token,
                    url=url,
                    error="；".join(errors) or None,
                )
            except Exception as exc:
                update_acceptance_doc(
                    self.settings,
                    task_id,
                    status="FAILED",
                    error=str(exc),
                )
        return get_task(self.settings, task_id)

    async def _lookup_user_name(self, open_id: str) -> str | None:
        try:
            result = await self._run_cli(
                [
                    "contact",
                    "+get-user",
                    "--user-id",
                    open_id,
                    "--user-id-type",
                    "open_id",
                    "--as",
                    "user",
                    "--format",
                    "json",
                ]
            )
            return str(((result.get("data") or {}).get("user") or {}).get("name") or "") or None
        except Exception:
            return None

    def _write_draft(self, task: dict[str, Any]) -> Path:
        work_dir = self.settings.data_dir / "acceptance-docs" / task["id"]
        work_dir.mkdir(parents=True, exist_ok=True)
        draft = work_dir / "acceptance.md"
        draft.write_text(
            render_acceptance_markdown(
                self.settings,
                task,
                get_paper_spec(self.settings, task["id"]),
            ),
            encoding="utf-8",
        )
        return work_dir

    async def _create_document(self, task: dict[str, Any]) -> dict[str, Any]:
        work_dir = self._write_draft(task)
        result = await self._run_cli(
            [
                "docs",
                "+create",
                "--as",
                "user",
                "--doc-format",
                "markdown",
                "--content",
                "@./acceptance.md",
                "--parent-token",
                self.settings.acceptance_doc_folder_token,
                "--title",
                acceptance_doc_title(task),
                "--format",
                "json",
            ],
            cwd=work_dir,
        )
        document = (result.get("data") or {}).get("document") or {}
        if not result.get("ok") or not document.get("url"):
            raise RuntimeError(
                json.dumps(result, ensure_ascii=False)[:1000]
            )
        return document

    async def _update_document(self, task: dict[str, Any], url: str) -> dict[str, Any]:
        work_dir = self._write_draft(task)
        result = await self._run_cli(
            [
                "docs",
                "+update",
                "--as",
                "user",
                "--doc",
                url,
                "--command",
                "overwrite",
                "--doc-format",
                "markdown",
                "--content",
                "@./acceptance.md",
                "--format",
                "json",
            ],
            cwd=work_dir,
        )
        if not result.get("ok"):
            raise RuntimeError(json.dumps(result, ensure_ascii=False)[:1000])
        return {
            "document_id": str(task.get("acceptance_doc_token") or ""),
            "url": url,
        }

    async def _share_document(self, url: str, open_id: str) -> str | None:
        if not open_id:
            return "任务未记录发起人 open_id，未能自动授予查看权限"
        current_user = await self._whoami_open_id()
        if current_user and current_user == open_id:
            return None
        try:
            result = await self._run_cli(
                [
                    "drive",
                    "+member-add",
                    "--as",
                    "user",
                    "--token",
                    url,
                    "--type",
                    "docx",
                    "--member-id",
                    open_id,
                    "--member-type",
                    "openid",
                    "--perm",
                    "view",
                    "--need-notification",
                    "--yes",
                    "--format",
                    "json",
                ]
            )
            if not result.get("ok"):
                return f"文档已生成，但授权发起人失败：{json.dumps(result, ensure_ascii=False)[:600]}"
        except Exception as exc:
            return f"文档已生成，但授权发起人失败：{str(exc)[:600]}"
        return None

    async def _rename_document(self, url: str, title: str) -> str | None:
        try:
            result = await self._run_cli(
                [
                    "drive",
                    "+update-title",
                    "--as",
                    "user",
                    "--url",
                    url,
                    "--title",
                    title,
                    "--format",
                    "json",
                ]
            )
            if not result.get("ok"):
                return f"文档正文已更新，但标题更新失败：{json.dumps(result, ensure_ascii=False)[:500]}"
        except Exception as exc:
            return f"文档正文已更新，但标题更新失败：{str(exc)[:500]}"
        return None

    async def _whoami_open_id(self) -> str | None:
        if self._current_user_open_id is not None:
            return self._current_user_open_id
        try:
            result = await self._run_cli(["whoami"])
            self._current_user_open_id = str(
                ((result.get("onBehalfOf") or {}).get("openId") or "")
            ) or None
        except Exception:
            return None
        return self._current_user_open_id

    async def _run_cli(
        self,
        args: list[str],
        *,
        cwd: Path | None = None,
    ) -> dict[str, Any]:
        prefix = LarkCli(self.settings.lark_cli).command_prefix
        process = await asyncio.create_subprocess_exec(
            *prefix,
            *args,
            cwd=str(cwd or self.settings.project_root),
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout, stderr = await asyncio.wait_for(
                process.communicate(),
                timeout=self.settings.acceptance_doc_timeout_seconds,
            )
        except asyncio.TimeoutError:
            process.kill()
            await process.wait()
            raise RuntimeError("飞书云文档命令执行超时")
        text = stdout.decode("utf-8", errors="replace").strip()
        error = stderr.decode("utf-8", errors="replace").strip()
        if process.returncode != 0:
            raise RuntimeError(redact_secrets(error or text or "飞书云文档命令失败")[:1200])
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"飞书云文档命令返回了无效 JSON：{text[:500]}") from exc
        if not isinstance(payload, dict):
            raise RuntimeError("飞书云文档命令返回格式不正确")
        return payload


acceptance_document_service = AcceptanceDocumentService
