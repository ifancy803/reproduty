from __future__ import annotations

from enum import Enum


class TaskStatus(str, Enum):
    DRAFT = "DRAFT"
    QUEUED = "QUEUED"
    PREPARING = "PREPARING"
    RUNNING = "RUNNING"
    EVALUATING = "EVALUATING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    NEEDS_HUMAN = "NEEDS_HUMAN"
    CANCELLED = "CANCELLED"


ALLOWED_TRANSITIONS: dict[TaskStatus, set[TaskStatus]] = {
    TaskStatus.DRAFT: {TaskStatus.QUEUED, TaskStatus.CANCELLED},
    TaskStatus.QUEUED: {
        TaskStatus.PREPARING,
        TaskStatus.FAILED,
        TaskStatus.NEEDS_HUMAN,
        TaskStatus.CANCELLED,
    },
    TaskStatus.PREPARING: {
        TaskStatus.RUNNING,
        TaskStatus.FAILED,
        TaskStatus.NEEDS_HUMAN,
        TaskStatus.CANCELLED,
    },
    TaskStatus.RUNNING: {
        TaskStatus.EVALUATING,
        TaskStatus.FAILED,
        TaskStatus.NEEDS_HUMAN,
        TaskStatus.CANCELLED,
    },
    TaskStatus.EVALUATING: {
        TaskStatus.SUCCEEDED,
        TaskStatus.FAILED,
        TaskStatus.NEEDS_HUMAN,
        TaskStatus.CANCELLED,
        TaskStatus.RUNNING,
    },
    TaskStatus.SUCCEEDED: set(),
    TaskStatus.FAILED: {TaskStatus.QUEUED, TaskStatus.NEEDS_HUMAN},
    TaskStatus.NEEDS_HUMAN: {TaskStatus.QUEUED, TaskStatus.CANCELLED},
    TaskStatus.CANCELLED: set(),
}


def can_transition(current: str, target: str) -> bool:
    try:
        return TaskStatus(target) in ALLOWED_TRANSITIONS[TaskStatus(current)]
    except (ValueError, KeyError):
        return False
