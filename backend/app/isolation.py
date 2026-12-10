from __future__ import annotations

from pathlib import Path
from typing import Any

from .config import Settings


def validate_runner_configuration(settings: Settings) -> None:
    if settings.runner_mode not in {"local", "docker"}:
        raise RuntimeError("REPRODUTY_RUNNER_MODE 必须是 local 或 docker")
    if settings.runner_mode == "docker" and not settings.runner_docker_image:
        raise RuntimeError("Docker 运行模式必须配置 REPRODUTY_RUNNER_DOCKER_IMAGE")
    if settings.runner_resource_memory_mb < 0:
        raise RuntimeError("REPRODUTY_RUNNER_RESOURCE_MEMORY_MB 不能为负数")
    if settings.runner_resource_cpus and not settings.runner_resource_cpus.replace(".", "").isdigit():
        raise RuntimeError("REPRODUTY_RUNNER_RESOURCE_CPUS 必须是数字字符串")


def build_docker_run_command(
    settings: Settings,
    *,
    image: str | None = None,
    workspace_host: Path,
    command: list[str],
    network: str = "none",
) -> list[str]:
    prefix: list[str] = [
        "docker",
        "run",
        "--rm",
        f"--network={network}",
        "-v",
        f"{workspace_host}:/workspace:rw",
        "-w",
        "/workspace",
    ]
    if settings.runner_resource_cpus:
        prefix.extend(["--cpus", settings.runner_resource_cpus])
    if settings.runner_resource_memory_mb > 0:
        prefix.extend(["--memory", f"{settings.runner_resource_memory_mb}m"])
    prefix.append(image or settings.runner_docker_image)
    return [*prefix, *command]
