from __future__ import annotations

from pathlib import Path

from app.provenance import build_provenance_manifest


def test_provenance_manifest_hashes_files_and_commands(tmp_path: Path):
    repository = tmp_path / "repository"
    repository.mkdir()
    (repository / "train.py").write_text("print('accuracy=0.93')\n", encoding="utf-8")
    (repository / "requirements.txt").write_text("numpy\n", encoding="utf-8")
    manifest = build_provenance_manifest(
        repository,
        commit_sha="abc123",
        task={
            "repo_url": "https://github.com/x/x",
            "run_command": ["python", "train.py"],
            "setup_commands": [["python", "-m", "pip", "install", "-r", "requirements.txt"]],
        },
        runner_mode="docker",
        resource={"cpus": "2", "memory_mb": 2048},
    )
    assert manifest["commit_sha"] == "abc123"
    assert manifest["file_count"] == 2
    assert len(manifest["files"][0]["sha256"]) == 64
    assert manifest["resource_limits"]["memory_mb"] == 2048
