from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from app.isolation import build_docker_run_command, validate_runner_configuration


def test_validate_runner_configuration(test_settings):
    validate_runner_configuration(test_settings)
    with pytest.raises(Exception, match="local 或 docker"):
        validate_runner_configuration(replace(test_settings, runner_mode="kubernetes"))
    with pytest.raises(Exception, match="不能为负数"):
        validate_runner_configuration(
            replace(test_settings, runner_mode="docker", runner_resource_memory_mb=-1)
        )


def test_build_docker_run_command_has_isolation_and_quotas(test_settings, tmp_path: Path):
    settings = replace(
        test_settings,
        runner_mode="docker",
        runner_docker_image="python:3.12-slim",
        runner_resource_cpus="2.5",
        runner_resource_memory_mb=4096,
    )
    command = build_docker_run_command(
        settings,
        workspace_host=tmp_path,
        command=["python", "main.py"],
    )
    assert command[0] == "docker"
    assert "--network=none" in command
    assert "--cpus" in command and "2.5" in command
    assert "--memory" in command and "4096m" in command
    assert command[-2:] == ["python", "main.py"]


def test_docker_builder_allows_no_quotas(test_settings, tmp_path: Path):
    command = build_docker_run_command(
        test_settings,
        workspace_host=tmp_path,
        command=["python", "main.py"],
        image="custom:latest",
    )
    assert "custom:latest" in command
    assert "--cpus" not in command
    assert "--memory" not in command
