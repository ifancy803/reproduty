from __future__ import annotations

import math
from typing import Any, Literal
from urllib.parse import urlparse

from pydantic import BaseModel, Field, model_validator


FixtureKey = Literal[
    "success",
    "metric-mismatch",
    "dependency-failure",
    "timeout",
    "cv-deep-learning",
    "time-series-forecasting",
]


class TaskCreate(BaseModel):
    title: str = Field(min_length=2, max_length=120)
    fixture_key: FixtureKey | None = None
    repo_url: str | None = None
    paper_url: str | None = None
    commit_sha: str | None = None
    expected_metrics: dict[str, float] = Field(default_factory=dict)
    metric_tolerances: dict[str, float] = Field(default_factory=dict)
    setup_commands: list[list[str]] = Field(default_factory=list)
    run_command: list[str] = Field(default_factory=list)
    smoke_command: list[str] = Field(default_factory=list)
    timeout_seconds: int = Field(default=60, ge=1, le=900)
    feishu_chat_id: str | None = None
    feishu_message_id: str | None = None
    created_by_open_id: str | None = None
    created_by_name: str | None = Field(default=None, max_length=120)

    @model_validator(mode="after")
    def validate_source(self) -> "TaskCreate":
        if not self.fixture_key and not self.repo_url:
            raise ValueError("必须提供 fixture_key 或 repo_url")
        if self.fixture_key and self.repo_url and not self.repo_url.startswith("fixture://"):
            raise ValueError("fixture_key 与外部 repo_url 不能同时提供")

        if self.repo_url and not self.fixture_key:
            parsed = urlparse(self.repo_url)
            if parsed.scheme != "https" or not parsed.hostname:
                raise ValueError("外部仓库必须使用有效的 HTTPS 地址")
            if parsed.username or parsed.password:
                raise ValueError("仓库地址不能内嵌用户名或密码")

        if not self.run_command:
            if not self.fixture_key:
                raise ValueError("外部仓库任务必须提供 run_command")
            self.run_command = ["{python}", "main.py"]
        if not self.expected_metrics:
            if not self.fixture_key:
                raise ValueError("至少提供一个预期指标")

        for name, expected in self.expected_metrics.items():
            if not name.strip() or len(name) > 80:
                raise ValueError("指标名称不能为空且不能超过 80 个字符")
            if any(character in name for character in ("\r", "\n", "\x00")):
                raise ValueError("指标名称不能包含换行符或空字符")
            if not math.isfinite(expected):
                raise ValueError(f"指标 {name} 的论文值必须是有限数值")

        if not self.fixture_key and not self.expected_metrics:
            raise ValueError("至少提供一个预期指标")
        if not self.fixture_key:
            missing_tolerances = sorted(
                set(self.expected_metrics) - set(self.metric_tolerances)
            )
            extra_tolerances = sorted(
                set(self.metric_tolerances) - set(self.expected_metrics)
            )
            if missing_tolerances:
                raise ValueError(
                    "以下指标缺少容差：" + ", ".join(missing_tolerances)
                )
            if extra_tolerances:
                raise ValueError(
                    "以下容差没有对应指标：" + ", ".join(extra_tolerances)
                )

        for name, tolerance in self.metric_tolerances.items():
            if not math.isfinite(tolerance) or tolerance < 0:
                raise ValueError(f"指标 {name} 的容差必须是非负有限数值")

        command_groups: list[list[str]] = [*self.setup_commands, self.run_command]
        if self.smoke_command:
            command_groups.append(self.smoke_command)
        for command in command_groups:
            if not command or any(not str(item).strip() for item in command):
                raise ValueError("命令及命令参数不能为空")
            if any("\x00" in str(item) for item in command):
                raise ValueError("命令参数不能包含空字符")
        return self


class ActionNote(BaseModel):
    note: str = Field(default="", max_length=1000)
    assignee_open_id: str | None = None


class PaperAnalysisRequest(BaseModel):
    paper_url: str | None = None
    paper_text: str | None = Field(default=None, max_length=200_000)

    @model_validator(mode="after")
    def validate_payload(self) -> "PaperAnalysisRequest":
        if not (self.paper_url or self.paper_text):
            raise ValueError("必须提供 paper_url 或 paper_text")
        return self


class LlmProfileCreate(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    provider: str = Field(default="openai-compatible", max_length=60)
    model: str = Field(min_length=2, max_length=160)
    base_url: str = Field(min_length=8, max_length=500)
    api_key: str = Field(min_length=8, max_length=500)
    temperature: float = Field(default=0.1, ge=0, le=2)
    timeout_seconds: int = Field(default=30, ge=5, le=300)
    enabled: bool = True


class LlmProfileUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=80)
    provider: str | None = Field(default=None, max_length=60)
    model: str | None = Field(default=None, min_length=2, max_length=160)
    base_url: str | None = Field(default=None, min_length=8, max_length=500)
    api_key: str | None = Field(default=None, min_length=8, max_length=500)
    temperature: float | None = Field(default=None, ge=0, le=2)
    timeout_seconds: int | None = Field(default=None, ge=5, le=300)
    enabled: bool | None = None


class FeishuInbound(BaseModel):
    text: str
    chat_id: str
    message_id: str
    sender_open_id: str | None = None


class WorkerStageUpdate(BaseModel):
    status: Literal["PREPARING", "RUNNING", "EVALUATING"]
    message: str = Field(min_length=2, max_length=300)
    detail: str | None = Field(default=None, max_length=1000)


class WorkerEvidenceItem(BaseModel):
    kind: str = Field(min_length=2, max_length=80)
    content: str = Field(min_length=1, max_length=200_000)
    locator: str | None = Field(default=None, max_length=500)


class WorkerCompleteRequest(BaseModel):
    output: str = Field(default="", max_length=500_000)
    exit_code: int | None = None
    timed_out: bool = False
    duration_seconds: float | None = Field(default=None, ge=0)
    environment_snapshot: dict[str, Any] = Field(default_factory=dict)
    commit_sha: str | None = None
    error_kind: str | None = Field(default=None, max_length=80)
    error_message: str | None = Field(default=None, max_length=2000)
    evidence: list[WorkerEvidenceItem] = Field(default_factory=list)


class ApiMessage(BaseModel):
    message: str
    data: Any | None = None
