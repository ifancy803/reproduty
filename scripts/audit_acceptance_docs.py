from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = PROJECT_ROOT / "backend"
load_dotenv(PROJECT_ROOT / ".env.production", override=False)
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.acceptance_docs import TERMINAL_STATUSES  # noqa: E402
from app.config import settings  # noqa: E402
from app.db import init_db  # noqa: E402
from app.service import list_tasks  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="检查 ReproDuty 验收文档归档完整性")
    parser.add_argument("--limit", type=int, default=500)
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args()

    init_db(settings.db_path)
    terminal = [
        task
        for task in list_tasks(settings, args.limit)
        if task["status"] in TERMINAL_STATUSES
    ]
    rows = [
        {
            "task_id": task["id"],
            "status": task["status"],
            "creator": task.get("created_by_name"),
            "creator_open_id": task.get("created_by_open_id"),
            "document_status": task.get("acceptance_doc_status"),
            "document_url": task.get("acceptance_doc_url"),
            "error": task.get("acceptance_doc_error"),
        }
        for task in terminal
    ]
    summary = {
        "terminal": len(rows),
        "created": sum(row["document_status"] == "CREATED" for row in rows),
        "failed": sum(row["document_status"] == "FAILED" for row in rows),
        "missing_names": sum(not row["creator"] for row in rows),
        "missing_urls": sum(not row["document_url"] for row in rows),
        "rows": rows,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if args.strict and (
        summary["failed"] or summary["missing_names"] or summary["missing_urls"]
    ):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
