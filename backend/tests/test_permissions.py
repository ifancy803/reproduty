from dataclasses import replace

import pytest

from app.db import init_db
from app.feishu import parse_repro_command
from app.models import TaskCreate
from app.permissions import can_view_task, role_for_open_id
from app.service import create_task, list_tasks, overview


def test_repro_command_parses_metrics_command_and_timeout():
    spec, error = parse_repro_command(
        '/repro https://github.com/octocat/Hello-World '
        'metrics=accuracy:0.95,loss:0.2 '
        'tol=accuracy:0.01,loss:0.02 '
        'cmd={python} -c "print(\'accuracy=0.95\')" timeout=300'
    )
    assert error is None
    assert spec is not None
    assert spec["expected_metrics"] == {"accuracy": 0.95, "loss": 0.2}
    assert spec["metric_tolerances"] == {"accuracy": 0.01, "loss": 0.02}
    assert spec["timeout_seconds"] == 300
    assert spec["run_command"][0] == "{python}"


def test_repro_command_uses_two_percent_default_tolerance():
    spec, error = parse_repro_command(
        "/repro https://gitee.com/oschina/git-osc metrics=accuracy:0.9 "
        'cmd={python} -c "print(\'accuracy=0.9\')"'
    )
    assert error is None
    assert spec is not None
    assert spec["metric_tolerances"]["accuracy"] == pytest.approx(0.018)


def test_repro_command_rejects_missing_metrics():
    spec, error = parse_repro_command(
        '/repro https://github.com/octocat/Hello-World cmd={python} main.py'
    )
    assert spec is None
    assert error is not None
    assert "metrics=" in error


def test_roles_and_chat_scoped_task_queries(test_settings):
    settings = replace(
        test_settings,
        auth_mode="feishu",
        admin_open_ids=("ou_admin",),
    )
    init_db(settings.db_path)
    first = create_task(
        settings,
        TaskCreate(
            title="first member task",
            fixture_key="success",
            created_by_open_id="ou_member",
            feishu_chat_id="oc_a",
        ),
    )
    create_task(
        settings,
        TaskCreate(
            title="other chat task",
            fixture_key="success",
            created_by_open_id="ou_other",
            feishu_chat_id="oc_b",
        ),
    )

    assert role_for_open_id(settings, "ou_admin") == "admin"
    assert role_for_open_id(settings, "ou_member") == "member"
    assert can_view_task(first, "ou_member", admin=False)
    assert not can_view_task(first, "ou_other", admin=False)
    assert can_view_task(first, "ou_admin", admin=True)

    chat_tasks = list_tasks(settings, chat_id="oc_a")
    own_chat_tasks = list_tasks(
        settings,
        chat_id="oc_a",
        created_by_open_id="ou_member",
    )
    assert [task["id"] for task in chat_tasks] == [first["id"]]
    assert [task["id"] for task in own_chat_tasks] == [first["id"]]
    assert overview(settings, chat_id="oc_a")["total"] == 1
    assert overview(
        settings,
        chat_id="oc_a",
        created_by_open_id="ou_other",
    )["total"] == 0
