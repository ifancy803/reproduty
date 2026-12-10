from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from app.config import settings


@pytest.fixture
def test_settings(tmp_path: Path):
    data_dir = tmp_path / "data"
    return replace(
        settings,
        data_dir=data_dir,
        workspace_dir=data_dir / "workspaces",
        report_dir=data_dir / "reports",
        db_path=data_dir / "reproduty.db",
        graph_db_path=data_dir / "langgraph.db",
        public_base_url="https://reproduty.example",
        worker_enabled=False,
        feishu_bridge_enabled=False,
        deepseek_api_key="",
    )
