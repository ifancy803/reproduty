from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any


MANIFEST_FILE_LIMIT = 80
HASHED_EXTENSIONS = {
    ".py",
    ".sh",
    ".bash",
    ".yml",
    ".yaml",
    ".json",
    ".toml",
    ".cfg",
    ".txt",
    ".md",
    ".ipynb",
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_provenance_manifest(
    repository: Path,
    *,
    commit_sha: str | None,
    task: dict[str, Any],
    runner_mode: str,
    resource: dict[str, Any] | None = None,
) -> dict[str, Any]:
    files: list[dict[str, Any]] = []
    for path in sorted(repository.rglob("*")):
        if not path.is_file() or ".git" in path.parts:
            continue
        if path.suffix.lower() not in HASHED_EXTENSIONS:
            continue
        if len(files) >= MANIFEST_FILE_LIMIT:
            break
        try:
            size = path.stat().st_size
            digest = _sha256(path)
        except OSError:
            continue
        files.append(
            {
                "path": path.relative_to(repository).as_posix(),
                "sha256": digest,
                "size": size,
            }
        )
    return {
        "repo_url": task.get("repo_url"),
        "commit_sha": commit_sha,
        "runner_mode": runner_mode,
        "resource_limits": resource or {},
        "run_command": task.get("run_command"),
        "smoke_command": task.get("smoke_command") or [],
        "setup_commands": task.get("setup_commands") or [],
        "files": files,
        "file_count": len(files),
    }
