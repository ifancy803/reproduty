from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .config import Settings
from .crypto import encrypt_secret, secret_hint
from .db import connect, transaction
from .fixtures import fixture_payload
from .models import ActionNote, TaskCreate
from .state import TaskStatus, can_transition
from .utils import json_dumps, json_loads, utc_now


class ServiceError(ValueError):
    pass


def _task_id() -> str:
    return f"rt_{uuid.uuid4().hex[:16]}"


def _run_id() -> str:
    return f"run_{uuid.uuid4().hex[:16]}"


def _row_to_task(row: Any) -> dict[str, Any]:
    task = dict(row)
    for key in (
        "expected_metrics",
        "metric_tolerances",
        "setup_commands",
        "run_command",
        "smoke_command",
    ):
        task[key] = json_loads(task.get(key), [] if key.endswith("command") else {})
    return task


def create_task(settings: Settings, payload: TaskCreate) -> dict[str, Any]:
    data = payload.model_dump()
    if payload.fixture_key:
        fixture = fixture_payload(payload.fixture_key)
        for key in (
            "repo_url",
            "paper_url",
            "expected_metrics",
            "metric_tolerances",
            "run_command",
            "timeout_seconds",
        ):
            if key == "timeout_seconds":
                if data.get(key) == 60:
                    data[key] = fixture[key]
            elif not data.get(key):
                data[key] = fixture[key]
        if not data["repo_url"]:
            data["repo_url"] = fixture["repo_url"]

    task_id = _task_id()
    now = utc_now()
    with transaction(settings.db_path) as connection:
        connection.execute(
            """
            INSERT INTO tasks (
                id, title, fixture_key, repo_url, paper_url, commit_sha,
                expected_metrics, metric_tolerances, setup_commands, run_command,
                smoke_command, timeout_seconds, status, status_detail, created_by_open_id,
                created_by_name, feishu_chat_id, feishu_message_id,
                acceptance_doc_status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                task_id,
                data["title"],
                data["fixture_key"],
                data["repo_url"],
                data["paper_url"],
                data["commit_sha"],
                json_dumps(data["expected_metrics"]),
                json_dumps(data["metric_tolerances"]),
                json_dumps(data["setup_commands"]),
                json_dumps(data["run_command"]),
                json_dumps(data["smoke_command"]),
                data["timeout_seconds"],
                TaskStatus.DRAFT.value,
                "等待用户确认执行计划",
                data["created_by_open_id"],
                data["created_by_name"],
                data["feishu_chat_id"],
                data["feishu_message_id"],
                "DISABLED",
                now,
                now,
            ),
        )
        connection.execute(
            """
            INSERT INTO task_events(task_id, event_type, from_status, to_status, message, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (task_id, "TASK_CREATED", None, TaskStatus.DRAFT.value, "复现任务已创建", now),
        )
    return get_task(settings, task_id)


def _transition(
    connection: Any,
    task_id: str,
    target: TaskStatus,
    message: str,
    detail: str | None = None,
) -> dict[str, Any]:
    row = connection.execute("SELECT status FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if row is None:
        raise ServiceError("任务不存在")
    current = row["status"]
    if not can_transition(current, target.value):
        raise ServiceError(f"非法状态转换：{current} → {target.value}")
    now = utc_now()
    connection.execute(
        "UPDATE tasks SET status = ?, status_detail = ?, updated_at = ? WHERE id = ?",
        (target.value, detail or message, now, task_id),
    )
    connection.execute(
        """
        INSERT INTO task_events(task_id, event_type, from_status, to_status, message, created_at)
        VALUES (?, 'STATUS_CHANGED', ?, ?, ?, ?)
        """,
        (task_id, current, target.value, message, now),
    )
    return {"from": current, "to": target.value, "message": message}


def confirm_task(settings: Settings, task_id: str) -> dict[str, Any]:
    with transaction(settings.db_path) as connection:
        _transition(
            connection,
            task_id,
            TaskStatus.QUEUED,
            "执行计划已确认，任务进入队列",
            "等待执行器领取任务",
        )
    return get_task(settings, task_id)


def retry_task(settings: Settings, task_id: str, note: ActionNote) -> dict[str, Any]:
    with transaction(settings.db_path) as connection:
        _transition(
            connection,
            task_id,
            TaskStatus.QUEUED,
            note.note or "用户请求重新运行",
            "等待新的执行尝试",
        )
    return get_task(settings, task_id)


def cancel_task(settings: Settings, task_id: str, note: ActionNote) -> dict[str, Any]:
    with transaction(settings.db_path) as connection:
        _transition(
            connection,
            task_id,
            TaskStatus.CANCELLED,
            note.note or "用户取消任务",
            "任务已取消",
        )
    return get_task(settings, task_id)


def escalate_task(settings: Settings, task_id: str, note: ActionNote) -> dict[str, Any]:
    now = utc_now()
    with transaction(settings.db_path) as connection:
        task = connection.execute("SELECT status FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if task is None:
            raise ServiceError("任务不存在")
        if task["status"] != TaskStatus.NEEDS_HUMAN.value:
            _transition(
                connection,
                task_id,
                TaskStatus.NEEDS_HUMAN,
                note.note or "任务转人工处理",
                "等待值班人员处理",
            )
        run = connection.execute(
            "SELECT id FROM runs WHERE task_id = ? ORDER BY attempt DESC LIMIT 1", (task_id,)
        ).fetchone()
        escalation_id = f"esc_{uuid.uuid4().hex[:16]}"
        connection.execute(
            """
            INSERT INTO escalations(
                id, task_id, run_id, assignee_open_id, reason, resolution, status, created_at
            ) VALUES (?, ?, ?, ?, ?, NULL, 'OPEN', ?)
            """,
            (
                escalation_id,
                task_id,
                run["id"] if run else None,
                note.assignee_open_id,
                note.note or "需要人工确认复现结果",
                now,
            ),
        )
        connection.execute(
            "INSERT INTO task_events(task_id, event_type, message, created_at) VALUES (?, ?, ?, ?)",
            (task_id, "ESCALATED", note.note or "已创建人工处理请求", now),
        )
    return get_task(settings, task_id)


def get_task(settings: Settings, task_id: str) -> dict[str, Any]:
    with connect(settings.db_path) as connection:
        row = connection.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if row is None:
            raise ServiceError("任务不存在")
        task = _row_to_task(row)
        task["events"] = [
            dict(event)
            for event in connection.execute(
                "SELECT * FROM task_events WHERE task_id = ? ORDER BY id", (task_id,)
            ).fetchall()
        ]
        task["runs"] = []
        for run_row in connection.execute(
            "SELECT * FROM runs WHERE task_id = ? ORDER BY attempt", (task_id,)
        ).fetchall():
            run = dict(run_row)
            run["diagnosis"] = json_loads(run.pop("diagnosis_json"), {})
            run["evidence"] = [
                dict(item)
                for item in connection.execute(
                    "SELECT * FROM evidence WHERE run_id = ? ORDER BY id", (run["id"],)
                ).fetchall()
            ]
            run["metrics"] = [
                dict(item)
                for item in connection.execute(
                    "SELECT * FROM metric_observations WHERE run_id = ? ORDER BY id",
                    (run["id"],),
                ).fetchall()
            ]
            task["runs"].append(run)
        task["escalations"] = [
            dict(item)
            for item in connection.execute(
                "SELECT * FROM escalations WHERE task_id = ? ORDER BY created_at", (task_id,)
            ).fetchall()
        ]
        return task


def get_run_context(settings: Settings, run_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    with connect(settings.db_path) as connection:
        row = connection.execute(
            """
            SELECT r.*, t.id AS task_id
            FROM runs r
            JOIN tasks t ON t.id = r.task_id
            WHERE r.id = ?
            """,
            (run_id,),
        ).fetchone()
    if row is None:
        raise ServiceError("运行记录不存在")
    run = dict(row)
    return get_task(settings, str(run["task_id"])), run


def update_delegated_stage(
    settings: Settings,
    run_id: str,
    status: TaskStatus,
    message: str,
    detail: str | None = None,
) -> dict[str, Any]:
    task, _ = get_run_context(settings, run_id)
    if task["status"] == TaskStatus.CANCELLED.value:
        return task
    with transaction(settings.db_path) as connection:
        _transition(connection, task["id"], status, message, detail)
    return get_task(settings, task["id"])


def complete_delegated_run(
    settings: Settings,
    run_id: str,
    *,
    target: TaskStatus,
    exit_code: int | None,
    duration_seconds: float | None,
    failure_category: str | None,
    diagnosis: dict[str, Any],
    confidence: float,
    environment_snapshot: dict[str, Any] | None,
    evidence: list[dict[str, Any]],
    observations: list[dict[str, Any]],
    commit_sha: str | None,
    output: str,
) -> dict[str, Any]:
    task, _ = get_run_context(settings, run_id)
    if task["status"] == TaskStatus.CANCELLED.value:
        return task
    if task["status"] == TaskStatus.PREPARING.value:
        task = update_delegated_stage(
            settings,
            run_id,
            TaskStatus.RUNNING,
            "部署端 Worker 已开始执行",
            "等待部署端回传执行结果",
        )
    if task["status"] == TaskStatus.RUNNING.value:
        task = update_delegated_stage(
            settings,
            run_id,
            TaskStatus.EVALUATING,
            "部署端执行结束，正在评估指标",
            "正在解析部署端回传的日志与指标",
        )
    if commit_sha:
        update_task_commit(settings, task["id"], commit_sha)
    for item in evidence:
        add_evidence(
            settings,
            run_id,
            str(item["kind"]),
            str(item["content"]),
            item.get("locator"),
        )
    clear_metric_observations(settings, run_id)
    add_metric_observations(settings, run_id, observations)
    finish_run(
        settings,
        run_id,
        state=target,
        exit_code=exit_code,
        duration_seconds=duration_seconds,
        failure_category=failure_category,
        diagnosis=diagnosis,
        confidence=confidence,
        environment_snapshot=environment_snapshot,
    )
    message = {
        TaskStatus.SUCCEEDED: "部署端 Worker 完成复现，指标满足容差",
        TaskStatus.FAILED: "部署端 Worker 完成执行，但指标未通过容差",
        TaskStatus.NEEDS_HUMAN: "部署端 Worker 执行未完成，已转人工处理",
    }.get(target, f"部署端 Worker 已结束，状态 {target.value}")
    set_task_status(settings, task["id"], target, message)
    add_task_event(
        settings,
        task["id"],
        "REMOTE_WORKER_FINISHED",
        f"部署端执行完成；输出长度 {len(output)} 字符",
    )
    final = get_task(settings, task["id"])
    from .reporting import write_report

    write_report(settings, final)
    return final


def _task_visibility(
    *,
    chat_id: str | None = None,
    created_by_open_id: str | None = None,
) -> tuple[str, list[Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if chat_id:
        clauses.append("feishu_chat_id = ?")
        params.append(chat_id)
    if created_by_open_id:
        clauses.append("created_by_open_id = ?")
        params.append(created_by_open_id)
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    return where, params


def list_tasks(
    settings: Settings,
    limit: int = 100,
    *,
    chat_id: str | None = None,
    created_by_open_id: str | None = None,
) -> list[dict[str, Any]]:
    where, params = _task_visibility(
        chat_id=chat_id,
        created_by_open_id=created_by_open_id,
    )
    with connect(settings.db_path) as connection:
        rows = connection.execute(
            f"SELECT * FROM tasks{where} ORDER BY created_at DESC LIMIT ?",
            (*params, limit),
        ).fetchall()
        return [_row_to_task(row) for row in rows]


def overview(
    settings: Settings,
    *,
    chat_id: str | None = None,
    created_by_open_id: str | None = None,
) -> dict[str, Any]:
    where, params = _task_visibility(
        chat_id=chat_id,
        created_by_open_id=created_by_open_id,
    )
    task_where = (
        where.replace("feishu_chat_id", "t.feishu_chat_id").replace(
            "created_by_open_id", "t.created_by_open_id"
        )
        if where
        else ""
    )
    with connect(settings.db_path) as connection:
        counts = {
            row["status"]: row["count"]
            for row in connection.execute(
                f"SELECT status, COUNT(*) AS count FROM tasks{where} GROUP BY status",
                params,
            ).fetchall()
        }
        total = sum(counts.values())
        failures = [
            dict(row)
            for row in connection.execute(
                f"""
                SELECT failure_category, COUNT(*) AS count
                FROM runs r
                JOIN tasks t ON t.id = r.task_id
                WHERE r.failure_category IS NOT NULL AND r.failure_category != ''
                {('AND ' + task_where.removeprefix(' WHERE ')) if task_where else ''}
                GROUP BY failure_category
                ORDER BY count DESC
                """,
                params,
            ).fetchall()
        ]
        avg = connection.execute(
            f"""
            SELECT AVG(r.duration_seconds) AS value
            FROM runs r
            JOIN tasks t ON t.id = r.task_id
            WHERE r.duration_seconds IS NOT NULL
            {('AND ' + task_where.removeprefix(' WHERE ')) if task_where else ''}
            """,
            params,
        ).fetchone()["value"]
        recent = [
            _row_to_task(row)
            for row in connection.execute(
                f"SELECT * FROM tasks{where} ORDER BY created_at DESC LIMIT 6",
                params,
            ).fetchall()
        ]
        return {
            "total": total,
            "counts": counts,
            "average_duration_seconds": round(avg, 2) if avg is not None else None,
            "failure_categories": failures,
            "recent_tasks": recent,
        }


def claim_next_task(settings: Settings) -> tuple[dict[str, Any], str] | None:
    run_id = _run_id()
    now = utc_now()
    with transaction(settings.db_path) as connection:
        row = connection.execute(
            """
            SELECT * FROM tasks
            WHERE status = ?
            ORDER BY created_at
            LIMIT 1
            """,
            (TaskStatus.QUEUED.value,),
        ).fetchone()
        if row is None:
            return None
        task = _row_to_task(row)
        attempt = connection.execute(
            "SELECT COALESCE(MAX(attempt), 0) + 1 AS next FROM runs WHERE task_id = ?",
            (task["id"],),
        ).fetchone()["next"]
        _transition(
            connection,
            task["id"],
            TaskStatus.PREPARING,
            "执行器已领取任务，正在准备工作区",
            "正在准备仓库与依赖",
        )
        connection.execute(
            """
            INSERT INTO runs(id, task_id, attempt, state, started_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (run_id, task["id"], attempt, TaskStatus.PREPARING.value, now),
        )
    task = get_task(settings, task["id"])
    return task, run_id


def set_task_status(
    settings: Settings,
    task_id: str,
    target: TaskStatus,
    message: str,
    detail: str | None = None,
) -> None:
    with transaction(settings.db_path) as connection:
        _transition(connection, task_id, target, message, detail)


def add_task_event(settings: Settings, task_id: str, event_type: str, message: str) -> None:
    with transaction(settings.db_path) as connection:
        connection.execute(
            """
            INSERT INTO task_events(task_id, event_type, message, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (task_id, event_type, message, utc_now()),
        )


def update_task_detail(settings: Settings, task_id: str, detail: str) -> None:
    with transaction(settings.db_path) as connection:
        connection.execute(
            "UPDATE tasks SET status_detail = ?, updated_at = ? WHERE id = ?",
            (detail, utc_now(), task_id),
        )


def update_task_commit(settings: Settings, task_id: str, commit_sha: str) -> None:
    with transaction(settings.db_path) as connection:
        connection.execute(
            "UPDATE tasks SET commit_sha = ?, updated_at = ? WHERE id = ?",
            (commit_sha, utc_now(), task_id),
        )


def update_task_creator_name(settings: Settings, task_id: str, name: str | None) -> None:
    if not name:
        return
    with transaction(settings.db_path) as connection:
        connection.execute(
            "UPDATE tasks SET created_by_name = ?, updated_at = ? WHERE id = ?",
            (name[:120], utc_now(), task_id),
        )


def update_acceptance_doc(
    settings: Settings,
    task_id: str,
    *,
    status: str,
    token: str | None = None,
    url: str | None = None,
    error: str | None = None,
) -> None:
    with transaction(settings.db_path) as connection:
        connection.execute(
            """
            UPDATE tasks
            SET acceptance_doc_status = ?,
                acceptance_doc_token = COALESCE(?, acceptance_doc_token),
                acceptance_doc_url = COALESCE(?, acceptance_doc_url),
                acceptance_doc_error = ?,
                acceptance_doc_created_at = CASE
                    WHEN ? = 'CREATED' THEN ?
                    ELSE acceptance_doc_created_at
                END,
                updated_at = ?
            WHERE id = ?
            """,
            (
                status,
                token,
                url,
                error[:1000] if error else None,
                status,
                utc_now(),
                utc_now(),
                task_id,
            ),
        )


def update_run_path(settings: Settings, run_id: str, workspace: Path) -> None:
    with transaction(settings.db_path) as connection:
        connection.execute(
            "UPDATE runs SET workspace_path = ? WHERE id = ?",
            (str(workspace), run_id),
        )


def add_evidence(
    settings: Settings,
    run_id: str,
    kind: str,
    content: str,
    locator: str | None = None,
) -> None:
    with transaction(settings.db_path) as connection:
        connection.execute(
            """
            INSERT INTO evidence(run_id, kind, locator, content, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (run_id, kind, locator, content, utc_now()),
        )


def finish_run(
    settings: Settings,
    run_id: str,
    *,
    state: TaskStatus,
    exit_code: int | None,
    duration_seconds: float | None,
    failure_category: str | None,
    diagnosis: dict[str, Any] | None,
    confidence: float | None,
    environment_snapshot: dict[str, Any] | None = None,
) -> None:
    with transaction(settings.db_path) as connection:
        connection.execute(
            """
            UPDATE runs
            SET state = ?, finished_at = ?, exit_code = ?, duration_seconds = ?,
                failure_category = ?, diagnosis_json = ?, confidence = ?,
                environment_snapshot = ?
            WHERE id = ?
            """,
            (
                state.value,
                utc_now(),
                exit_code,
                duration_seconds,
                failure_category,
                json_dumps(diagnosis or {}),
                confidence,
                json_dumps(environment_snapshot or {}),
                run_id,
            ),
        )


def add_metric_observations(settings: Settings, run_id: str, observations: list[dict[str, Any]]) -> None:
    with transaction(settings.db_path) as connection:
        connection.executemany(
            """
            INSERT INTO metric_observations(
                run_id, name, observed_value, expected_value, tolerance, passed
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    run_id,
                    item["name"],
                    item["observed_value"],
                    item["expected_value"],
                    item["tolerance"],
                    1 if item["passed"] else 0,
                )
                for item in observations
            ],
        )


def clear_metric_observations(settings: Settings, run_id: str) -> None:
    with transaction(settings.db_path) as connection:
        connection.execute(
            "DELETE FROM metric_observations WHERE run_id = ?",
            (run_id,),
        )


def mark_feishu_processed(settings: Settings, message_id: str) -> bool:
    try:
        with transaction(settings.db_path) as connection:
            connection.execute(
                "INSERT INTO feishu_messages(message_id, processed_at) VALUES (?, ?)",
                (message_id, utc_now()),
            )
        return True
    except Exception:
        return False


def save_paper_spec(
    settings: Settings,
    task_id: str,
    *,
    paper_url: str,
    paper_title: str,
    source_kind: str,
    source_text: str,
    spec: dict[str, Any],
    generated_by: str,
) -> None:
    with transaction(settings.db_path) as connection:
        connection.execute(
            """
            INSERT INTO paper_specs(
                task_id, paper_url, paper_title, source_kind, source_text,
                spec_json, generated_by, generated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(task_id) DO UPDATE SET
                paper_url = excluded.paper_url,
                paper_title = excluded.paper_title,
                source_kind = excluded.source_kind,
                source_text = excluded.source_text,
                spec_json = excluded.spec_json,
                generated_by = excluded.generated_by,
                generated_at = excluded.generated_at
            """,
            (
                task_id,
                paper_url,
                paper_title,
                source_kind,
                source_text,
                json_dumps(spec),
                generated_by,
                utc_now(),
            ),
        )


def get_paper_spec(settings: Settings, task_id: str) -> dict[str, Any] | None:
    with connect(settings.db_path) as connection:
        row = connection.execute(
            "SELECT * FROM paper_specs WHERE task_id = ?",
            (task_id,),
        ).fetchone()
    if row is None:
        return None
    payload = dict(row)
    payload["spec"] = json_loads(payload.pop("spec_json"), {})
    return payload


def update_paper_spec(settings: Settings, task_id: str, spec: dict[str, Any]) -> None:
    with transaction(settings.db_path) as connection:
        connection.execute(
            "UPDATE paper_specs SET spec_json = ?, generated_at = ? WHERE task_id = ?",
            (json_dumps(spec), utc_now(), task_id),
        )


def _llm_profile_row_to_public(row: Any) -> dict[str, Any]:
    data = dict(row)
    data.pop("api_key_encrypted", None)
    return data


def list_llm_profiles(settings: Settings) -> list[dict[str, Any]]:
    with connect(settings.db_path) as connection:
        rows = connection.execute(
            "SELECT * FROM llm_profiles ORDER BY updated_at DESC"
        ).fetchall()
    return [_llm_profile_row_to_public(row) for row in rows]


def get_llm_profile(settings: Settings, profile_id: str) -> dict[str, Any] | None:
    with connect(settings.db_path) as connection:
        row = connection.execute(
            "SELECT * FROM llm_profiles WHERE id = ?",
            (profile_id,),
        ).fetchone()
    return dict(row) if row else None


def create_llm_profile(
    settings: Settings,
    *,
    name: str,
    provider: str,
    model: str,
    base_url: str,
    api_key: str,
    temperature: float,
    timeout_seconds: int,
    enabled: bool,
    actor_open_id: str | None,
) -> dict[str, Any]:
    profile_id = f"lp_{uuid.uuid4().hex[:16]}"
    now = utc_now()
    with transaction(settings.db_path) as connection:
        first = connection.execute("SELECT COUNT(*) AS count FROM llm_profiles").fetchone()["count"] == 0
        connection.execute(
            """
            INSERT INTO llm_profiles(
                id, name, provider, model, base_url, api_key_encrypted, api_key_hint,
                temperature, timeout_seconds, enabled, is_active,
                updated_by_open_id, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                profile_id,
                name,
                provider,
                model,
                base_url.rstrip("/"),
                encrypt_secret(settings, api_key),
                secret_hint(api_key),
                temperature,
                timeout_seconds,
                1 if enabled else 0,
                1 if first and enabled else 0,
                actor_open_id,
                now,
                now,
            ),
        )
        connection.execute(
            "INSERT INTO llm_audit(profile_id, action, actor_open_id, detail, created_at) "
            "VALUES (?, 'create', ?, ?, ?)",
            (profile_id, actor_open_id, f"创建模型配置 {name}", now),
        )
    profile = get_llm_profile(settings, profile_id)
    assert profile is not None
    return profile


def update_llm_profile(
    settings: Settings,
    profile_id: str,
    *,
    name: str | None,
    provider: str | None,
    model: str | None,
    base_url: str | None,
    api_key: str | None,
    temperature: float | None,
    timeout_seconds: int | None,
    enabled: bool | None,
    actor_open_id: str | None,
) -> dict[str, Any]:
    with transaction(settings.db_path) as connection:
        row = connection.execute(
            "SELECT * FROM llm_profiles WHERE id = ?",
            (profile_id,),
        ).fetchone()
        if row is None:
            raise ServiceError("模型配置不存在")
        connection.execute(
            """
            UPDATE llm_profiles SET
                name = ?,
                provider = ?,
                model = ?,
                base_url = ?,
                api_key_encrypted = ?,
                api_key_hint = ?,
                temperature = ?,
                timeout_seconds = ?,
                enabled = ?,
                is_active = ?,
                updated_by_open_id = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                name or row["name"],
                provider or row["provider"],
                model or row["model"],
                (base_url or row["base_url"]).rstrip("/"),
                encrypt_secret(settings, api_key) if api_key else row["api_key_encrypted"],
                secret_hint(api_key) if api_key else row["api_key_hint"],
                row["temperature"] if temperature is None else temperature,
                row["timeout_seconds"] if timeout_seconds is None else timeout_seconds,
                row["enabled"] if enabled is None else (1 if enabled else 0),
                row["is_active"] if enabled is not False else 0,
                actor_open_id,
                utc_now(),
                profile_id,
            ),
        )
        connection.execute(
            "INSERT INTO llm_audit(profile_id, action, actor_open_id, detail, created_at) "
            "VALUES (?, 'update', ?, ?, ?)",
            (profile_id, actor_open_id, f"更新模型配置 {name or row['name']}", utc_now()),
        )
    profile = get_llm_profile(settings, profile_id)
    assert profile is not None
    return profile


def set_active_llm_profile(
    settings: Settings,
    profile_id: str,
    actor_open_id: str | None,
) -> dict[str, Any]:
    with transaction(settings.db_path) as connection:
        row = connection.execute(
            "SELECT * FROM llm_profiles WHERE id = ?",
            (profile_id,),
        ).fetchone()
        if row is None:
            raise ServiceError("模型配置不存在")
        if not row["enabled"]:
            raise ServiceError("已停用的模型配置不能设为活动")
        connection.execute("UPDATE llm_profiles SET is_active = 0")
        connection.execute(
            "UPDATE llm_profiles SET is_active = 1, updated_at = ? WHERE id = ?",
            (utc_now(), profile_id),
        )
        connection.execute(
            "INSERT INTO llm_audit(profile_id, action, actor_open_id, detail, created_at) "
            "VALUES (?, 'activate', ?, ?, ?)",
            (profile_id, actor_open_id, f"启用模型 {row['name']}", utc_now()),
        )
    profile = get_llm_profile(settings, profile_id)
    assert profile is not None
    return profile


def get_active_llm_profile(settings: Settings) -> dict[str, Any] | None:
    with connect(settings.db_path) as connection:
        row = connection.execute(
            "SELECT * FROM llm_profiles WHERE is_active = 1 AND enabled = 1 LIMIT 1"
        ).fetchone()
    return dict(row) if row else None


def _draft_id() -> str:
    return f"draft_{uuid.uuid4().hex[:16]}"


def _draft_row(row: Any) -> dict[str, Any]:
    draft = dict(row)
    for key, default in (
        ("expected_metrics", {}),
        ("metric_tolerances", {}),
        ("setup_commands", []),
        ("run_command", []),
        ("smoke_command", []),
        ("missing_fields", []),
        ("assumptions", []),
        ("warnings", []),
        ("evidence", {}),
    ):
        draft[key] = json_loads(draft.get(key), default)
    return draft


def expire_repro_drafts(settings: Settings, *, chat_id: str | None = None, sender_open_id: str | None = None) -> None:
    clauses = ["status IN ('COLLECTING', 'READY')", "expires_at <= ?"]
    params: list[Any] = [utc_now()]
    if chat_id is not None:
        clauses.append("chat_id = ?")
        params.append(chat_id)
    if sender_open_id is not None:
        clauses.append("COALESCE(sender_open_id, '') = ?")
        params.append(sender_open_id)
    with transaction(settings.db_path) as connection:
        connection.execute(
            f"UPDATE repro_drafts SET status = 'EXPIRED', updated_at = ? WHERE {' AND '.join(clauses)}",
            (utc_now(), *params),
        )


def get_active_repro_draft(
    settings: Settings,
    chat_id: str,
    sender_open_id: str | None,
) -> dict[str, Any] | None:
    expire_repro_drafts(settings, chat_id=chat_id, sender_open_id=sender_open_id or "")
    with connect(settings.db_path) as connection:
        row = connection.execute(
            """
            SELECT * FROM repro_drafts
            WHERE chat_id = ? AND COALESCE(sender_open_id, '') = ?
              AND status IN ('COLLECTING', 'READY')
            ORDER BY updated_at DESC
            LIMIT 1
            """,
            (chat_id, sender_open_id or ""),
        ).fetchone()
    return _draft_row(row) if row else None


def save_repro_draft(
    settings: Settings,
    *,
    chat_id: str,
    sender_open_id: str | None,
    source_text: str,
    plan: dict[str, Any],
) -> dict[str, Any]:
    now = utc_now()
    expires_at = (
        datetime.now(timezone.utc) + timedelta(hours=24)
    ).isoformat(timespec="seconds")
    active = get_active_repro_draft(settings, chat_id, sender_open_id)
    values = (
        str(plan.get("title") or "自然语言复现任务")[:120],
        str(plan.get("repo_url") or ""),
        plan.get("paper_url"),
        plan.get("commit_sha"),
        json_dumps(plan.get("expected_metrics") or {}),
        json_dumps(plan.get("metric_tolerances") or {}),
        json_dumps(plan.get("setup_commands") or []),
        json_dumps(plan.get("run_command") or []),
        json_dumps(plan.get("smoke_command") or []),
        max(10, min(900, int(plan.get("timeout_seconds") or 900))),
        json_dumps(plan.get("missing_fields") or []),
        json_dumps(plan.get("assumptions") or []),
        json_dumps(plan.get("warnings") or []),
        json_dumps(plan.get("evidence") or {}),
        str(plan.get("status") or "COLLECTING"),
        source_text,
    )
    with transaction(settings.db_path) as connection:
        if active is not None:
            draft_id = active["id"]
            connection.execute(
                """
                UPDATE repro_drafts SET
                    title = ?, repo_url = ?, paper_url = ?, commit_sha = ?,
                    expected_metrics = ?, metric_tolerances = ?,
                    setup_commands = ?, run_command = ?, smoke_command = ?,
                    timeout_seconds = ?, missing_fields = ?, assumptions = ?,
                    warnings = ?, evidence = ?, status = ?, source_text = ?,
                    updated_at = ?, expires_at = ?
                WHERE id = ?
                """,
                (*values, now, expires_at, draft_id),
            )
        else:
            draft_id = _draft_id()
            connection.execute(
                """
                INSERT INTO repro_drafts(
                    id, chat_id, sender_open_id, source_text, title, repo_url,
                    paper_url, commit_sha, expected_metrics, metric_tolerances,
                    setup_commands, run_command, smoke_command, timeout_seconds,
                    missing_fields, assumptions, warnings, evidence, status,
                    task_id, created_at, updated_at, expires_at
                ) VALUES (
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?
                )
                """,
                (
                    draft_id,
                    chat_id,
                    sender_open_id,
                    source_text,
                    values[0],
                    values[1],
                    values[2],
                    values[3],
                    values[4],
                    values[5],
                    values[6],
                    values[7],
                    values[8],
                    values[9],
                    values[10],
                    values[11],
                    values[12],
                    values[13],
                    values[14],
                    now,
                    now,
                    expires_at,
                ),
            )
        row = connection.execute(
            "SELECT * FROM repro_drafts WHERE id = ?",
            (draft_id,),
        ).fetchone()
    return _draft_row(row)


def mark_repro_draft_created(
    settings: Settings,
    draft_id: str,
    task_id: str,
) -> dict[str, Any]:
    with transaction(settings.db_path) as connection:
        row = connection.execute(
            "SELECT * FROM repro_drafts WHERE id = ?",
            (draft_id,),
        ).fetchone()
        if row is None:
            raise ServiceError("任务草案不存在")
        if row["status"] != "READY":
            raise ServiceError("只有信息完整的草案才能确认")
        connection.execute(
            """
            UPDATE repro_drafts
            SET status = 'CREATED', task_id = ?, updated_at = ?
            WHERE id = ? AND status = 'READY'
            """,
            (task_id, utc_now(), draft_id),
        )
        planner_mode = json_loads(row["evidence"], {}).get("planner_mode", "rules")
        connection.execute(
            """
            INSERT INTO task_events(task_id, event_type, message, created_at)
            VALUES (?, 'NATURAL_DRAFT_CONFIRMED', ?, ?)
            """,
            (
                task_id,
                f"自然语言草案 {draft_id} 已确认（规划方式：{planner_mode}）",
                utc_now(),
            ),
        )
        updated = connection.execute(
            "SELECT * FROM repro_drafts WHERE id = ?",
            (draft_id,),
        ).fetchone()
    return _draft_row(updated)


def cancel_active_repro_draft(
    settings: Settings,
    chat_id: str,
    sender_open_id: str | None,
) -> dict[str, Any] | None:
    draft = get_active_repro_draft(settings, chat_id, sender_open_id)
    if draft is None:
        return None
    with transaction(settings.db_path) as connection:
        connection.execute(
            """
            UPDATE repro_drafts SET status = 'CANCELLED', updated_at = ?
            WHERE id = ? AND status IN ('COLLECTING', 'READY')
            """,
            (utc_now(), draft["id"]),
        )
    draft["status"] = "CANCELLED"
    return draft
