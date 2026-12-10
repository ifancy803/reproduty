from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = PROJECT_ROOT / "backend"
load_dotenv(PROJECT_ROOT / ".env.production", override=False)
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.acceptance_docs import AcceptanceDocumentService, TERMINAL_STATUSES  # noqa: E402
from app.config import settings  # noqa: E402
from app.db import init_db  # noqa: E402
from app.service import get_task, list_tasks  # noqa: E402


async def main() -> int:
    parser = argparse.ArgumentParser(
        description="为已进入终态的 ReproDuty 任务补生成飞书验收文档"
    )
    parser.add_argument("--task-id", action="append", default=[], help="只处理指定任务")
    parser.add_argument("--limit", type=int, default=500)
    parser.add_argument("--force", action="store_true", help="强制重新生成已有文档")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    init_db(settings.db_path)
    if not settings.acceptance_doc_enabled:
        print("验收文档功能未启用：REPRODUTY_ACCEPTANCE_DOC_ENABLED=false")
        return 2
    if not settings.acceptance_doc_folder_token:
        print("缺少 REPRODUTY_ACCEPTANCE_DOC_FOLDER_TOKEN")
        return 2

    task_ids = args.task_id or [item["id"] for item in list_tasks(settings, args.limit)]
    service = AcceptanceDocumentService(settings)
    failed = 0
    created = 0
    skipped = 0
    for task_id in task_ids:
        task = get_task(settings, task_id)
        if task["status"] not in TERMINAL_STATUSES:
            skipped += 1
            continue
        if args.dry_run:
            print(
                json.dumps(
                    {
                        "task_id": task_id,
                        "title": task["title"],
                        "status": task["status"],
                        "current_doc_status": task.get("acceptance_doc_status"),
                    },
                    ensure_ascii=False,
                )
            )
            continue
        result = await service.ensure(task_id, force=args.force)
        payload = {
            "task_id": task_id,
            "status": result["status"],
            "acceptance_doc_status": result.get("acceptance_doc_status"),
            "acceptance_doc_url": result.get("acceptance_doc_url"),
            "error": result.get("acceptance_doc_error"),
        }
        print(json.dumps(payload, ensure_ascii=False))
        if result.get("acceptance_doc_status") == "CREATED":
            created += 1
        elif result.get("acceptance_doc_status") == "FAILED":
            failed += 1
    print(
        json.dumps(
            {"created": created, "failed": failed, "skipped": skipped},
            ensure_ascii=False,
        )
    )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
