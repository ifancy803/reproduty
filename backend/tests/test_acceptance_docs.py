from __future__ import annotations

from dataclasses import replace

import pytest

from app.acceptance_docs import (
    AcceptanceDocumentService,
    acceptance_doc_title,
    render_acceptance_markdown,
)
from app.db import init_db
from app.models import TaskCreate
from app.service import confirm_task, create_task, get_task, set_task_status
from app.state import TaskStatus


def _completed_task(settings, *, name="纪易"):
    init_db(settings.db_path)
    task = create_task(
        settings,
        TaskCreate(
            title="验证验收文档",
            fixture_key="success",
            created_by_open_id="ou_demo",
            created_by_name=name,
        ),
    )
    confirm_task(settings, task["id"])
    for status in (
        TaskStatus.PREPARING,
        TaskStatus.RUNNING,
        TaskStatus.EVALUATING,
        TaskStatus.SUCCEEDED,
    ):
        set_task_status(settings, task["id"], status, status.value)
    return get_task(settings, task["id"])


def test_acceptance_document_has_uniform_title_and_creator(test_settings):
    task = _completed_task(test_settings)
    task["runs"] = [
        {
            "attempt": 1,
            "exit_code": 0,
            "duration_seconds": 1.5,
            "failure_category": None,
            "diagnosis": {"summary": "ok", "confidence": 0.99, "mode": "test"},
            "environment_snapshot": {
                "python": r"F:\private\.venv\Scripts\python.exe",
                "workspace": r"F:\private\data\workspaces\rt_demo\run_demo",
            },
            "metrics": [
                {
                    "name": "accuracy",
                    "observed_value": 0.934,
                    "expected_value": 0.93,
                    "tolerance": 0.01,
                    "passed": 1,
                }
            ],
            "evidence": [
                {
                    "kind": "RUN_LOG",
                    "content": (
                        r'File "F:\private\data\workspaces\rt_demo\run_demo'
                        r'\repository\main.py", line 1'
                    ),
                }
            ],
        }
    ]
    task["events"].append(
        {
            "created_at": "2026-12-11T01:00:00+08:00",
            "message": "执行完成",
            "from_status": "EVALUATING",
            "to_status": "SUCCEEDED",
        }
    )
    title = acceptance_doc_title(task)
    content = render_acceptance_markdown(test_settings, task)

    assert title.startswith("[ReproDuty][")
    assert task["id"].replace("rt_", "")[-8:] in title
    assert "## 1. 文档信息" in content
    assert "## 3. 验收指标" in content
    assert "发起人 | 纪易" in content
    assert "`ou_demo`" in content
    assert "任务控制台" in content
    assert "data\\workspaces" not in content
    assert "F:\\private" not in content
    assert '"python": "python.exe"' in content


@pytest.mark.asyncio
async def test_acceptance_document_creates_and_shares_once(test_settings):
    settings = replace(
        test_settings,
        acceptance_doc_enabled=True,
        acceptance_doc_folder_token="folder-token",
        acceptance_doc_folder_url="https://example.feishu.cn/drive/folder/folder-token",
    )
    task = _completed_task(settings)

    class FakeService(AcceptanceDocumentService):
        def __init__(self):
            super().__init__(settings)
            self.calls = []
            self.draft = ""

        async def _run_cli(self, args, *, cwd=None):
            self.calls.append(args)
            if args[:2] == ["contact", "+get-user"]:
                return {"ok": True, "data": {"user": {"name": "纪易"}}}
            if args == ["whoami"]:
                return {"onBehalfOf": {"openId": "ou_service"}}
            if args[:2] == ["docs", "+create"]:
                assert "--parent-token" in args
                assert args[args.index("--parent-token") + 1] == "folder-token"
                self.draft = (cwd / "acceptance.md").read_text(encoding="utf-8")
                return {
                    "ok": True,
                    "data": {
                        "document": {
                            "document_id": "docx_demo",
                            "url": "https://example.feishu.cn/docx/docx_demo",
                        }
                    },
                }
            if args[:2] == ["docs", "+update"]:
                self.draft = (cwd / "acceptance.md").read_text(encoding="utf-8")
                return {"ok": True, "data": {"document": {"revision_id": 2}}}
            if args[:2] == ["drive", "+member-add"]:
                assert "ou_demo" in args
                return {"ok": True}
            if args[:2] == ["drive", "+update-title"]:
                assert args[args.index("--title") + 1].startswith("[ReproDuty]")
                return {"ok": True}
            raise AssertionError(args)

    service = FakeService()
    result = await service.ensure(task["id"])
    unchanged = await service.ensure(task["id"])
    again = await service.ensure(task["id"], force=True)

    assert result["acceptance_doc_status"] == "CREATED"
    assert result["acceptance_doc_url"] == "https://example.feishu.cn/docx/docx_demo"
    assert result["acceptance_doc_error"] is None
    assert unchanged["acceptance_doc_url"] == result["acceptance_doc_url"]
    assert again["acceptance_doc_url"] == result["acceptance_doc_url"]
    assert sum(call[:2] == ["docs", "+create"] for call in service.calls) == 1
    assert sum(call[:2] == ["docs", "+update"] for call in service.calls) == 1
    assert "验证验收文档" in service.draft
    assert "纪易" in service.draft


@pytest.mark.asyncio
async def test_acceptance_document_failure_does_not_change_task_result(test_settings):
    settings = replace(
        test_settings,
        acceptance_doc_enabled=True,
        acceptance_doc_folder_token="folder-token",
    )
    task = _completed_task(settings)

    class FailingService(AcceptanceDocumentService):
        async def _run_cli(self, args, *, cwd=None):
            if args[:2] == ["docs", "+create"]:
                raise RuntimeError("drive unavailable")
            return {"ok": True}

    result = await FailingService(settings).ensure(task["id"])

    assert result["status"] == "SUCCEEDED"
    assert result["acceptance_doc_status"] == "FAILED"
    assert "drive unavailable" in result["acceptance_doc_error"]


@pytest.mark.asyncio
async def test_acceptance_document_skips_share_for_service_account_owner(test_settings):
    settings = replace(
        test_settings,
        acceptance_doc_enabled=True,
        acceptance_doc_folder_token="folder-token",
    )
    task = _completed_task(settings)

    class SameUserService(AcceptanceDocumentService):
        def __init__(self):
            super().__init__(settings)
            self.drive_calls = 0

        async def _lookup_user_name(self, open_id):
            return "纪易"

        async def _create_document(self, task):
            return {
                "document_id": "docx_same",
                "url": "https://example.feishu.cn/docx/docx_same",
            }

        async def _whoami_open_id(self):
            return "ou_demo"

        async def _share_document(self, url, open_id):
            self.drive_calls += 1
            return await super()._share_document(url, open_id)

    service = SameUserService()
    result = await service.ensure(task["id"])

    assert result["acceptance_doc_status"] == "CREATED"
    assert service.drive_calls == 1
