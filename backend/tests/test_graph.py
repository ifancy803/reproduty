from __future__ import annotations

from dataclasses import replace

import pytest

from app.db import init_db
from app.graph import ReproGraph
from app.models import TaskCreate
from app.service import (
    confirm_task,
    create_task,
    get_paper_spec,
    get_task,
    save_paper_spec,
)
from app.utils import ensure_directories
from app.worker import ReproWorker


@pytest.mark.parametrize(
    ("fixture_key", "expected_status"),
    [
        ("success", "SUCCEEDED"),
        ("metric-mismatch", "FAILED"),
        ("dependency-failure", "NEEDS_HUMAN"),
        ("timeout", "NEEDS_HUMAN"),
        ("cv-deep-learning", "SUCCEEDED"),
        ("time-series-forecasting", "SUCCEEDED"),
    ],
)
async def test_graph_runs_all_demo_scenarios(
    test_settings, fixture_key: str, expected_status: str
):
    ensure_directories(test_settings.workspace_dir, test_settings.report_dir)
    init_db(test_settings.db_path)
    task = create_task(
        test_settings,
        TaskCreate(title=f"Fixture {fixture_key}", fixture_key=fixture_key),
    )
    graph = ReproGraph(test_settings)
    await graph.setup()
    try:
        await graph.initialize_task(task["id"])
        assert get_task(test_settings, task["id"])["status"] == "DRAFT"
        confirm_task(test_settings, task["id"])
        worker = ReproWorker(test_settings, graph)
        assert await worker.run_once() is True
        final = get_task(test_settings, task["id"])
        assert final["status"] == expected_status
        assert len(final["runs"]) == 1
        assert final["runs"][0]["evidence"]
    finally:
        await graph.close()


async def test_graph_records_paper_consistency_evidence(test_settings):
    ensure_directories(test_settings.workspace_dir, test_settings.report_dir)
    init_db(test_settings.db_path)
    task = create_task(
        test_settings,
        TaskCreate(title="Consistency fixture", fixture_key="success"),
    )
    save_paper_spec(
        test_settings,
        task["id"],
        paper_url="",
        paper_title="Demo",
        source_kind="text",
        source_text="accuracy 0.93",
        spec={
            "title": "Demo",
            "requirements": [
                {
                    "id": "req-01",
                    "kind": "METHOD",
                    "claim": "存在训练入口",
                    "section": "",
                    "status": "unverified",
                    "notes": "",
                },
                {
                    "id": "req-02",
                    "kind": "METRIC",
                    "claim": "输出 accuracy 指标",
                    "section": "",
                    "status": "unverified",
                    "notes": "",
                },
            ],
            "metrics": [{"name": "accuracy", "value": 0.93, "tolerance": 0.01, "notes": ""}],
        },
        generated_by="fallback",
    )
    graph = ReproGraph(test_settings)
    await graph.setup()
    try:
        await graph.initialize_task(task["id"])
        confirm_task(test_settings, task["id"])
        worker = ReproWorker(test_settings, graph)
        assert await worker.run_once() is True
        detail = get_task(test_settings, task["id"])
        assert any(item["kind"] == "CONSISTENCY_CHECK" for item in detail["runs"][0]["evidence"])
        updated = get_paper_spec(test_settings, task["id"])
        assert updated is not None
        statuses = {item["id"]: item["status"] for item in updated["spec"]["requirements"]}
        assert statuses["req-02"] == "verified"
    finally:
        await graph.close()


async def test_graph_repairs_dependency_failure_within_budget(test_settings):
    ensure_directories(test_settings.workspace_dir, test_settings.report_dir)
    settings = replace(
        test_settings,
        repair_enabled=True,
        repair_max_attempts=1,
    )
    init_db(settings.db_path)
    task = create_task(
        settings,
        TaskCreate(title="Dependency repair", fixture_key="dependency-failure"),
    )
    graph = ReproGraph(settings)
    await graph.setup()
    try:
        await graph.initialize_task(task["id"])
        confirm_task(settings, task["id"])
        worker = ReproWorker(settings, graph)
        assert await worker.run_once() is True
        detail = get_task(settings, task["id"])
        assert detail["status"] == "NEEDS_HUMAN"
        assert any(event["event_type"] == "REPAIR_ATTEMPT" for event in detail["events"])
        assert any(item["kind"] == "REPAIR_PLAN" for item in detail["runs"][0]["evidence"])
    finally:
        await graph.close()
