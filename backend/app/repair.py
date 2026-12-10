from __future__ import annotations

import json
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from .config import Settings
from .llm import LLMClient, _clip, _extract_json, _response_text


BLOCKED_TERMS = (
    "rm ",
    "rm-",
    "delete",
    "--force",
    "sudo",
    "chmod",
    "chown",
    "reboot",
    "shutdown",
    "eval(",
    "exec(",
)


def _safe_command(command: list[str]) -> bool:
    if not command or command[0] != "{python}":
        return False
    joined = " ".join(str(item) for item in command[1:]).lower()
    if any(term in joined for term in BLOCKED_TERMS):
        return False
    return "-m" in [str(item) for item in command]


def validate_repair_commands(commands: list[list[str]]) -> list[list[str]]:
    cleaned: list[list[str]] = []
    seen: set[tuple[str, ...]] = set()
    for raw in commands:
        command = [str(item) for item in raw if str(item).strip()]
        if not _safe_command(command):
            continue
        key = tuple(command)
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(command)
    return cleaned[:3]


def rule_repair(
    diagnosis: dict[str, Any],
    metrics: list[dict[str, Any]],
) -> dict[str, Any]:
    category = str(diagnosis.get("category") or "").upper()
    if category in {"DEPENDENCY_FAILURE", "SETUP_FAILED", "CONFIGURATION_ERROR"}:
        commands = [["{python}", "-m", "pip", "install", "-r", "requirements.txt"]]
        summary = "尝试安装 requirements.txt 后重跑"
        reason = "失败类型提示依赖缺失"
    else:
        commands = []
        summary = "当前失败类型没有安全的自动修复动作"
        reason = str(diagnosis.get("summary") or "")
    return {
        "summary": summary,
        "reason": reason,
        "commands": commands,
        "mode": "rule-fallback",
    }


async def llm_repair(
    settings: Settings,
    *,
    task: dict[str, Any],
    diagnosis: dict[str, Any],
    log_text: str,
    metrics: list[dict[str, Any]],
) -> dict[str, Any]:
    from .llm import DeepSeekDiagnostician

    model = DeepSeekDiagnostician(settings)
    system = (
        "你是科研代码复现修复器。根据失败信息输出 JSON 对象，字段为 summary、reason、"
        "commands。commands 是字符串数组的数组，每个命令的第一项必须固定为 "
        '"{python}"，且只能使用 `-m pip install ...`、`-m pytest ...` 这类可审计命令。'
        "不得建议 rm、delete、sudo、chmod、shutdown、eval、exec 或任意 Shell 重定向。"
        "没有安全修复动作时 commands 返回空数组。"
    )
    payload = {
        "task": {
            "title": task["title"],
            "repo_url": task["repo_url"],
            "expected_metrics": task.get("expected_metrics", {}),
        },
        "diagnosis": diagnosis,
        "metrics": metrics,
        "log_tail": _clip(log_text),
    }
    response = await model.model.ainvoke(
        [
            SystemMessage(content=system),
            HumanMessage(content=json.dumps(payload, ensure_ascii=False)),
        ]
    )
    result = _extract_json(_response_text(response))
    result["commands"] = validate_repair_commands(result.get("commands") or [])
    result["mode"] = "deepseek"
    return result


async def propose_repair(
    settings: Settings,
    llm: LLMClient,
    *,
    task: dict[str, Any],
    diagnosis: dict[str, Any],
    log_text: str,
    metrics: list[dict[str, Any]],
) -> dict[str, Any]:
    if llm.mode == "deepseek":
        try:
            result = await llm_repair(
                settings,
                task=task,
                diagnosis=diagnosis,
                log_text=log_text,
                metrics=metrics,
            )
            if result.get("commands"):
                return result
        except Exception:
            pass
    return rule_repair(diagnosis, metrics)
