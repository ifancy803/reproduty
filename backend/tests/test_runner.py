from __future__ import annotations

from app.fixtures import fixture_payload
from app.runner import LocalTrustedRunner
from app.utils import ensure_directories


def _fixture_task(key: str) -> dict:
    fixture = fixture_payload(key)
    return {
        "id": f"test-{key}",
        "fixture_key": key,
        "repo_url": fixture["repo_url"],
        "commit_sha": None,
        "setup_commands": [],
        "run_command": fixture["run_command"],
        "timeout_seconds": fixture["timeout_seconds"],
    }


def test_success_fixture_runs(test_settings):
    ensure_directories(test_settings.workspace_dir, test_settings.report_dir)
    result = LocalTrustedRunner(test_settings).run(_fixture_task("success"), "run-success")
    assert result.final is not None
    assert result.final.exit_code == 0
    assert "accuracy=0.934" in result.combined_output


def test_failure_fixture_runs_with_nonzero_exit(test_settings):
    ensure_directories(test_settings.workspace_dir, test_settings.report_dir)
    result = LocalTrustedRunner(test_settings).run(
        _fixture_task("dependency-failure"), "run-dep"
    )
    assert result.final is not None
    assert result.final.exit_code != 0
    assert "ModuleNotFoundError" in result.combined_output


def test_timeout_fixture_is_terminated(test_settings):
    ensure_directories(test_settings.workspace_dir, test_settings.report_dir)
    result = LocalTrustedRunner(test_settings).run(_fixture_task("timeout"), "run-timeout")
    assert result.final is not None
    assert result.final.timed_out is True
    assert result.final.exit_code == 124
