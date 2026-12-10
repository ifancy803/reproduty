from __future__ import annotations

from typing import Any, Literal

from .config import Settings


Role = Literal["admin", "member"]


def is_admin_open_id(settings: Settings, open_id: str | None) -> bool:
    if settings.auth_mode in {"disabled", "token"}:
        return True
    return bool(open_id and open_id in settings.admin_open_ids)


def role_for_open_id(settings: Settings, open_id: str | None) -> Role:
    return "admin" if is_admin_open_id(settings, open_id) else "member"


def can_view_task(task: dict[str, Any], open_id: str | None, *, admin: bool) -> bool:
    if admin:
        return True
    owner = str(task.get("created_by_open_id") or "")
    return bool(open_id and owner and owner == open_id)
