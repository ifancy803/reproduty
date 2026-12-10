from __future__ import annotations

import asyncio
import json
from contextlib import AsyncExitStack
from typing import Any, TypedDict

from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from .config import Settings
from .consistency import consistency_summary, match_paper_spec, scan_repository
from .llm import (
    LLMClient,
    RuleBasedDiagnostician,
    get_llm,
    get_llm_for_profile,
)
from .provenance import build_provenance_manifest
from .reporting import extract_metrics, write_report
from .repair import propose_repair
from .runner import (
    LocalTrustedRunner,
    RunnerError,
    RunnerResult,
    RunnerSetupError,
    RunnerSmokeError,
)
from .service import (
    add_evidence,
    add_metric_observations,
    add_task_event,
    clear_metric_observations,
    finish_run,
    get_task,
    get_paper_spec,
    set_task_status,
    update_paper_spec,
    update_run_path,
    update_task_commit,
    update_task_detail,
)
from .state import TaskStatus
from .utils import redact_secrets, truncate_text, utc_now


class GraphState(TypedDict, total=False):
    task_id: str
    run_id: str
    skip_approval: bool
    approved: bool
    plan: dict[str, Any]
    output: str
    exit_code: int | None
    timed_out: bool
    duration_seconds: float | None
    environment_snapshot: dict[str, Any]
    metrics: list[dict[str, Any]]
    diagnosis: dict[str, Any]
    consistency: dict[str, Any]
    repair_count: int
    repair_setup_commands: list[list[str]]
    repair_plan: dict[str, Any]
    llm_profile_id: str | None
    final_status: str
    error: dict[str, Any]


class ReproGraph:
    def __init__(self, settings: Settings, llm: LLMClient | None = None):
        self.settings = settings
        self.llm = llm or get_llm(settings)
        self.runner = LocalTrustedRunner(settings)
        self._exit_stack = AsyncExitStack()
        self.checkpointer: AsyncSqliteSaver | None = None
        self.graph: Any = None

    async def setup(self) -> None:
        self.settings.graph_db_path.parent.mkdir(parents=True, exist_ok=True)
        self.checkpointer = await self._exit_stack.enter_async_context(
            AsyncSqliteSaver.from_conn_string(str(self.settings.graph_db_path))
        )
        self.graph = self._build().compile(checkpointer=self.checkpointer)

    async def close(self) -> None:
        await self._exit_stack.aclose()

    def _build(self) -> StateGraph:
        graph = StateGraph(GraphState)
        graph.add_node("plan", self._plan)
        graph.add_node("approval", self._approval)
        graph.add_node("cancel", self._cancel)
        graph.add_node("prepare", self._prepare)
        graph.add_node("execute", self._execute)
        graph.add_node("evaluate", self._evaluate)
        graph.add_node("diagnose", self._diagnose)
        graph.add_node("repair", self._repair)
        graph.add_node("finalize", self._finalize)

        graph.add_edge(START, "plan")
        graph.add_edge("plan", "approval")
        graph.add_conditional_edges(
            "approval",
            self._approval_route,
            {"prepare": "prepare", "cancel": "cancel"},
        )
        graph.add_edge("cancel", END)
        graph.add_edge("prepare", "execute")
        graph.add_edge("execute", "evaluate")
        graph.add_edge("evaluate", "diagnose")
        graph.add_edge("diagnose", "repair")
        graph.add_conditional_edges(
            "repair",
            self._repair_route,
            {"execute": "execute", "finalize": "finalize"},
        )
        graph.add_edge("finalize", END)
        return graph

    def _config(self, thread_id: str) -> dict[str, Any]:
        return {
            "configurable": {"thread_id": thread_id},
            "recursion_limit": 30,
        }

    async def initialize_task(self, task_id: str) -> None:
        if self.graph is None:
            raise RuntimeError("LangGraph 尚未初始化")
        await self.graph.ainvoke(
            {
                "task_id": task_id,
                "skip_approval": False,
                "llm_profile_id": self._current_profile_id(),
            },
            self._config(task_id),
        )

    async def resume_task(self, task: dict[str, Any], run_id: str) -> None:
        if self.graph is None:
            raise RuntimeError("LangGraph 尚未初始化")
        first_attempt = len(task.get("runs", [])) == 1
        if first_attempt:
            await self.graph.ainvoke(
                Command(resume={"approved": True, "run_id": run_id}),
                self._config(task["id"]),
            )
            return
        await self.graph.ainvoke(
            {
                "task_id": task["id"],
                "run_id": run_id,
                "skip_approval": True,
                "approved": True,
                "llm_profile_id": self._current_profile_id(),
            },
            self._config(f"{task['id']}:{run_id}"),
        )

    def _current_profile_id(self) -> str | None:
        try:
            from .service import get_active_llm_profile

            profile = get_active_llm_profile(self.settings)
            return str(profile["id"]) if profile else None
        except Exception:
            return None

    def _llm_for(self, state: GraphState) -> LLMClient:
        profile_id = state.get("llm_profile_id")
        if profile_id:
            return get_llm_for_profile(self.settings, profile_id)
        return self.llm

    async def _plan(self, state: GraphState) -> dict[str, Any]:
        task = get_task(self.settings, state["task_id"])
        try:
            plan = await self._llm_for(state).plan(task)
        except Exception as exc:
            plan = await RuleBasedDiagnostician().plan(task)
            plan["fallback_reason"] = str(exc)
        steps = "；".join(plan.get("steps", [])[:3])
        add_task_event(
            self.settings,
            task["id"],
            "PLAN_READY",
            str(plan.get("summary") or "执行计划已生成"),
        )
        update_task_detail(
            self.settings,
            task["id"],
            f"计划已生成：{steps}" if steps else "执行计划已生成，等待确认",
        )
        return {"plan": plan}

    async def _approval(self, state: GraphState) -> dict[str, Any]:
        if state.get("skip_approval"):
            return {"approved": True, "run_id": state.get("run_id")}
        decision = interrupt(
            {
                "task_id": state["task_id"],
                "plan": state.get("plan", {}),
                "prompt": "确认执行该复现计划吗？",
            }
        )
        approved = bool(decision.get("approved", True)) if isinstance(decision, dict) else True
        run_id = decision.get("run_id") if isinstance(decision, dict) else None
        return {"approved": approved, "run_id": run_id}

    def _approval_route(self, state: GraphState) -> str:
        return "prepare" if state.get("approved") else "cancel"

    def _cancel(self, state: GraphState) -> dict[str, Any]:
        add_task_event(self.settings, state["task_id"], "PLAN_REJECTED", "用户未批准执行计划")
        return {}

    def _prepare(self, state: GraphState) -> dict[str, Any]:
        task = get_task(self.settings, state["task_id"])
        run_id = state.get("run_id")
        if not run_id:
            raise RuntimeError("人工确认结果缺少 run_id")
        set_task_status(
            self.settings,
            task["id"],
            TaskStatus.RUNNING,
            "开始执行复现命令",
            "依赖与命令正在受控本地执行器中运行",
        )
        add_task_event(
            self.settings,
            task["id"],
            "EXECUTION_STARTED",
            f"执行尝试 {max(len(task['runs']), 1)} 已启动",
        )
        return {"run_id": run_id}

    async def _execute(self, state: GraphState) -> dict[str, Any]:
        task = get_task(self.settings, state["task_id"])
        assert state.get("run_id")
        run_task = dict(task)
        run_task["setup_commands"] = [
            *task.get("setup_commands", []),
            *state.get("repair_setup_commands", []),
        ]
        try:
            result: RunnerResult = await asyncio.to_thread(
                self.runner.run, run_task, state["run_id"]
            )
        except RunnerSetupError as exc:
            if exc.runner_result.commit_sha:
                update_task_commit(
                    self.settings,
                    task["id"],
                    exc.runner_result.commit_sha,
                )
            update_run_path(self.settings, state["run_id"], exc.runner_result.workspace)
            consistency = await self._check_consistency(
                state["run_id"],
                task["id"],
                exc.runner_result.workspace / "repository",
            )
            output = exc.command_result.output or "依赖安装失败"
            add_evidence(
                self.settings,
                state["run_id"],
                "SETUP_LOG",
                truncate_text(redact_secrets(output), self.settings.max_log_bytes),
            )
            return {
                "output": output,
                "exit_code": exc.command_result.exit_code,
                "timed_out": exc.command_result.timed_out,
                "duration_seconds": exc.command_result.duration_seconds,
                "environment_snapshot": exc.runner_result.environment_snapshot,
                "error": {"kind": "SETUP_FAILED", "message": str(exc)},
                "consistency": consistency,
            }
        except RunnerSmokeError as exc:
            if exc.runner_result.commit_sha:
                update_task_commit(
                    self.settings,
                    task["id"],
                    exc.runner_result.commit_sha,
                )
            update_run_path(self.settings, state["run_id"], exc.runner_result.workspace)
            consistency = await self._check_consistency(
                state["run_id"],
                task["id"],
                exc.runner_result.workspace / "repository",
            )
            output = exc.command_result.output or "冒烟验证失败"
            add_evidence(
                self.settings,
                state["run_id"],
                "SMOKE_LOG",
                truncate_text(redact_secrets(output), self.settings.max_log_bytes),
            )
            return {
                "output": output,
                "exit_code": exc.command_result.exit_code,
                "timed_out": exc.command_result.timed_out,
                "duration_seconds": exc.command_result.duration_seconds,
                "environment_snapshot": exc.runner_result.environment_snapshot,
                "error": {"kind": "SMOKE_FAILED", "message": str(exc)},
                "consistency": consistency,
            }
        except RunnerError as exc:
            add_evidence(self.settings, state["run_id"], "RUNNER_ERROR", str(exc))
            return {
                "output": str(exc),
                "exit_code": None,
                "timed_out": False,
                "duration_seconds": None,
                "environment_snapshot": {},
                "error": {"kind": "RUNNER_ERROR", "message": str(exc)},
            }
        except Exception as exc:
            add_evidence(
                self.settings,
                state["run_id"],
                "INTERNAL_ERROR",
                truncate_text(redact_secrets(str(exc)), self.settings.max_log_bytes),
            )
            return {
                "output": str(exc),
                "exit_code": None,
                "timed_out": False,
                "duration_seconds": None,
                "environment_snapshot": {},
                "error": {"kind": "INTERNAL_ERROR", "message": str(exc)},
            }

        if result.commit_sha:
            update_task_commit(self.settings, task["id"], result.commit_sha)
        update_run_path(self.settings, state["run_id"], result.workspace)
        manifest = await asyncio.to_thread(
            build_provenance_manifest,
            result.workspace / "repository",
            commit_sha=result.commit_sha,
            task=task,
            runner_mode=self.settings.runner_mode,
            resource={
                "cpus": self.settings.runner_resource_cpus or None,
                "memory_mb": self.settings.runner_resource_memory_mb or None,
            },
        )
        add_evidence(
            self.settings,
            state["run_id"],
            "PROVENANCE_MANIFEST",
            json.dumps(manifest, ensure_ascii=False, indent=2),
        )
        if result.smoke_result is not None:
            add_evidence(
                self.settings,
                state["run_id"],
                "SMOKE_LOG",
                truncate_text(
                    redact_secrets(result.smoke_result.output or "[冒烟验证通过，无输出]"),
                    self.settings.max_log_bytes,
                ),
            )
        consistency = await self._check_consistency(
            state["run_id"],
            task["id"],
            result.workspace / "repository",
        )
        output = result.combined_output
        add_evidence(
            self.settings,
            state["run_id"],
            "RUN_LOG",
            truncate_text(redact_secrets(output or "[无输出]"), self.settings.max_log_bytes),
        )
        final = result.final
        return {
            "output": output,
            "exit_code": final.exit_code if final else None,
            "timed_out": final.timed_out if final else False,
            "duration_seconds": final.duration_seconds if final else None,
            "environment_snapshot": result.environment_snapshot,
            "error": {},
            "consistency": consistency,
        }

    async def _check_consistency(
        self,
        run_id: str,
        task_id: str,
        repository: Any,
    ) -> dict[str, Any]:
        payload = get_paper_spec(self.settings, task_id)
        if payload is None or not repository.is_dir():
            return {}
        scan = await asyncio.to_thread(scan_repository, repository)
        result = match_paper_spec(payload["spec"], scan)
        spec = payload["spec"]
        spec["requirements"] = result["requirements"]
        update_paper_spec(self.settings, task_id, spec)
        add_evidence(
            self.settings,
            run_id,
            "CONSISTENCY_CHECK",
            consistency_summary(result),
        )
        return result

    def _evaluate(self, state: GraphState) -> dict[str, Any]:
        task = get_task(self.settings, state["task_id"])
        set_task_status(
            self.settings,
            task["id"],
            TaskStatus.EVALUATING,
            "执行结束，正在比较论文指标",
            "正在解析输出并判断是否满足指标容差",
        )
        if state.get("error"):
            observations: list[dict[str, Any]] = []
        else:
            observations = extract_metrics(
                state.get("output", ""),
                task["expected_metrics"],
                task["metric_tolerances"],
            )
        clear_metric_observations(self.settings, state["run_id"])
        add_metric_observations(self.settings, state["run_id"], observations)
        return {"metrics": observations}

    async def _diagnose(self, state: GraphState) -> dict[str, Any]:
        task = get_task(self.settings, state["task_id"])
        error = state.get("error") or {}
        if error:
            # 环境/克隆/依赖类失败没有指标可诊断，直接按错误类型给结论，
            # 避免规则诊断器把“没跑起来”误判成“执行成功、指标满足容差”。
            kind = str(error.get("kind") or "INTERNAL_ERROR")
            message = str(error.get("message") or "执行未完成")
            suggestions = (
                [
                    "确认仓库地址与 commit 是否可访问",
                    "检查容器到 GitHub/Gitee 的网络连通性（git clone 是否可用）",
                    "确认启动命令能在受控解释器下执行",
                ]
                if kind in {"RUNNER_ERROR", "SETUP_FAILED", "INTERNAL_ERROR"}
                else ["检查后端日志与执行证据"]
            )
            diagnosis = {
                "category": kind,
                "confidence": 1.0,
                "summary": message[:500],
                "evidence_snippets": [],
                "suggestions": suggestions,
                "mode": "rule-fallback",
            }
            add_evidence(
                self.settings,
                state["run_id"],
                "DIAGNOSIS_EVIDENCE",
                f"{kind}: {message[:400]}",
            )
            return {"diagnosis": diagnosis}
        try:
            diagnosis = await self._llm_for(state).diagnose(
                task=task,
                exit_code=state.get("exit_code"),
                timed_out=bool(state.get("timed_out")),
                log_text=state.get("output", ""),
                metrics=state.get("metrics", []),
            )
        except Exception as exc:
            diagnosis = await RuleBasedDiagnostician().diagnose(
                task=task,
                exit_code=state.get("exit_code"),
                timed_out=bool(state.get("timed_out")),
                log_text=state.get("output", ""),
                metrics=state.get("metrics", []),
            )
            diagnosis["fallback_reason"] = str(exc)
        for snippet in diagnosis.get("evidence_snippets", [])[:5]:
            add_evidence(
                self.settings,
                state["run_id"],
                "DIAGNOSIS_EVIDENCE",
                str(snippet),
            )
        return {"diagnosis": diagnosis}

    async def _repair(self, state: GraphState) -> dict[str, Any]:
        task = get_task(self.settings, state["task_id"])
        attempts = int(state.get("repair_count", 0))
        diagnosis = state.get("diagnosis", {})
        error_kind = str((state.get("error") or {}).get("kind") or "")
        if not self.settings.repair_enabled or attempts >= self.settings.repair_max_attempts:
            return {}
        if error_kind and error_kind != "SETUP_FAILED":
            return {}
        plan = await propose_repair(
            self.settings,
            self._llm_for(state),
            task=task,
            diagnosis=diagnosis,
            log_text=state.get("output", ""),
            metrics=state.get("metrics", []),
        )
        commands = plan.get("commands") or []
        if not commands:
            return {}
        add_task_event(
            self.settings,
            task["id"],
            "REPAIR_ATTEMPT",
            f"第 {attempts + 1} 次自动修复：{plan.get('summary', '')}",
        )
        add_evidence(
            self.settings,
            state["run_id"],
            "REPAIR_PLAN",
            json.dumps(
                {
                    "attempt": attempts + 1,
                    "summary": plan.get("summary"),
                    "reason": plan.get("reason"),
                    "commands": commands,
                    "mode": plan.get("mode"),
                },
                ensure_ascii=False,
            ),
        )
        set_task_status(
            self.settings,
            task["id"],
            TaskStatus.RUNNING,
            f"执行自动修复（第 {attempts + 1} 次）",
            "修复命令已生成，正在重新执行",
        )
        return {
            "repair_count": attempts + 1,
            "repair_setup_commands": [
                *state.get("repair_setup_commands", []),
                *commands,
            ],
            "repair_plan": plan,
        }

    def _repair_route(self, state: GraphState) -> str:
        plan = state.get("repair_plan") or {}
        if (
            plan.get("commands")
            and int(state.get("repair_count", 0)) <= self.settings.repair_max_attempts
        ):
            return "execute"
        return "finalize"

    def _finalize(self, state: GraphState) -> dict[str, Any]:
        task = get_task(self.settings, state["task_id"])
        diagnosis = state.get("diagnosis", {})
        metrics = state.get("metrics", [])
        failed_metrics = any(not item["passed"] for item in metrics)
        if state.get("error") or state.get("timed_out") or state.get("exit_code") not in (0, None):
            target = TaskStatus.NEEDS_HUMAN
            message = "复现执行未完成，已转人工处理"
        elif failed_metrics:
            target = TaskStatus.FAILED
            message = "复现执行完成，但指标未通过容差"
        else:
            target = TaskStatus.SUCCEEDED
            message = "复现成功，指标满足容差"

        finish_run(
            self.settings,
            state["run_id"],
            state=target,
            exit_code=state.get("exit_code"),
            duration_seconds=state.get("duration_seconds"),
            failure_category=(
                None if diagnosis.get("category") == "NONE" else diagnosis.get("category")
            ),
            diagnosis=diagnosis,
            confidence=float(diagnosis.get("confidence", 0.5)),
            environment_snapshot=state.get("environment_snapshot"),
        )
        set_task_status(self.settings, task["id"], target, message)
        add_task_event(
            self.settings,
            task["id"],
            "REPRODUCTION_FINISHED",
            "执行证据与复现报告已归档"
            + (
                f"；自动修复尝试 {state.get('repair_count', 0)} 次"
                if state.get("repair_count")
                else ""
            ),
        )
        write_report(self.settings, get_task(self.settings, task["id"]))
        return {"final_status": target.value}
