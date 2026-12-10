from __future__ import annotations

import pytest

from app.db import init_db
from app.feishu import LarkCli, handle_feishu_message
from app.models import FeishuInbound
from app.natural import parse_explicit_fields, plan_task_description
from app.service import (
    cancel_active_repro_draft,
    get_active_repro_draft,
    list_tasks,
    save_repro_draft,
)


def test_parse_explicit_metric_command_and_tolerance():
    parsed = parse_explicit_fields(
        "复现 https://github.com/demo/project，accuracy 93.4%，容差 0.01，"
        "命令改为 python train.py --epochs 2，超时 600"
    )
    assert parsed["repo_url"] == "https://github.com/demo/project"
    assert parsed["expected_metrics"]["accuracy"] == pytest.approx(0.934)
    assert parsed["metric_tolerances"]["accuracy"] == pytest.approx(0.01)
    assert parsed["run_command"] == ["{python}", "train.py", "--epochs", "2"]
    assert parsed["timeout_seconds"] == 600


@pytest.mark.asyncio
async def test_plan_uses_read_only_repository_context(test_settings, monkeypatch):
    async def fake_context(url):
        return {
            "files": {
                "train.py": "print('accuracy=0.93')",
                "requirements.txt": "numpy",
            },
            "warnings": [],
        }

    monkeypatch.setattr("app.natural.load_repository_context", fake_context)
    plan = await plan_task_description(
        test_settings,
        "复刻 https://github.com/demo/project，accuracy 0.93",
    )
    assert plan["status"] == "READY"
    assert plan["run_command"] == ["{python}", "train.py"]
    assert plan["setup_commands"] == [
        ["{python}", "-m", "pip", "install", "-r", "requirements.txt"]
    ]
    assert plan["evidence"]["repository_files"] == ["requirements.txt", "train.py"]


@pytest.mark.asyncio
async def test_plan_never_overwrites_user_command(test_settings, monkeypatch):
    async def fake_context(url):
        return {"files": {"train.py": "", "main.py": ""}, "warnings": []}

    monkeypatch.setattr("app.natural.load_repository_context", fake_context)
    plan = await plan_task_description(
        test_settings,
        "复刻 https://github.com/demo/project accuracy:0.9 "
        "cmd={python} main.py --smoke timeout=120",
    )
    assert plan["run_command"] == ["{python}", "main.py", "--smoke"]
    assert plan["timeout_seconds"] == 120
    assert "run_command" in plan["evidence"]["user_fields"]


@pytest.mark.asyncio
async def test_incomplete_plan_does_not_become_ready(test_settings):
    plan = await plan_task_description(test_settings, "帮我复现一个项目，accuracy 0.9")
    assert plan["status"] == "COLLECTING"
    assert "repo_url" in plan["missing_fields"]
    assert "run_command" in plan["missing_fields"]


def test_draft_scope_and_cancel(test_settings):
    init_db(test_settings.db_path)
    plan = {
        "title": "复现 demo/project",
        "repo_url": "https://github.com/demo/project",
        "expected_metrics": {"accuracy": 0.9},
        "metric_tolerances": {"accuracy": 0.01},
        "run_command": ["{python}", "main.py"],
        "setup_commands": [],
        "smoke_command": [],
        "timeout_seconds": 120,
        "missing_fields": [],
        "assumptions": [],
        "warnings": [],
        "evidence": {"user_fields": ["repo_url", "expected_metrics"]},
        "status": "READY",
    }
    first = save_repro_draft(
        test_settings,
        chat_id="oc_one",
        sender_open_id="ou_one",
        source_text="first",
        plan=plan,
    )
    assert get_active_repro_draft(test_settings, "oc_one", "ou_one")["id"] == first["id"]
    assert get_active_repro_draft(test_settings, "oc_one", "ou_two") is None
    assert get_active_repro_draft(test_settings, "oc_two", "ou_one") is None
    cancelled = cancel_active_repro_draft(test_settings, "oc_one", "ou_one")
    assert cancelled["status"] == "CANCELLED"
    assert get_active_repro_draft(test_settings, "oc_one", "ou_one") is None


@pytest.mark.asyncio
async def test_feishu_natural_draft_and_confirmation(test_settings, monkeypatch):
    init_db(test_settings.db_path)
    sent = []

    async def fake_send_card(self, chat_id, card_json, idempotency_key):
        sent.append(("card", chat_id, card_json, idempotency_key))
        return {"ok": True}

    async def fake_send_markdown(self, chat_id, markdown, idempotency_key):
        sent.append(("markdown", chat_id, markdown, idempotency_key))
        return {"ok": True}

    monkeypatch.setattr(LarkCli, "send_card", fake_send_card)
    monkeypatch.setattr(LarkCli, "send_markdown", fake_send_markdown)

    async def fake_planner(settings, text, previous):
        return {
            "title": "复现 demo/project",
            "repo_url": "https://github.com/demo/project",
            "paper_url": None,
            "commit_sha": None,
            "expected_metrics": {"accuracy": 0.93},
            "metric_tolerances": {"accuracy": 0.01},
            "setup_commands": [],
            "run_command": ["{python}", "main.py"],
            "smoke_command": [],
            "timeout_seconds": 120,
            "missing_fields": [],
            "assumptions": ["入口来自 README"],
            "warnings": [],
            "evidence": {"planner_mode": "rules", "user_fields": ["repo_url"]},
            "status": "READY",
        }

    inbound = FeishuInbound(
        text="复现 https://github.com/demo/project",
        chat_id="oc_demo",
        message_id="om_draft",
        sender_open_id="ou_demo",
    )
    await handle_feishu_message(test_settings, inbound, planner=fake_planner)
    assert sent[-1][0] == "card"
    assert "复现任务草案" in sent[-1][2]

    await handle_feishu_message(
        test_settings,
        FeishuInbound(
            text="确认",
            chat_id="oc_demo",
            message_id="om_confirm",
            sender_open_id="ou_demo",
        ),
        planner=fake_planner,
    )
    tasks = list_tasks(test_settings)
    assert len(tasks) == 1
    assert tasks[0]["status"] == "QUEUED"
    assert "复现任务已受理" in sent[-1][2]
