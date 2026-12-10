from __future__ import annotations

import math
import re
import shlex
from typing import Any
from urllib.parse import urlparse

import httpx

from .config import Settings
from .llm import get_llm
from .models import TaskCreate
from .paper import PaperError, fetch_paper


REPO_URL_PATTERN = re.compile(
    r"https://(?:github\.com|gitee\.com)/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+"
)
URL_PATTERN = re.compile(r"https?://[^\s<>\"']+")
INTENT_PATTERN = re.compile(
    r"(?:复刻|复现|重现论文|跑这个项目|运行这个项目|reproduce)",
    re.IGNORECASE,
)
METRIC_NAMES = (
    "accuracy",
    "top-1",
    "top-5",
    "precision",
    "recall",
    "f1-score",
    "f1",
    "auc",
    "roc-auc",
    "mae",
    "mse",
    "rmse",
    "psnr",
    "ssim",
    "bleu",
    "rouge",
    "perplexity",
    "准确率",
    "精度",
    "召回率",
    "F1",
)
METRIC_ALIASES = {
    "准确率": "accuracy",
    "精度": "accuracy",
    "召回率": "recall",
}
ENTRY_FILES = ("train.py", "main.py", "run.py")
REPO_FILES = (
    "README.md",
    "README.rst",
    "requirements.txt",
    "pyproject.toml",
    "environment.yml",
    "Makefile",
    *ENTRY_FILES,
)
MAX_REPO_FILE_BYTES = 256 * 1024
MAX_REPO_TOTAL_BYTES = 900 * 1024


def _clean_url(value: str) -> str:
    return value.rstrip(".,;:!?)]}，。；：！？）】")


def _normal_metric_name(value: str) -> str:
    clean = value.strip().lower()
    return METRIC_ALIASES.get(clean, clean)


def _parse_metric_assignments(text: str) -> tuple[dict[str, float], dict[str, float]]:
    metrics: dict[str, float] = {}
    tolerances: dict[str, float] = {}
    assignment = re.search(r"(?:^|\s)metrics=(\S+)", text, re.IGNORECASE)
    if assignment:
        for chunk in re.split(r"[,;]", assignment.group(1)):
            if ":" not in chunk:
                continue
            name, raw = chunk.split(":", 1)
            try:
                metrics[_normal_metric_name(name)] = float(raw)
            except ValueError:
                continue
    tolerance_assignment = re.search(r"(?:^|\s)tol=(\S+)", text, re.IGNORECASE)
    if tolerance_assignment:
        for chunk in re.split(r"[,;]", tolerance_assignment.group(1)):
            if ":" not in chunk:
                continue
            name, raw = chunk.split(":", 1)
            try:
                tolerances[_normal_metric_name(name)] = abs(float(raw))
            except ValueError:
                continue
    return metrics, tolerances


def parse_explicit_fields(text: str) -> dict[str, Any]:
    """Extract only values explicitly stated by the user."""
    repo_match = REPO_URL_PATTERN.search(text)
    repo_url = _clean_url(repo_match.group(0)) if repo_match else None
    paper_url = None
    for match in URL_PATTERN.finditer(text):
        value = _clean_url(match.group(0))
        if value != repo_url and (
            "arxiv.org" in value
            or "doi.org" in value
            or value.lower().endswith(".pdf")
            or "/abs/" in value
        ):
            paper_url = value
            break

    parsed: dict[str, Any] = {}
    if repo_url:
        parsed["repo_url"] = repo_url
    if paper_url:
        parsed["paper_url"] = paper_url

    metrics, tolerances = _parse_metric_assignments(text)
    metric_pattern = re.compile(
        rf"(?P<name>{'|'.join(re.escape(name) for name in METRIC_NAMES)})"
        r"[^\d+\-]{0,16}(?P<value>[+\-]?\d+(?:\.\d+)?)\s*(?P<percent>%)?",
        re.IGNORECASE,
    )
    for match in metric_pattern.finditer(text):
        name = _normal_metric_name(match.group("name"))
        try:
            value = float(match.group("value"))
        except ValueError:
            continue
        if match.group("percent"):
            value /= 100
        metrics[name] = value
    if metrics:
        parsed["expected_metrics"] = metrics

    tolerance_pattern = re.compile(
        r"(?:±|\+/-|容差\s*(?:为|是|=|:)?\s*)"
        r"\s*(\d+(?:\.\d+)?)\s*(%)?",
        re.IGNORECASE,
    )
    for match in tolerance_pattern.finditer(text):
        tolerance = float(match.group(1))
        if match.group(2):
            tolerance /= 100
        for name in metrics:
            tolerances.setdefault(name, tolerance)
    if tolerances:
        parsed["metric_tolerances"] = tolerances

    timeout = re.search(
        r"(?:timeout|超时)(?:\s*=\s*|\s*(?:为|是|:|：)\s*|\s+)(\d+)",
        text,
        re.I,
    )
    if timeout:
        parsed["timeout_seconds"] = max(10, min(900, int(timeout.group(1))))

    commit = re.search(
        r"(?:commit|提交)(?:\s*=\s*|\s*(?:为|是|:|：)\s*|\s+)([0-9a-fA-F]{7,64})",
        text,
    )
    if commit:
        parsed["commit_sha"] = commit.group(1).lower()

    command_source = None
    command_is_tail = False
    command_match = re.search(r"(?:^|\s)cmd=(.+)$", text, re.DOTALL)
    if command_match:
        command_source = command_match.group(1).strip()
        command_is_tail = True
    else:
        command_match = re.search(
            r"(?:运行命令|启动命令|命令)"
            r"(?:\s*(?:改成|改为|是|为|:|：)\s*|\s+)"
            r"(`[^`]+`|\"[^\"]+\"|[^\n]+)",
            text,
            re.IGNORECASE,
        )
        if command_match:
            command_source = command_match.group(1).strip().rstrip("。")
            command_source = re.split(
                r"[，,；;]\s*(?:超时|timeout)\b",
                command_source,
                maxsplit=1,
                flags=re.IGNORECASE,
            )[0].strip()
    if command_source:
        if command_is_tail:
            trailing_timeout = re.search(r"\s+timeout=\d+\s*$", command_source, re.I)
            if trailing_timeout:
                command_source = command_source[: trailing_timeout.start()].strip()
        if command_source.startswith("`") and command_source.endswith("`"):
            command_source = command_source[1:-1].strip()
        try:
            command = shlex.split(command_source, posix=True)
        except ValueError:
            command = []
        if command and command[0].lower() in {
            "python",
            "python3",
            "python.exe",
            "pytest",
            "pytest.exe",
            "node",
            "node.exe",
            "{python}",
        }:
            if command[0].lower().startswith("python"):
                command[0] = "{python}"
            parsed["run_command"] = command

    if "smoke=" in text:
        smoke = re.search(r"(?:^|\s)smoke=(?:\"([^\"]+)\"|(\S+))", text)
        if smoke:
            raw = smoke.group(1) or smoke.group(2)
            try:
                command = shlex.split(raw, posix=True)
            except ValueError:
                command = []
            if command:
                parsed["smoke_command"] = command

    return parsed


def _repo_parts(url: str) -> tuple[str, str] | None:
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in {"github.com", "gitee.com"}:
        return None
    parts = [part for part in parsed.path.split("/") if part]
    if len(parts) < 2:
        return None
    repo = parts[1]
    if repo.endswith(".git"):
        repo = repo[:-4]
    return parts[0], repo


async def load_repository_context(repo_url: str) -> dict[str, Any]:
    """Read a bounded set of public repository files without executing code."""
    parts = _repo_parts(repo_url)
    if parts is None:
        return {"files": {}, "warnings": ["仓库不在受信 GitHub/Gitee 主机内。"]}
    owner, repo = parts
    host = urlparse(repo_url).hostname
    files: dict[str, str] = {}
    warnings: list[str] = []
    total = 0
    async with httpx.AsyncClient(
        follow_redirects=True,
        timeout=8,
        headers={"User-Agent": "ReproDuty-RepositoryPlanner/0.1"},
    ) as client:
        for name in REPO_FILES:
            if host == "github.com":
                url = f"https://raw.githubusercontent.com/{owner}/{repo}/HEAD/{name}"
            else:
                url = f"https://gitee.com/{owner}/{repo}/raw/HEAD/{name}"
            try:
                response = await client.get(url)
            except httpx.HTTPError:
                continue
            if response.status_code != 200:
                continue
            payload = response.content
            if len(payload) > MAX_REPO_FILE_BYTES or total + len(payload) > MAX_REPO_TOTAL_BYTES:
                warnings.append(f"仓库文件 {name} 超过读取上限，已跳过。")
                continue
            total += len(payload)
            files[name] = payload.decode("utf-8", errors="replace")
    if not files:
        warnings.append("未能读取公开仓库根目录文件；可补充运行命令和指标。")
    return {"files": files, "warnings": warnings}


def _infer_from_context(context: dict[str, Any]) -> dict[str, Any]:
    files = context.get("files") or {}
    inferred: dict[str, Any] = {}
    setup: list[list[str]] = []
    if "requirements.txt" in files:
        setup.append(["{python}", "-m", "pip", "install", "-r", "requirements.txt"])
    if "pyproject.toml" in files:
        setup.append(["{python}", "-m", "pip", "install", "."])
    if setup:
        inferred["setup_commands"] = setup

    command: list[str] = []
    for entry in ENTRY_FILES:
        if entry in files:
            command = ["{python}", entry]
            break
    readme = files.get("README.md") or files.get("README.rst") or ""
    if not command and readme:
        match = re.search(
            r"(?:^|\n)\s*(?:python3?|python)\s+([A-Za-z0-9_./-]+\.py)"
            r"([^\n`]{0,160})",
            readme,
            re.IGNORECASE,
        )
        if match:
            try:
                args = shlex.split(match.group(2).strip())
            except ValueError:
                args = []
            command = ["{python}", match.group(1), *args]
    if command:
        inferred["run_command"] = command
        inferred["command_source"] = "仓库入口文件或 README"

    lowered = readme.lower()
    if "gpu" in lowered or "cuda" in lowered:
        inferred.setdefault("warnings", []).append(
            "README 提到 GPU/CUDA；当前任务必须在可用的受控运行环境中核验硬件。"
        )
    return inferred


def _paper_metric_hint(text: str) -> dict[str, float]:
    metrics: dict[str, float] = {}
    pattern = re.compile(
        rf"(?P<name>{'|'.join(re.escape(name) for name in METRIC_NAMES)})"
        r"[^\d+\-]{0,20}(?P<value>\d+(?:\.\d+)?)\s*(?P<percent>%)?",
        re.IGNORECASE,
    )
    for match in pattern.finditer(text):
        name = _normal_metric_name(match.group("name"))
        if name in metrics:
            continue
        value = float(match.group("value"))
        if match.group("percent"):
            value /= 100
        if math.isfinite(value):
            metrics[name] = value
    return metrics


def merge_fields(
    *,
    previous: dict[str, Any] | None,
    explicit: dict[str, Any],
    inferred: dict[str, Any],
) -> tuple[dict[str, Any], set[str]]:
    """Explicit user values win; inference only fills empty fields."""
    merged = dict(previous or {})
    user_fields: set[str] = set()
    previous_evidence = (previous or {}).get("evidence") or {}
    user_fields.update(str(item) for item in previous_evidence.get("user_fields", []))

    for key, value in inferred.items():
        if key in {"warnings", "assumptions", "evidence", "planner_mode", "command_source"}:
            continue
        if value not in (None, "", [], {}):
            current = merged.get(key)
            if current in (None, "", [], {}):
                merged[key] = value

    for key, value in explicit.items():
        if value not in (None, "", [], {}):
            merged[key] = value
            user_fields.add(key)

    if merged.get("expected_metrics") and not merged.get("metric_tolerances"):
        merged["metric_tolerances"] = {
            name: max(abs(value) * 0.02, 1e-6)
            for name, value in merged["expected_metrics"].items()
        }
    else:
        tolerances = dict(merged.get("metric_tolerances") or {})
        for name, value in (merged.get("expected_metrics") or {}).items():
            tolerances.setdefault(name, max(abs(value) * 0.02, 1e-6))
        if tolerances:
            merged["metric_tolerances"] = tolerances
    return merged, user_fields


async def plan_task_description(
    settings: Settings,
    text: str,
    previous: dict[str, Any] | None = None,
) -> dict[str, Any]:
    explicit = parse_explicit_fields(text)
    if (
        previous
        and explicit.get("repo_url")
        and previous.get("repo_url")
        and explicit["repo_url"] != previous["repo_url"]
    ):
        # A different repository starts a fresh plan; stale commands must never leak over.
        previous = None
    warnings: list[str] = []
    assumptions: list[str] = []
    evidence: dict[str, Any] = {
        "planner_mode": "rules",
        "user_fields": [],
        "repository_files": [],
    }
    inferred: dict[str, Any] = {}
    repository_context: dict[str, str] = {}

    repo_url = explicit.get("repo_url") or (previous or {}).get("repo_url")
    if repo_url:
        try:
            context = await load_repository_context(str(repo_url))
            repository_context = context.get("files") or {}
            inferred.update(_infer_from_context(context))
            warnings.extend(context.get("warnings") or [])
            evidence["repository_files"] = sorted((context.get("files") or {}).keys())
            if inferred.get("command_source"):
                assumptions.append(f"运行命令来自{inferred['command_source']}。")
        except Exception as exc:
            warnings.append(f"仓库上下文读取失败：{str(exc)[:160]}")

    paper_url = explicit.get("paper_url") or (previous or {}).get("paper_url")
    if paper_url and "paper_url" in explicit:
        try:
            paper = await fetch_paper(str(paper_url))
            paper_metrics = _paper_metric_hint(paper.text)
            if paper_metrics:
                inferred.setdefault("expected_metrics", paper_metrics)
                assumptions.append("论文指标由论文正文规则提取，确认前请核对。")
            evidence["paper_title"] = paper.title
            evidence["paper_source_kind"] = paper.source_kind
        except PaperError as exc:
            warnings.append(f"论文抓取失败：{exc}")

    merged, user_fields = merge_fields(
        previous=previous,
        explicit=explicit,
        inferred=inferred,
    )

    # A configured model may fill remaining fields, but never overrides explicit values.
    try:
        client = get_llm(settings)
        if hasattr(client, "draft_task"):
            model_result = await client.draft_task(
                text=text,
                repository_files=evidence["repository_files"],
                repository_context=repository_context,
                current=merged,
                protected_fields=sorted(user_fields),
            )
            if isinstance(model_result, dict):
                model_inferred = {
                    key: value
                    for key, value in model_result.items()
                    if key not in {"missing", "missing_fields", "assumptions", "warnings", "mode"}
                }
                merged, _ = merge_fields(
                    previous=merged,
                    explicit={},
                    inferred=model_inferred,
                )
                warnings.extend(str(item) for item in model_result.get("warnings", []) if item)
                assumptions.extend(str(item) for item in model_result.get("assumptions", []) if item)
                evidence["planner_mode"] = str(model_result.get("mode") or client.mode)
    except Exception as exc:
        warnings.append(f"模型规划不可用，已使用规则推断：{str(exc)[:160]}")

    metrics = merged.get("expected_metrics") or {}
    if metrics and not merged.get("metric_tolerances"):
        merged["metric_tolerances"] = {
            name: max(abs(value) * 0.02, 1e-6) for name, value in metrics.items()
        }

    merged.setdefault("title", _default_title(merged, text))
    merged.setdefault("setup_commands", [])
    merged.setdefault("smoke_command", [])
    merged.setdefault("timeout_seconds", 900)
    missing: list[str] = []
    if not merged.get("repo_url"):
        missing.append("repo_url")
    if not merged.get("expected_metrics"):
        missing.append("expected_metrics")
    if not merged.get("run_command"):
        missing.append("run_command")

    if merged.get("repo_url") and not missing:
        try:
            TaskCreate(
                title=merged["title"],
                repo_url=merged["repo_url"],
                paper_url=merged.get("paper_url"),
                commit_sha=merged.get("commit_sha"),
                expected_metrics=merged.get("expected_metrics") or {},
                metric_tolerances=merged.get("metric_tolerances") or {},
                setup_commands=merged.get("setup_commands") or [],
                run_command=merged.get("run_command") or [],
                smoke_command=merged.get("smoke_command") or [],
                timeout_seconds=int(merged.get("timeout_seconds") or 900),
            )
        except Exception as exc:
            warnings.append(f"草案尚未通过任务安全校验：{exc}")
            missing.append("validation")

    evidence["user_fields"] = sorted(user_fields)
    evidence["planner_mode"] = (
        "deepseek" if evidence["planner_mode"] not in {"rules", "rule-fallback"} else "rules"
    )
    merged.update(
        {
            "missing_fields": sorted(set(missing)),
            "assumptions": list(dict.fromkeys(assumptions)),
            "warnings": list(dict.fromkeys(warnings)),
            "evidence": evidence,
            "status": "READY" if not missing else "COLLECTING",
        }
    )
    return merged


def _default_title(merged: dict[str, Any], text: str) -> str:
    repo_url = str(merged.get("repo_url") or "")
    parts = _repo_parts(repo_url)
    if parts:
        return f"复现 {parts[0]}/{parts[1]}"[:120]
    compact = re.sub(r"\s+", " ", text).strip()
    return (compact[:80] or "自然语言复现任务")[:120]
