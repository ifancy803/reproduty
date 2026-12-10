from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    fixture_key TEXT,
    repo_url TEXT NOT NULL,
    paper_url TEXT,
    commit_sha TEXT,
    expected_metrics TEXT NOT NULL,
    metric_tolerances TEXT NOT NULL,
    setup_commands TEXT NOT NULL,
    run_command TEXT NOT NULL,
    smoke_command TEXT NOT NULL,
    timeout_seconds INTEGER NOT NULL,
    status TEXT NOT NULL,
    status_detail TEXT,
    created_by_open_id TEXT,
    created_by_name TEXT,
    feishu_chat_id TEXT,
    feishu_message_id TEXT,
    acceptance_doc_token TEXT,
    acceptance_doc_url TEXT,
    acceptance_doc_status TEXT NOT NULL DEFAULT 'DISABLED',
    acceptance_doc_error TEXT,
    acceptance_doc_created_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    attempt INTEGER NOT NULL,
    state TEXT NOT NULL,
    workspace_path TEXT,
    environment_snapshot TEXT,
    started_at TEXT,
    finished_at TEXT,
    exit_code INTEGER,
    duration_seconds REAL,
    failure_category TEXT,
    diagnosis_json TEXT,
    confidence REAL
);

CREATE TABLE IF NOT EXISTS evidence (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    locator TEXT,
    content TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS metric_observations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    observed_value REAL,
    expected_value REAL,
    tolerance REAL,
    passed INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS escalations (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    run_id TEXT,
    assignee_open_id TEXT,
    reason TEXT NOT NULL,
    resolution TEXT,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    resolved_at TEXT
);

CREATE TABLE IF NOT EXISTS task_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    event_type TEXT NOT NULL,
    from_status TEXT,
    to_status TEXT,
    message TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS feishu_messages (
    message_id TEXT PRIMARY KEY,
    processed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS notice_state (
    notice_key TEXT PRIMARY KEY,
    sent_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS paper_specs (
    task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
    paper_url TEXT NOT NULL,
    paper_title TEXT NOT NULL,
    source_kind TEXT NOT NULL,
    source_text TEXT NOT NULL,
    spec_json TEXT NOT NULL,
    generated_by TEXT NOT NULL,
    generated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS llm_profiles (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    base_url TEXT NOT NULL,
    api_key_encrypted TEXT NOT NULL,
    api_key_hint TEXT NOT NULL,
    temperature REAL NOT NULL,
    timeout_seconds INTEGER NOT NULL,
    enabled INTEGER NOT NULL,
    is_active INTEGER NOT NULL,
    updated_by_open_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS llm_audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    profile_id TEXT,
    action TEXT NOT NULL,
    actor_open_id TEXT,
    detail TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS repro_drafts (
    id TEXT PRIMARY KEY,
    chat_id TEXT NOT NULL,
    sender_open_id TEXT,
    source_text TEXT NOT NULL,
    title TEXT NOT NULL,
    repo_url TEXT NOT NULL,
    paper_url TEXT,
    commit_sha TEXT,
    expected_metrics TEXT NOT NULL,
    metric_tolerances TEXT NOT NULL,
    setup_commands TEXT NOT NULL,
    run_command TEXT NOT NULL,
    smoke_command TEXT NOT NULL,
    timeout_seconds INTEGER NOT NULL,
    missing_fields TEXT NOT NULL,
    assumptions TEXT NOT NULL,
    warnings TEXT NOT NULL,
    evidence TEXT NOT NULL,
    status TEXT NOT NULL,
    task_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_tasks_status_updated
ON tasks(status, updated_at);

CREATE INDEX IF NOT EXISTS idx_runs_task_attempt
ON runs(task_id, attempt);

CREATE INDEX IF NOT EXISTS idx_events_task_created
ON task_events(task_id, created_at);

CREATE INDEX IF NOT EXISTS idx_repro_drafts_owner_updated
ON repro_drafts(chat_id, sender_open_id, updated_at);

CREATE UNIQUE INDEX IF NOT EXISTS idx_repro_drafts_one_active
ON repro_drafts(chat_id, sender_open_id)
WHERE status IN ('COLLECTING', 'READY');
"""


def connect(db_path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(db_path, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA journal_mode = WAL")
    return connection


def init_db(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with connect(db_path) as connection:
        connection.executescript(SCHEMA)
        columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(tasks)").fetchall()
        }
        migrations = {
            "smoke_command": "TEXT NOT NULL DEFAULT '[]'",
            "created_by_name": "TEXT",
            "acceptance_doc_token": "TEXT",
            "acceptance_doc_url": "TEXT",
            "acceptance_doc_status": "TEXT NOT NULL DEFAULT 'DISABLED'",
            "acceptance_doc_error": "TEXT",
            "acceptance_doc_created_at": "TEXT",
        }
        for name, definition in migrations.items():
            if name not in columns:
                connection.execute(
                    f"ALTER TABLE tasks ADD COLUMN {name} {definition}"
                )
        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_tasks_acceptance_doc_status
            ON tasks(acceptance_doc_status, updated_at)
            """
        )


@contextmanager
def transaction(db_path: Path) -> Iterator[sqlite3.Connection]:
    connection = connect(db_path)
    try:
        connection.execute("BEGIN IMMEDIATE")
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()
