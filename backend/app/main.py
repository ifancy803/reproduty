from __future__ import annotations

import asyncio
import contextlib
import hmac
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from .acceptance_docs import AcceptanceDocumentService
from .auth import AUTH_EXEMPT_PATHS, AuthUser, FeishuAuth, validate_auth_settings
from .config import settings
from .db import init_db
from .feishu import FeishuBridge, FeishuError, LarkCli, handle_feishu_message
from .feishu_cards import task_card_json
from .fixtures import FIXTURES
from .graph import ReproGraph
from .isolation import validate_runner_configuration
from .llm import active_llm_summary, get_llm, get_llm_for_profile
from .models import (
    ActionNote,
    FeishuInbound,
    LlmProfileCreate,
    LlmProfileUpdate,
    PaperAnalysisRequest,
    TaskCreate,
    WorkerCompleteRequest,
    WorkerStageUpdate,
)
from .paper import PaperError, PaperSource, build_paper_spec, fetch_paper, paper_spec_payload
from .permissions import can_view_task, is_admin_open_id, role_for_open_id
from .proactive import send_startup_guide_if_due
from .reporting import render_report
from .reporting import extract_metrics
from .service import (
    ServiceError,
    cancel_task,
    claim_next_task,
    complete_delegated_run,
    confirm_task,
    create_llm_profile,
    create_task,
    escalate_task,
    get_run_context,
    get_task,
    get_llm_profile,
    list_llm_profiles,
    get_paper_spec,
    list_tasks,
    overview,
    retry_task,
    save_paper_spec,
    set_active_llm_profile,
    update_llm_profile,
    update_delegated_stage,
)
from .state import TaskStatus
from .utils import ensure_directories, redact_secrets, truncate_text
from .worker import ReproWorker


@asynccontextmanager
async def lifespan(app: FastAPI):
    validate_auth_settings(settings)
    validate_runner_configuration(settings)
    ensure_directories(settings.data_dir, settings.workspace_dir, settings.report_dir)
    init_db(settings.db_path)
    repro_graph = ReproGraph(settings)
    await repro_graph.setup()
    worker = ReproWorker(settings, repro_graph)
    worker_task: asyncio.Task[None] | None = None
    bridge = FeishuBridge(settings)
    bridge_task: asyncio.Task[None] | None = None
    if settings.worker_enabled:
        worker_task = asyncio.create_task(worker.run_forever())
    if settings.feishu_bridge_enabled:
        bridge_task = asyncio.create_task(
            bridge.run_forever(
                lambda inbound: handle_feishu_message(settings, inbound, repro_graph)
            )
        )
    guide_task = asyncio.create_task(send_startup_guide_if_due(settings))
    app.state.repro_graph = repro_graph
    app.state.worker = worker
    app.state.bridge = bridge
    try:
        yield
    finally:
        worker.stop()
        if worker_task:
            worker_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await worker_task
        if bridge_task:
            await bridge.stop()
            bridge_task.cancel()
            with contextlib.suppress(asyncio.CancelledError, FeishuError):
                await bridge_task
        guide_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await guide_task
        await repro_graph.close()


app = FastAPI(title="复证 ReproDuty", version="0.1.0", lifespan=lifespan)
acceptance_docs = AcceptanceDocumentService(settings)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
feishu_auth = FeishuAuth(settings)


@app.middleware("http")
async def protect_remote_api(request: Request, call_next):
    path = request.url.path
    if path.startswith("/api/worker/"):
        supplied = request.headers.get("X-ReproDuty-Worker-Token", "")
        if (
            not settings.worker_token
            or not supplied
            or not hmac.compare_digest(settings.worker_token, supplied)
        ):
            return JSONResponse(status_code=403, content={"detail": "无效的 Worker 凭据"})
        request.state.worker_authenticated = True
        return await call_next(request)
    if path in AUTH_EXEMPT_PATHS or not path.startswith("/api/"):
        return await call_next(request)
    if settings.auth_mode == "feishu":
        user = feishu_auth.read_session(request)
        if user is None:
            return JSONResponse(status_code=401, content={"detail": "请使用飞书登录"})
        request.state.auth_user = user
    elif settings.auth_mode == "token":
        supplied = (
            request.headers.get("X-ReproDuty-Token")
            or request.query_params.get("token")
            or ""
        )
        if not settings.access_token or not hmac.compare_digest(
            settings.access_token, supplied
        ):
            return JSONResponse(status_code=403, content={"detail": "无效的访问令牌"})
        request.state.auth_user = AuthUser(
            open_id="local-token-user",
            name="本地用户",
            avatar_url="",
            tenant_key="local",
        )
    return await call_next(request)


def _service_call(function, *args, **kwargs):
    try:
        return function(*args, **kwargs)
    except ServiceError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _auth_user(request: Request) -> AuthUser:
    user = getattr(request.state, "auth_user", None)
    if user is None:
        raise HTTPException(status_code=401, detail="请先登录")
    return user


def _is_admin(user: AuthUser) -> bool:
    return is_admin_open_id(settings, user.open_id)


def _require_admin(request: Request) -> AuthUser:
    user = _auth_user(request)
    if not _is_admin(user):
        raise HTTPException(status_code=403, detail="该操作需要管理员权限")
    return user


def _require_task_access(
    request: Request,
    task_id: str,
    *,
    admin_only: bool = False,
) -> dict:
    user = _auth_user(request)
    admin = _is_admin(user)
    if admin_only and not admin:
        raise HTTPException(status_code=403, detail="该操作需要管理员权限")
    task = _service_call(get_task, settings, task_id)
    if not can_view_task(task, user.open_id, admin=admin):
        raise HTTPException(status_code=403, detail="无权访问该任务")
    return task


@app.get("/api/health")
def health():
    llm = get_llm(settings)
    return {
        "ok": True,
        "app": "ReproDuty",
        "llm_mode": llm.mode,
        "worker_enabled": settings.worker_enabled,
        "feishu_bridge_enabled": settings.feishu_bridge_enabled,
        "auth_mode": settings.auth_mode,
        "llm_profile": active_llm_summary(settings),
        "acceptance_docs": {
            "enabled": settings.acceptance_doc_enabled,
            "folder_configured": bool(settings.acceptance_doc_folder_token),
        },
    }


@app.post("/api/worker/claim")
def worker_claim():
    claimed = claim_next_task(settings)
    if claimed is None:
        return Response(status_code=204)
    task, run_id = claimed
    return {"task": task, "run_id": run_id}


@app.post("/api/worker/runs/{run_id}/stage")
def worker_stage(run_id: str, payload: WorkerStageUpdate):
    task, _ = _service_call(get_run_context, settings, run_id)
    updated = _service_call(
        update_delegated_stage,
        settings,
        run_id,
        TaskStatus(payload.status),
        payload.message,
        payload.detail,
    )
    return {"ok": True, "task_id": task["id"], "status": updated["status"]}


@app.post("/api/worker/runs/{run_id}/complete")
async def worker_complete(run_id: str, payload: WorkerCompleteRequest):
    task, _ = _service_call(get_run_context, settings, run_id)
    if task["status"] == TaskStatus.CANCELLED.value:
        return {"ok": True, "status": task["status"], "ignored": True}

    output = truncate_text(
        redact_secrets(payload.output),
        settings.max_log_bytes,
    )
    evidence = [
        {
            "kind": item.kind,
            "content": truncate_text(redact_secrets(item.content), settings.max_log_bytes),
            "locator": item.locator,
        }
        for item in payload.evidence
    ]
    if not any(item["kind"] == "RUN_LOG" for item in evidence):
        evidence.append(
            {
                "kind": "RUN_LOG",
                "content": output or "[部署端 Worker 无输出]",
                "locator": None,
            }
        )

    observations = (
        []
        if payload.error_kind
        else extract_metrics(
            output,
            task.get("expected_metrics") or {},
            task.get("metric_tolerances") or {},
        )
    )
    if payload.error_kind:
        diagnosis = {
            "category": payload.error_kind,
            "confidence": 1.0,
            "summary": (payload.error_message or payload.error_kind)[:500],
            "evidence_snippets": [],
            "suggestions": ["检查部署端 Worker 日志和本地运行环境"],
            "mode": "deployment-worker",
        }
    else:
        try:
            diagnosis = await get_llm(settings).diagnose(
                task=task,
                exit_code=payload.exit_code,
                timed_out=payload.timed_out,
                log_text=output,
                metrics=observations,
            )
        except Exception:
            from .llm import RuleBasedDiagnostician

            diagnosis = await RuleBasedDiagnostician().diagnose(
                task=task,
                exit_code=payload.exit_code,
                timed_out=payload.timed_out,
                log_text=output,
                metrics=observations,
            )

    failed_metrics = any(not item["passed"] for item in observations)
    if payload.error_kind or payload.timed_out or payload.exit_code not in (0, None):
        target = TaskStatus.NEEDS_HUMAN
    elif failed_metrics:
        target = TaskStatus.FAILED
    else:
        target = TaskStatus.SUCCEEDED

    final = _service_call(
        complete_delegated_run,
        settings,
        run_id,
        target=target,
        exit_code=payload.exit_code,
        duration_seconds=payload.duration_seconds,
        failure_category=(
            None
            if diagnosis.get("category") == "NONE"
            else str(diagnosis.get("category") or "REMOTE_WORKER_ERROR")
        ),
        diagnosis=diagnosis,
        confidence=float(diagnosis.get("confidence", 0.5)),
        environment_snapshot=payload.environment_snapshot,
        evidence=evidence,
        observations=observations,
        commit_sha=payload.commit_sha,
        output=output,
    )
    final = await acceptance_docs.ensure(final["id"])
    if final.get("feishu_chat_id"):
        try:
            await LarkCli(settings.lark_cli).send_card(
                final["feishu_chat_id"],
                task_card_json(settings, final),
                f"remote-done-{final['id'][-12:]}-{run_id[-12:]}"[:50],
            )
        except FeishuError:
            pass
    return {"ok": True, "status": final["status"]}


@app.get("/api/admin/llm/profiles")
def admin_llm_profiles(request: Request):
    _require_admin(request)
    profiles = list_llm_profiles(settings)
    return {
        "profiles": profiles,
        "active_profile_id": next(
            (item["id"] for item in profiles if item["is_active"]),
            None,
        ),
        "active": active_llm_summary(settings),
    }


@app.post("/api/admin/llm/profiles", status_code=201)
def admin_create_llm_profile(request: Request, payload: LlmProfileCreate):
    user = _require_admin(request)
    try:
        profile = create_llm_profile(
            settings,
            name=payload.name,
            provider=payload.provider,
            model=payload.model,
            base_url=payload.base_url,
            api_key=payload.api_key,
            temperature=payload.temperature,
            timeout_seconds=payload.timeout_seconds,
            enabled=payload.enabled,
            actor_open_id=user.open_id,
        )
        return _public_profile(profile)
    except ServiceError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.patch("/api/admin/llm/profiles/{profile_id}")
def admin_update_llm_profile(
    request: Request,
    profile_id: str,
    payload: LlmProfileUpdate,
):
    user = _require_admin(request)
    try:
        profile = update_llm_profile(
            settings,
            profile_id,
            name=payload.name,
            provider=payload.provider,
            model=payload.model,
            base_url=payload.base_url,
            api_key=payload.api_key,
            temperature=payload.temperature,
            timeout_seconds=payload.timeout_seconds,
            enabled=payload.enabled,
            actor_open_id=user.open_id,
        )
        return _public_profile(profile)
    except ServiceError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/api/admin/llm/profiles/{profile_id}/activate")
def admin_activate_llm_profile(request: Request, profile_id: str):
    user = _require_admin(request)
    try:
        return _public_profile(
            set_active_llm_profile(settings, profile_id, user.open_id)
        )
    except ServiceError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/api/admin/llm/profiles/{profile_id}/test")
async def admin_test_llm_profile(request: Request, profile_id: str):
    _require_admin(request)
    profile = get_llm_profile(settings, profile_id)
    if profile is None:
        raise HTTPException(status_code=404, detail="模型配置不存在")
    client = get_llm_for_profile(settings, profile)
    started = time.monotonic()
    try:
        reply = await client.ping()
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"模型连接测试失败：{exc}") from exc
    return {
        "ok": True,
        "mode": client.mode,
        "latency_seconds": round(time.monotonic() - started, 3),
        "reply": reply,
    }


def _public_profile(profile: dict) -> dict:
    return {key: value for key, value in profile.items() if key != "api_key_encrypted"}


@app.get("/api/auth/me")
def auth_me(request: Request):
    user = getattr(request.state, "auth_user", None)
    user_data = user.as_dict() if user else None
    if user_data is not None:
        user_data["role"] = role_for_open_id(settings, user.open_id)
    return {
        "authenticated": True,
        "auth_mode": settings.auth_mode,
        "user": user_data,
    }


@app.get("/api/auth/feishu/start")
def auth_feishu_start(return_to: str = "/"):
    return RedirectResponse(feishu_auth.authorization_url(return_to), status_code=302)


@app.get("/api/auth/feishu/callback")
async def auth_feishu_callback(request: Request):
    if request.query_params.get("error") == "access_denied":
        raise HTTPException(status_code=401, detail="用户取消了飞书授权")
    code = request.query_params.get("code")
    state = request.query_params.get("state")
    if not code or not state:
        raise HTTPException(status_code=400, detail="飞书回调缺少 code 或 state")
    return_to = feishu_auth.verify_state(state)
    user = await feishu_auth.exchange_code(code)
    response = RedirectResponse(return_to, status_code=302)
    feishu_auth.set_session_cookie(response, user)
    return response


@app.post("/api/auth/logout")
def auth_logout():
    response = JSONResponse({"ok": True})
    feishu_auth.clear_session_cookie(response)
    return response


@app.get("/api/fixtures")
def list_fixtures():
    return [
        {
            "key": key,
            "title": value["title"],
            "description": value["description"],
            "expected_metrics": value["expected_metrics"],
            "timeout_seconds": value["timeout_seconds"],
        }
        for key, value in FIXTURES.items()
    ]


@app.get("/api/tasks/{task_id}/paper")
def task_paper_spec(request: Request, task_id: str):
    _require_task_access(request, task_id)
    payload = get_paper_spec(settings, task_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="该任务尚未生成论文要求清单")
    return payload


@app.post("/api/tasks/{task_id}/paper")
async def analyze_task_paper(request: Request, task_id: str, payload: PaperAnalysisRequest):
    _require_task_access(request, task_id)
    if payload.paper_text:
        source = PaperSource(
            text=payload.paper_text.strip(),
            source_kind="text",
            paper_url=payload.paper_url or "",
            title="",
        )
    else:
        try:
            source = await fetch_paper(str(payload.paper_url))
        except PaperError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not source.text.strip():
        raise HTTPException(status_code=422, detail="未能从论文中提取到文本")
    spec, generated_by = await build_paper_spec(settings, source)
    stored = paper_spec_payload(
        source.paper_url or str(payload.paper_url or ""),
        source.source_kind,
        source.text,
        source.title or str(spec.get("title") or ""),
        spec,
        generated_by,
    )
    save_paper_spec(
        settings,
        task_id,
        paper_url=stored["paper_url"],
        paper_title=stored["paper_title"],
        source_kind=stored["source_kind"],
        source_text=stored["source_text"],
        spec=stored["spec"],
        generated_by=stored["generated_by"],
    )
    return stored


@app.post("/api/tasks", status_code=201)
async def create_new_task(payload: TaskCreate, request: Request):
    user = getattr(request.state, "auth_user", None)
    if user:
        payload.created_by_open_id = user.open_id
        payload.created_by_name = user.name
    task = _service_call(create_task, settings, payload)
    await app.state.repro_graph.initialize_task(task["id"])
    return _service_call(get_task, settings, task["id"])


@app.get("/api/tasks")
def get_tasks(request: Request, limit: int = 100):
    user = _auth_user(request)
    admin = _is_admin(user)
    return list_tasks(
        settings,
        max(1, min(limit, 500)),
        created_by_open_id=None if admin else user.open_id,
    )


@app.get("/api/tasks/{task_id}")
def get_task_detail(request: Request, task_id: str):
    return _require_task_access(request, task_id)


@app.post("/api/tasks/{task_id}/confirm")
def confirm(request: Request, task_id: str):
    _require_task_access(request, task_id)
    return _service_call(confirm_task, settings, task_id)


@app.post("/api/tasks/{task_id}/retry")
def retry(request: Request, task_id: str, note: ActionNote):
    _require_task_access(request, task_id, admin_only=True)
    return _service_call(retry_task, settings, task_id, note)


@app.post("/api/tasks/{task_id}/cancel")
async def cancel(request: Request, task_id: str, note: ActionNote):
    _require_task_access(request, task_id)
    cancelled = _service_call(cancel_task, settings, task_id, note)
    return await acceptance_docs.ensure(cancelled["id"])


@app.post("/api/tasks/{task_id}/acceptance-doc")
async def retry_acceptance_doc(request: Request, task_id: str):
    _require_task_access(request, task_id)
    if not settings.acceptance_doc_enabled:
        raise HTTPException(status_code=409, detail="验收文档功能未启用")
    result = await acceptance_docs.ensure(task_id, force=True)
    if result.get("acceptance_doc_status") == "FAILED":
        raise HTTPException(
            status_code=502,
            detail=result.get("acceptance_doc_error") or "验收文档生成失败",
        )
    return result


@app.post("/api/tasks/{task_id}/escalate")
def escalate(request: Request, task_id: str, note: ActionNote):
    _require_task_access(request, task_id, admin_only=True)
    return _service_call(escalate_task, settings, task_id, note)


@app.get("/api/runs/{run_id}/logs")
def run_logs(request: Request, run_id: str):
    user = _auth_user(request)
    admin = _is_admin(user)
    task_rows = list_tasks(
        settings,
        500,
        created_by_open_id=None if admin else user.open_id,
    )
    for task in task_rows:
        detail = get_task(settings, task["id"])
        for run in detail["runs"]:
            if run["id"] == run_id:
                return {
                    "run_id": run_id,
                    "evidence": run["evidence"],
                    "metrics": run["metrics"],
                }
    raise HTTPException(status_code=404, detail="运行记录不存在")


@app.get("/api/tasks/{task_id}/report", response_class=PlainTextResponse)
def task_report(request: Request, task_id: str):
    task = _require_task_access(request, task_id)
    return render_report(task)


@app.get("/api/metrics/overview")
def metrics_overview(request: Request):
    user = _auth_user(request)
    admin = _is_admin(user)
    return overview(
        settings,
        created_by_open_id=None if admin else user.open_id,
    )


@app.post("/api/feishu/inbound")
async def feishu_inbound(payload: FeishuInbound, request: Request):
    supplied = request.headers.get("X-ReproDuty-Sidecar-Token", "")
    if (
        not settings.access_token
        or not supplied
        or not hmac.compare_digest(settings.access_token, supplied)
    ):
        raise HTTPException(status_code=403, detail="无效的飞书 sidecar 凭据")
    await handle_feishu_message(settings, payload, app.state.repro_graph)
    return {"ok": True}


frontend_dist = settings.project_root / "frontend" / "dist"
if frontend_dist.is_dir():
    assets_dir = frontend_dist / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="frontend-assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API 路径不存在")
        candidate = (frontend_dist / full_path).resolve()
        if (
            full_path
            and candidate.is_relative_to(frontend_dist.resolve())
            and candidate.is_file()
        ):
            return FileResponse(candidate)
        return FileResponse(frontend_dist / "index.html")
