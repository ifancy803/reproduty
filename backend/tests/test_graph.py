from __future__ import annotations

import pytest

from app.db import init_db
from app.graph import ReproGraph
from app.models import TaskCreate
from app.service import confirm_task, create_task, get_task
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
