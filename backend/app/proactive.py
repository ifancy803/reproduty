from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from .config import Settings
from .db import connect, transaction
from .feishu import LarkCli
from .feishu_cards import guide_card_json
from .utils import utc_now


GUIDE_NOTICE_KEY = "startup_guide"


def guide_is_due(settings: Settings) -> bool:
    if not settings.proactive_guide_enabled or not settings.guide_user_open_id:
        return False
    with connect(settings.db_path) as connection:
        row = connection.execute(
            "SELECT sent_at FROM notice_state WHERE notice_key = ?", (GUIDE_NOTICE_KEY,)
        ).fetchone()
    if row is None:
        return True
    try:
        sent_at = datetime.fromisoformat(row["sent_at"])
    except ValueError:
        return True
    if sent_at.tzinfo is None:
        sent_at = sent_at.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) - sent_at >= timedelta(
        hours=settings.guide_min_interval_hours
    )


def record_guide_sent(settings: Settings) -> None:
    with transaction(settings.db_path) as connection:
        connection.execute(
            """
            INSERT INTO notice_state(notice_key, sent_at) VALUES (?, ?)
            ON CONFLICT(notice_key) DO UPDATE SET sent_at = excluded.sent_at
            """,
            (GUIDE_NOTICE_KEY, utc_now()),
        )


async def send_startup_guide_if_due(settings: Settings) -> dict[str, Any] | None:
    if not guide_is_due(settings):
        return None
    result = await LarkCli(settings.lark_cli).send_card_to_user(
        settings.guide_user_open_id,
        guide_card_json(settings),
        f"startup-guide-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M')}",
    )
    record_guide_sent(settings)
    return result
