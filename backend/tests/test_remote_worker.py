from __future__ import annotations

import json

from app.db import init_db
from app.models import ActionNote, TaskCreate
from app.service import (
    claim_next_task,
    complete_delegated_run,
    confirm_task,
    create_task,
    get_run_context,
    update_delegated_stage,
)
from app.state import TaskStatus


def test_remote_worker_claim_stage_complete(test_settings):
    init_db(test_settings.db_path)
    test_settings.report_dir.mkdir(parents=True, exist_ok=True)
    task = create_task(
        test_settings,
        TaskCreate(
            title="Remote worker task",
            repo_url="https://github.com/example/repository",
            expected_metrics={"accuracy": 0.9},
            metric_tolerances={"accuracy": 0.01},
            run_command=["{python}", "main.py"],
            timeout_seconds=30,
        ),
    )
    confirm_task(test_settings, task["id"])
    claimed = claim_next_task(test_settings)
    assert claimed is not None
    claimed_task, run_id = claimed
    assert claimed_task["status"] == "PREPARING"

    running = update_delegated_stage(
        test_settings,
        run_id,
        TaskStatus.RUNNING,
        "部署端 Worker 开始执行",
        "本地测试",
    )
    assert running["status"] == "RUNNING"
    details, run = get_run_context(test_settings, run_id)
    assert details["id"] == task["id"]
    assert run["attempt"] == 1

    final = complete_delegated_run(
        test_settings,
        run_id,
        target=TaskStatus.SUCCEEDED,
        exit_code=0,
        duration_seconds=1.5,
        failure_category=None,
        diagnosis={
            "category": "NONE",
            "confidence": 0.99,
            "summary": "远程执行成功",
            "suggestions": [],
            "mode": "test",
        },
        confidence=0.99,
        environment_snapshot={"worker_id": "test-worker"},
        evidence=[{"kind": "RUN_LOG", "content": "accuracy=0.9", "locator": None}],
        observations=[
            {
                "name": "accuracy",
                "observed_value": 0.9,
                "expected_value": 0.9,
                "tolerance": 0.01,
                "passed": True,
            }
        ],
        commit_sha="a" * 40,
        output="accuracy=0.9",
    )
    assert final["status"] == "SUCCEEDED"
    snapshot = json.loads(final["runs"][0]["environment_snapshot"])
    assert snapshot["worker_id"] == "test-worker"
    assert (test_settings.report_dir / f"{task['id']}.md").is_file()


def test_cancelled_remote_task_ignores_completion(test_settings):
    init_db(test_settings.db_path)
    task = create_task(
        test_settings,
        TaskCreate(
            title="Cancelled worker task",
            repo_url="https://github.com/example/repository",
            expected_metrics={"accuracy": 0.9},
            metric_tolerances={"accuracy": 0.01},
            run_command=["{python}", "main.py"],
            timeout_seconds=30,
        ),
    )
    confirm_task(test_settings, task["id"])
    claimed = claim_next_task(test_settings)
    assert claimed is not None
    run_id = claimed[1]
    from app.service import cancel_task

    cancel_task(test_settings, task["id"], ActionNote(note="取消"))
    final = complete_delegated_run(
        test_settings,
        run_id,
        target=TaskStatus.SUCCEEDED,
        exit_code=0,
        duration_seconds=1,
        failure_category=None,
        diagnosis={"category": "NONE", "confidence": 1},
        confidence=1,
        environment_snapshot={},
        evidence=[],
        observations=[],
        commit_sha=None,
        output="accuracy=0.9",
    )
    assert final["status"] == "CANCELLED"
