from __future__ import annotations

import os
import platform
import socket
import sys
import time
from pathlib import Path
from typing import Any

import httpx

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.config import settings
from app.provenance import build_provenance_manifest
from app.runner import (
    LocalTrustedRunner,
    RunnerError,
    RunnerResult,
    RunnerSetupError,
    RunnerSmokeError,
)
from app.utils import ensure_directories, redact_secrets, truncate_text


CONTROL_URL = os.getenv("REPRODUTY_WORKER_CONTROL_URL", "").strip().rstrip("/")
WORKER_TOKEN = os.getenv("REPRODUTY_WORKER_TOKEN", "").strip()
WORKER_ID = (
    os.getenv("REPRODUTY_WORKER_ID", "").strip()
    or f"{socket.gethostname()}-{platform.system().lower()}"
)[:100]
POLL_SECONDS = max(1, int(os.getenv("REPRODUTY_WORKER_POLL_SECONDS", "3")))


def log(message: str) -> None:
    print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {message}", flush=True)


def worker_headers() -> dict[str, str]:
    return {
        "X-ReproDuty-Worker-Token": WORKER_TOKEN,
        "X-ReproDuty-Worker-Id": WORKER_ID,
    }


def post_stage(
    client: httpx.Client,
    run_id: str,
    status: str,
    message: str,
    detail: str,
) -> None:
    response = client.post(
        f"{CONTROL_URL}/api/worker/runs/{run_id}/stage",
        headers=worker_headers(),
        json={"status": status, "message": message, "detail": detail},
    )
    response.raise_for_status()
    log(f"stage={status} run={run_id}")


def _manifest(
    result: RunnerResult,
    task: dict[str, Any],
) -> dict[str, Any]:
    repository = result.workspace / "repository"
    if not repository.is_dir():
        return {}
    return build_provenance_manifest(
        repository,
        commit_sha=result.commit_sha,
        task=task,
        runner_mode=f"deployment-worker:{WORKER_ID}",
        resource={
            "cpus": os.cpu_count(),
            "memory_mb": None,
        },
    )


def _result_payload(
    task: dict[str, Any],
    result: RunnerResult,
) -> dict[str, Any]:
    final = result.final
    evidence: list[dict[str, Any]] = []
    if result.smoke_result is not None:
        evidence.append(
            {
                "kind": "SMOKE_LOG",
                "content": truncate_text(
                    redact_secrets(result.smoke_result.output or "[冒烟验证通过，无输出]"),
                    settings.max_log_bytes,
                ),
                "locator": None,
            }
        )
    evidence.append(
        {
            "kind": "RUN_LOG",
            "content": truncate_text(
                redact_secrets(result.combined_output or "[无输出]"),
                settings.max_log_bytes,
            ),
            "locator": None,
        }
    )
    manifest = _manifest(result, task)
    if manifest:
        evidence.append(
            {
                "kind": "PROVENANCE_MANIFEST",
                "content": str(manifest),
                "locator": None,
            }
        )
    return {
        "output": result.combined_output,
        "exit_code": final.exit_code if final else None,
        "timed_out": final.timed_out if final else False,
        "duration_seconds": final.duration_seconds if final else None,
        "environment_snapshot": {
            **result.environment_snapshot,
            "worker_id": WORKER_ID,
            "workspace": str(result.workspace),
            "host": socket.gethostname(),
            "platform": platform.platform(),
        },
        "commit_sha": result.commit_sha,
        "error_kind": None,
        "error_message": None,
        "evidence": evidence,
    }


def _error_payload(
    task: dict[str, Any],
    error_kind: str,
    error: Exception,
    result: RunnerResult | None,
    command_result: Any = None,
) -> dict[str, Any]:
    output = (
        command_result.output
        if command_result is not None and command_result.output
        else (result.combined_output if result is not None else str(error))
    )
    evidence: list[dict[str, Any]] = []
    if command_result is not None:
        evidence.append(
            {
                "kind": "SETUP_LOG" if error_kind == "SETUP_FAILED" else "SMOKE_LOG",
                "content": truncate_text(
                    redact_secrets(output or str(error)),
                    settings.max_log_bytes,
                ),
                "locator": None,
            }
        )
    evidence.append(
        {
            "kind": "RUNNER_ERROR",
            "content": truncate_text(redact_secrets(str(error)), settings.max_log_bytes),
            "locator": None,
        }
    )
    return {
        "output": output,
        "exit_code": command_result.exit_code if command_result is not None else None,
        "timed_out": bool(command_result.timed_out) if command_result is not None else False,
        "duration_seconds": command_result.duration_seconds if command_result is not None else None,
        "environment_snapshot": {
            **(result.environment_snapshot if result is not None else {}),
            "worker_id": WORKER_ID,
            "workspace": str(result.workspace) if result is not None else None,
            "host": socket.gethostname(),
            "platform": platform.platform(),
        },
        "commit_sha": result.commit_sha if result is not None else None,
        "error_kind": error_kind,
        "error_message": str(error),
        "evidence": evidence,
    }


def execute_task(task: dict[str, Any], run_id: str) -> dict[str, Any]:
    runner = LocalTrustedRunner(settings)
    try:
        result = runner.run(task, run_id)
        return _result_payload(task, result)
    except RunnerSetupError as exc:
        return _error_payload(task, "SETUP_FAILED", exc, exc.runner_result, exc.command_result)
    except RunnerSmokeError as exc:
        return _error_payload(task, "SMOKE_FAILED", exc, exc.runner_result, exc.command_result)
    except RunnerError as exc:
        return _error_payload(task, "RUNNER_ERROR", exc, None)
    except Exception as exc:
        return _error_payload(task, "INTERNAL_ERROR", exc, None)


def main() -> None:
    missing = [
        name
        for name, value in (
            ("REPRODUTY_WORKER_CONTROL_URL", CONTROL_URL),
            ("REPRODUTY_WORKER_TOKEN", WORKER_TOKEN),
        )
        if not value
    ]
    if missing:
        raise SystemExit("缺少配置：" + ", ".join(missing))

    ensure_directories(settings.data_dir, settings.workspace_dir, settings.report_dir)
    log(
        f"worker={WORKER_ID} control={CONTROL_URL} "
        f"python={settings.project_root}"
    )
    with httpx.Client(timeout=120, follow_redirects=True) as client:
        while True:
            try:
                claim = client.post(
                    f"{CONTROL_URL}/api/worker/claim",
                    headers=worker_headers(),
                )
                if claim.status_code == 204:
                    time.sleep(POLL_SECONDS)
                    continue
                claim.raise_for_status()
                payload = claim.json()
                task = payload["task"]
                run_id = payload["run_id"]
                log(f"claimed task={task['id']} run={run_id}")
                post_stage(
                    client,
                    run_id,
                    "RUNNING",
                    "部署端 Worker 开始执行",
                    "任务已在部署端电脑启动",
                )
                result = execute_task(task, run_id)
                post_stage(
                    client,
                    run_id,
                    "EVALUATING",
                    "部署端执行结束，控制面正在评估指标",
                    "正在解析部署端回传的日志与指标",
                )
                complete = client.post(
                    f"{CONTROL_URL}/api/worker/runs/{run_id}/complete",
                    headers=worker_headers(),
                    json=result,
                    timeout=300,
                )
                complete.raise_for_status()
                log(
                    f"completed task={task['id']} run={run_id} "
                    f"status={complete.json().get('status')}"
                )
            except KeyboardInterrupt:
                log("stopped")
                return
            except Exception as exc:
                log(f"worker loop error: {exc}")
                time.sleep(max(POLL_SECONDS, 5))


if __name__ == "__main__":
    main()
