from __future__ import annotations

import json
import re
from dataclasses import replace
from typing import Any, Protocol

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI

from .config import Settings


class LLMClient(Protocol):
    @property
    def mode(self) -> str: ...

    async def plan(self, task: dict[str, Any]) -> dict[str, Any]: ...

    async def paper_spec(self, paper_text: str, title: str = "") -> dict[str, Any]: ...

    async def draft_task(
        self,
        *,
        text: str,
        repository_files: list[str],
        repository_context: dict[str, str],
        current: dict[str, Any],
        protected_fields: list[str],
    ) -> dict[str, Any]: ...

    async def ping(self) -> str: ...

    async def diagnose(
        self,
        *,
        task: dict[str, Any],
        exit_code: int | None,
        timed_out: bool,
        log_text: str,
        metrics: list[dict[str, Any]],
    ) -> dict[str, Any]: ...


def _clip(text: str, limit: int = 12000) -> str:
    return text if len(text) <= limit else text[:limit] + "\n[日志已截断]"


def _extract_json(text: str) -> dict[str, Any]:
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```(?:json)?\s*", "", stripped)
        stripped = re.sub(r"\s*```$", "", stripped)
    try:
        value = json.loads(stripped)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", stripped, re.DOTALL)
        if not match:
            raise
        value = json.loads(match.group(0))
    if not isinstance(value, dict):
        raise ValueError("模型未返回 JSON 对象")
    return value


def _response_text(response: Any) -> str:
    content = response.content
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and isinstance(item.get("text"), str):
                parts.append(item["text"])
        return "\n".join(parts)
    return str(content)


class RuleBasedDiagnostician:
    @property
    def mode(self) -> str:
        return "rule-fallback"

    async def plan(self, task: dict[str, Any]) -> dict[str, Any]:
        return {
            "summary": f"执行 {task['repo_url']} 的受控复现流程",
            "steps": [
                "准备独立任务工作区",
                f"执行命令：{' '.join(task['run_command'])}",
                "采集日志并解析预期指标",
                "比较论文指标与允许误差",
                "生成证据链和复现报告",
            ],
            "checks": [
                "仓库主机在白名单内",
                "命令不包含危险的 Shell 操作",
                "运行时间不超过限制",
            ],
            "mode": self.mode,
        }

    async def paper_spec(self, paper_text: str, title: str = "") -> dict[str, Any]:
        return {
            "title": title or "",
            "summary": "",
            "objective": "",
            "datasets": [],
            "requirements": [],
            "metrics": [],
            "assumptions": [],
            "risks": [],
        }

    async def draft_task(
        self,
        *,
        text: str,
        repository_files: list[str],
        repository_context: dict[str, str],
        current: dict[str, Any],
        protected_fields: list[str],
    ) -> dict[str, Any]:
        return {"mode": self.mode, "assumptions": [], "warnings": []}

    async def ping(self) -> str:
        raise RuntimeError("规则回退模式没有可测试的模型连接")

    async def diagnose(
        self,
        *,
        task: dict[str, Any],
        exit_code: int | None,
        timed_out: bool,
        log_text: str,
        metrics: list[dict[str, Any]],
    ) -> dict[str, Any]:
        lowered = log_text.lower()
        failed_metrics = [item for item in metrics if not item["passed"]]
        if timed_out:
            category = "TIMEOUT"
            confidence = 0.99
            summary = "任务超过配置时限，执行进程已被终止。"
            suggestions = ["确认运行时长是否合理", "检查是否在等待不可用的数据或服务"]
        elif "no module named" in lowered or "modulenotfounderror" in lowered:
            category = "DEPENDENCY_FAILURE"
            confidence = 0.97
            summary = "运行环境中缺少代码要求的 Python 依赖。"
            suggestions = ["补充 requirements 或安装命令", "核对 Python 版本和可选依赖"]
        elif failed_metrics:
            category = "METRIC_MISMATCH"
            confidence = 0.91
            summary = "程序执行完成，但至少一个指标超出允许误差。"
            suggestions = ["核对数据集版本与随机种子", "比较论文与仓库的预处理配置"]
        elif exit_code not in (0, None):
            category = "RUNTIME_ERROR"
            confidence = 0.78
            summary = f"程序以非零退出码 {exit_code} 结束。"
            suggestions = ["查看最后一段异常日志", "确认启动参数和数据路径"]
        elif failed_metrics:
            category = "METRIC_MISMATCH"
            confidence = 0.9
            summary = "复现结果未达到论文指标容差。"
            suggestions = ["核对数据和随机种子"]
        else:
            category = "NONE"
            confidence = 0.95
            summary = "执行成功，指标满足容差。"
            suggestions = []
        evidence = self._evidence(category, log_text)
        return {
            "category": category,
            "confidence": confidence,
            "summary": summary,
            "evidence_snippets": evidence,
            "suggestions": suggestions,
            "mode": self.mode,
        }

    @staticmethod
    def _evidence(category: str, log_text: str) -> list[str]:
        lines = [line.strip() for line in log_text.splitlines() if line.strip()]
        if not lines:
            return []
        if category == "DEPENDENCY_FAILURE":
            matches = [line for line in lines if "module" in line.lower()]
            return (matches or lines[-2:])[:3]
        if category == "TIMEOUT":
            return lines[-3:]
        return lines[-3:]


class DeepSeekDiagnostician:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.model = ChatOpenAI(
            model=settings.deepseek_model,
            api_key=settings.deepseek_api_key,
            base_url=settings.deepseek_base_url,
            temperature=0.1,
            timeout=30,
            max_retries=2,
        )

    @property
    def mode(self) -> str:
        return "deepseek"

    async def plan(self, task: dict[str, Any]) -> dict[str, Any]:
        system = (
            "你是科研代码复现规划器。根据任务信息输出 JSON 对象，字段为 summary、"
            "steps（字符串数组）、checks（字符串数组）。不得建议任意 Shell 命令、"
            "删除文件、提权或访问任务工作区之外的路径。"
        )
        data = {
            "title": task["title"],
            "repo_url": task["repo_url"],
            "commit_sha": task.get("commit_sha"),
            "setup_commands": task.get("setup_commands", []),
            "run_command": task.get("run_command", []),
            "expected_metrics": task.get("expected_metrics", {}),
            "timeout_seconds": task["timeout_seconds"],
        }
        response = await self.model.ainvoke(
            [
                SystemMessage(content=system),
                HumanMessage(content=json.dumps(data, ensure_ascii=False)),
            ]
        )
        result = _extract_json(_response_text(response))
        result["mode"] = self.mode
        return result

    async def paper_spec(self, paper_text: str, title: str = "") -> dict[str, Any]:
        system = (
            "你是科研论文复现分析器。根据论文文本输出 JSON 对象，字段必须是："
            "title（字符串）、summary（字符串）、objective（字符串）、"
            "datasets（数组，每项含 name/role/notes）、"
            "requirements（数组，每项含 id/kind/claim/section/notes，"
            "kind 只能取 METHOD、DATA、PROTOCOL、METRIC、REPRODUCIBILITY、CLAIM）、"
            "metrics（数组，每项含 name/value/tolerance/notes）、"
            "assumptions（数组，每项含 text/source）、risks（字符串数组）。"
            "要求必须原子化、可逐项在代码中核对；不得编造论文没有的内容；"
            "无法确认的数值用 null，并在 notes 中标注。"
        )
        data = {
            "title": title,
            "paper": _clip(paper_text),
        }
        response = await self.model.ainvoke(
            [
                SystemMessage(content=system),
                HumanMessage(content=json.dumps(data, ensure_ascii=False)),
            ]
        )
        result = _extract_json(_response_text(response))
        result["mode"] = self.mode
        return result

    async def draft_task(
        self,
        *,
        text: str,
        repository_files: list[str],
        repository_context: dict[str, str],
        current: dict[str, Any],
        protected_fields: list[str],
    ) -> dict[str, Any]:
        system = (
            "你是科研代码复现任务规划器。只根据用户描述和提供的公开仓库文件推断，"
            "不得编造论文指标。输出 JSON 对象，字段可为 title、paper_url、commit_sha、"
            "expected_metrics（对象，数值）、metric_tolerances（对象，非负数值）、"
            "setup_commands（字符串数组的数组）、run_command（字符串数组）、"
            "smoke_command（字符串数组）、timeout_seconds（10-900 整数）、"
            "missing_fields（字符串数组）、assumptions（字符串数组）、warnings（字符串数组）、"
            "mode（字符串）。运行命令首个参数只能使用 {python}、python、python3、pytest 或 node。"
            "用户明确提供的字段不得修改；无法确认的字段留空并写入 missing_fields。"
        )
        clipped_context = {
            name: _clip(content, 6000)
            for name, content in repository_context.items()
            if name in repository_files or name in {"README.md", "README.rst"}
        }
        prompt = {
            "user_request": text,
            "repository_files": repository_files,
            "repository_context": clipped_context,
            "current_fields": current,
            "protected_user_fields": protected_fields,
        }
        response = await self.model.ainvoke(
            [
                SystemMessage(content=system),
                HumanMessage(content=json.dumps(prompt, ensure_ascii=False)),
            ]
        )
        result = _extract_json(_response_text(response))
        result["mode"] = self.mode
        return result

    async def ping(self) -> str:
        response = await self.model.ainvoke([HumanMessage(content="只回复：ok")])
        return _response_text(response).strip()[:100] or "ok"

    async def diagnose(
        self,
        *,
        task: dict[str, Any],
        exit_code: int | None,
        timed_out: bool,
        log_text: str,
        metrics: list[dict[str, Any]],
    ) -> dict[str, Any]:
        prompt = {
            "task": {
                "title": task["title"],
                "repo_url": task["repo_url"],
                "commit_sha": task.get("commit_sha"),
                "expected_metrics": task.get("expected_metrics", {}),
                "run_command": task.get("run_command", []),
            },
            "execution": {
                "exit_code": exit_code,
                "timed_out": timed_out,
                "metrics": metrics,
            },
            "log_tail": _clip(log_text),
        }
        system = (
            "你是科研代码复现诊断器。只依据提供的执行信息判断，不得编造证据。"
            "只输出 JSON 对象，字段为 category、confidence、summary、"
            "evidence_snippets（字符串数组）、suggestions（字符串数组）。"
            "category 只能取 REPOSITORY_ERROR、DEPENDENCY_FAILURE、CONFIGURATION_ERROR、"
            "RUNTIME_ERROR、TIMEOUT、METRIC_MISMATCH、NONE。"
            "evidence_snippets 只能摘录日志中出现的原文片段。"
        )
        response = await self.model.ainvoke(
            [
                SystemMessage(content=system),
                HumanMessage(content=json.dumps(prompt, ensure_ascii=False)),
            ]
        )
        result = _extract_json(_response_text(response))
        result["mode"] = self.mode
        result.setdefault("confidence", 0.5)
        result.setdefault("summary", "模型未提供摘要")
        result.setdefault("evidence_snippets", [])
        result.setdefault("suggestions", [])
        return result


def get_llm(settings: Settings) -> LLMClient:
    try:
        from .service import get_active_llm_profile

        profile = get_active_llm_profile(settings)
        if profile:
            return get_llm_for_profile(settings, profile)
    except Exception:
        pass
    if settings.deepseek_api_key:
        return DeepSeekDiagnostician(settings)
    return RuleBasedDiagnostician()


def get_llm_for_profile(
    settings: Settings,
    profile: dict[str, Any] | str,
) -> LLMClient:
    from .crypto import decrypt_secret
    from .service import get_llm_profile

    if isinstance(profile, str):
        stored = get_llm_profile(settings, profile)
        if stored is None:
            return get_llm(settings)
        profile = stored
    if not profile.get("enabled"):
        return get_llm(settings)
    api_key = decrypt_secret(settings, str(profile.get("api_key_encrypted") or ""))
    if not api_key:
        return get_llm(settings)
    overridden = replace(
        settings,
        deepseek_api_key=api_key,
        deepseek_base_url=str(profile.get("base_url") or "").rstrip("/"),
        deepseek_model=str(profile.get("model") or "deepseek-chat"),
    )
    return DeepSeekDiagnostician(overridden)


def active_llm_summary(settings: Settings) -> dict[str, Any]:
    try:
        from .service import get_active_llm_profile

        profile = get_active_llm_profile(settings)
        if profile:
            return {
                "source": "profile",
                "profile_id": profile["id"],
                "name": profile["name"],
                "provider": profile["provider"],
                "model": profile["model"],
                "base_url": profile["base_url"],
                "api_key_hint": profile["api_key_hint"],
            }
    except Exception:
        pass
    if settings.deepseek_api_key:
        return {
            "source": "environment",
            "name": "DeepSeek（环境变量）",
            "provider": "deepseek",
            "model": settings.deepseek_model,
            "base_url": settings.deepseek_base_url,
            "api_key_hint": settings.deepseek_api_key[:4] + "…",
        }
    return {"source": "none", "name": "规则回退", "model": "rule-fallback"}
