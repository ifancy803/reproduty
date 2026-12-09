from __future__ import annotations

import math

import pytest
from pydantic import ValidationError

from app.models import TaskCreate


def _external_payload(**overrides):
    payload = {
        "title": "External reproduction",
        "repo_url": "https://github.com/example/repository",
        "expected_metrics": {"accuracy": 0.9},
        "metric_tolerances": {"accuracy": 0.01},
        "run_command": ["{python}", "main.py"],
    }
    payload.update(overrides)
    return payload


def test_accepts_valid_external_task():
    task = TaskCreate(**_external_payload())
    assert task.repo_url == "https://github.com/example/repository"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("repo_url", "http://github.com/example/repository"),
        ("repo_url", "https://user:secret@github.com/example/repository"),
        ("expected_metrics", {"": 0.9}),
        ("expected_metrics", {"bad\nname": 0.9}),
        ("metric_tolerances", {}),
        ("metric_tolerances", {"accuracy": -0.01}),
        ("run_command", ["{python}", " "]),
        ("run_command", ["{python}", "bad\x00argument"]),
    ],
)
def test_rejects_unsafe_external_task(field, value):
    with pytest.raises(ValidationError):
        TaskCreate(**_external_payload(**{field: value}))


def test_rejects_tolerance_without_metric():
    with pytest.raises(ValidationError):
        TaskCreate(
            **_external_payload(
                metric_tolerances={"accuracy": 0.01, "unused": 0.2}
            )
        )


def test_rejects_non_finite_values():
    with pytest.raises(ValidationError):
        TaskCreate(**_external_payload(expected_metrics={"accuracy": math.nan}))
    with pytest.raises(ValidationError):
        TaskCreate(**_external_payload(metric_tolerances={"accuracy": math.inf}))


def test_fixture_task_can_use_builtin_contract():
    task = TaskCreate(title="Fixture task", fixture_key="success")
    assert task.run_command == ["{python}", "main.py"]
    assert task.expected_metrics == {}
