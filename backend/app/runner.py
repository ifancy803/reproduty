from __future__ import annotations

import os
import re
import shutil
import signal
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .config import Settings
from .utils import redact_secrets, truncate_text


class RunnerError(RuntimeError):
    pass


@dataclass
class CommandResult:
    command: list[str]
    exit_code: int
    timed_out: bool
    duration_seconds: float
    output: str


@dataclass
class RunnerResult:
    workspace: Path
    command_results: list[CommandResult] = field(default_factory=list)
    smoke_result: CommandResult | None = None
    environment_snapshot: dict[str, Any] = field(default_factory=dict)
    commit_sha: str | None = None

    @property
    def final(self) -> CommandResult | None:
        return self.command_results[-1] if self.command_results else None

    @property
    def combined_output(self) -> str:
        return "\n\n".join(result.output for result in self.command_results if result.output)


class LocalTrustedRunner:
    """Executes trusted demo repositories without pretending to be a sandbox."""

    def __init__(self, settings: Settings):
        self.settings = settings

    def run(self, task: dict[str, Any], run_id: str) -> RunnerResult:
        workspace = self._workspace(task["id"], run_id)
        if workspace.exists():
            shutil.rmtree(workspace)
        repo_dir = workspace / "repository"
        workspace.mkdir(parents=True)
        commit_sha = self._prepare_repository(task, repo_dir)

        python_executable = self._prepare_python(repo_dir, task.get("setup_commands", []))
        command = self._replace_placeholders(task["run_command"], python_executable)
        self._validate_command(command)

        result = RunnerResult(
            workspace=workspace,
            environment_snapshot={
                "python": python_executable,
                "platform": sys.platform,
                "timeout_seconds": task["timeout_seconds"],
                "execution_mode": "local-trusted",
                "commit_sha": commit_sha,
            },
            commit_sha=commit_sha,
        )

        for setup_command in task.get("setup_commands", []):
            normalized = self._replace_placeholders(setup_command, python_executable)
            self._validate_command(normalized)
            command_result = self._execute(
                normalized,
                repo_dir,
                timeout=max(30, task["timeout_seconds"]),
            )
            result.command_results.append(command_result)
            if command_result.exit_code != 0:
                raise RunnerSetupError(command_result, result)

        smoke_result = self._run_smoke(repo_dir, python_executable, task)
        result.smoke_result = smoke_result
        result.command_results.append(smoke_result)
        if smoke_result.exit_code != 0:
            raise RunnerSmokeError(smoke_result, result)

        run_result = self._execute(command, repo_dir, timeout=task["timeout_seconds"])
        result.command_results.append(run_result)
        return result

    def _run_smoke(
        self,
        repo_dir: Path,
        python_executable: str,
        task: dict[str, Any],
    ) -> CommandResult:
        custom = task.get("smoke_command") or []
        if custom:
            command = self._replace_placeholders(list(custom), python_executable)
            self._validate_command(command)
        else:
            command = [python_executable, "-m", "compileall", "-q", str(repo_dir)]
        timeout = max(20, min(120, int(task.get("timeout_seconds", 60))))
        return self._execute(command, repo_dir, timeout=timeout)

    def _workspace(self, task_id: str, run_id: str) -> Path:
        return self.settings.workspace_dir / task_id / run_id

    def _prepare_repository(self, task: dict[str, Any], repo_dir: Path) -> str | None:
        fixture_key = task.get("fixture_key")
        if fixture_key:
            source = self.settings.project_root / "fixtures" / fixture_key
            if not source.is_dir():
                raise RunnerError(f"演示仓库不存在：{fixture_key}")
            shutil.copytree(source, repo_dir)
            return None

        repo_url = task.get("repo_url", "")
        parsed = urlparse(repo_url)
        if parsed.scheme != "https" or parsed.hostname not in self.settings.trusted_git_hosts:
            raise RunnerError("仓库地址必须是可信 HTTPS Git 主机")
        clone = self._execute(
            ["git", "clone", "--quiet", "--no-checkout", repo_url, str(repo_dir)],
            self.settings.workspace_dir,
            timeout=120,
        )
        if clone.exit_code != 0:
            raise RunnerError(f"克隆仓库失败：{clone.output}")
        checkout_target = task.get("commit_sha") or "HEAD"
        checkout = self._execute(
            ["git", "checkout", "--quiet", checkout_target],
            repo_dir,
            timeout=60,
        )
        if checkout.exit_code != 0:
            raise RunnerError(f"切换 commit 失败：{checkout.output}")
        resolved = self._execute(
            ["git", "rev-parse", "HEAD"],
            repo_dir,
            timeout=30,
        )
        commit_sha = resolved.output.strip()
        if resolved.exit_code != 0 or not re.fullmatch(r"[0-9a-fA-F]{40,64}", commit_sha):
            raise RunnerError(f"解析实际 commit 失败：{resolved.output}")
        return commit_sha.lower()

    def _prepare_python(self, repo_dir: Path, setup_commands: list[list[str]]) -> str:
        if not setup_commands:
            return sys.executable
        venv_dir = repo_dir / ".venv"
        create = self._execute(
            [sys.executable, "-m", "venv", str(venv_dir)],
            repo_dir,
            timeout=60,
        )
        if create.exit_code != 0:
            raise RunnerError(f"创建虚拟环境失败：{create.output}")
        return str(venv_dir / ("Scripts/python.exe" if os.name == "nt" else "bin/python"))

    def _replace_placeholders(self, command: list[str], python_executable: str) -> list[str]:
        return [python_executable if item == "{python}" else item for item in command]

    def _validate_command(self, command: list[str]) -> None:
        if not command:
            raise RunnerError("执行命令不能为空")
        executable_name = Path(command[0]).name.lower()
        if executable_name not in self.settings.allowed_executables:
            raise RunnerError(f"不允许执行：{command[0]}")
        if any("\x00" in item for item in command):
            raise RunnerError("命令参数包含非法字符")

    def _execute(self, command: list[str], cwd: Path, timeout: int) -> CommandResult:
        env = {
            key: value
            for key, value in os.environ.items()
            if not any(
                marker in key.upper()
                for marker in ("API_KEY", "TOKEN", "SECRET", "PASSWORD", "AUTHORIZATION")
            )
        }
        env["PYTHONUNBUFFERED"] = "1"
        started = time.monotonic()
        popen_kwargs = {}
        if os.name == "nt":
            popen_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
        else:
            # 被测进程必须独占进程组：否则超时清理里的 killpg 会把服务进程一起杀掉
            popen_kwargs["start_new_session"] = True
        process = subprocess.Popen(
            command,
            cwd=cwd,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            **popen_kwargs,
        )
        timed_out = False
        try:
            output, _ = process.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            self._terminate_process_tree(process)
            output, _ = process.communicate(timeout=5)
        duration = round(time.monotonic() - started, 3)
        exit_code = 124 if timed_out else int(process.returncode or 0)
        cleaned = truncate_text(redact_secrets(output or ""), self.settings.max_log_bytes)
        return CommandResult(
            command=command,
            exit_code=exit_code,
            timed_out=timed_out,
            duration_seconds=duration,
            output=cleaned,
        )

    def _terminate_process_tree(self, process: subprocess.Popen[str]) -> None:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                capture_output=True,
                text=True,
                check=False,
            )
            return
        try:
            os.killpg(os.getpgid(process.pid), signal.SIGKILL)
        except ProcessLookupError:
            pass


class RunnerSetupError(RunnerError):
    def __init__(self, command_result: CommandResult, runner_result: RunnerResult):
        super().__init__("依赖安装命令执行失败")
        self.command_result = command_result
        self.runner_result = runner_result


class RunnerSmokeError(RunnerError):
    def __init__(self, command_result: CommandResult, runner_result: RunnerResult):
        super().__init__("冒烟验证未通过")
        self.command_result = command_result
        self.runner_result = runner_result
