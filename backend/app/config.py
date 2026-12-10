from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


_configured_root = os.getenv("REPRODUTY_PROJECT_ROOT", "").strip()
if _configured_root:
    PROJECT_ROOT = Path(_configured_root).expanduser().resolve()
elif (Path.cwd() / "backend" / "app").is_dir():
    PROJECT_ROOT = Path.cwd().resolve()
else:
    PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")


def _env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    project_root: Path
    data_dir: Path
    workspace_dir: Path
    report_dir: Path
    db_path: Path
    graph_db_path: Path
    host: str
    port: int
    public_base_url: str
    worker_enabled: bool
    feishu_bridge_enabled: bool
    worker_token: str
    lark_cli: str
    task_timeout_seconds: int
    max_log_bytes: int
    trusted_git_hosts: tuple[str, ...]
    allowed_executables: tuple[str, ...]
    repair_enabled: bool
    repair_max_attempts: int
    runner_mode: str
    runner_docker_image: str
    runner_resource_cpus: str
    runner_resource_memory_mb: int
    deepseek_api_key: str
    deepseek_base_url: str
    deepseek_model: str
    proactive_guide_enabled: bool
    guide_user_open_id: str
    guide_min_interval_hours: int
    access_token: str
    auth_mode: str
    session_secret: str
    llm_secret_key: str
    session_cookie: str
    session_max_age: int
    cookie_secure: bool
    feishu_app_id: str
    feishu_app_secret: str
    feishu_redirect_uri: str
    feishu_allowed_tenant_keys: tuple[str, ...]
    admin_open_ids: tuple[str, ...]
    acceptance_doc_enabled: bool
    acceptance_doc_folder_token: str
    acceptance_doc_folder_url: str
    acceptance_doc_timeout_seconds: int


def load_settings() -> Settings:
    data_dir = PROJECT_ROOT / "data"
    host = os.getenv("REPRODUTY_HOST", "127.0.0.1")
    port = int(os.getenv("REPRODUTY_PORT", "8787"))
    return Settings(
        project_root=PROJECT_ROOT,
        data_dir=data_dir,
        workspace_dir=data_dir / "workspaces",
        report_dir=data_dir / "reports",
        db_path=data_dir / "reproduty.db",
        graph_db_path=(
            PROJECT_ROOT / os.getenv("REPRODUTY_GRAPH_DB_PATH", "data/langgraph.db")
            if not Path(os.getenv("REPRODUTY_GRAPH_DB_PATH", "data/langgraph.db")).is_absolute()
            else Path(os.getenv("REPRODUTY_GRAPH_DB_PATH", "data/langgraph.db"))
        ),
        host=host,
        port=port,
        public_base_url=os.getenv("REPRODUTY_PUBLIC_BASE_URL", "").rstrip("/")
        or f"http://{host}:{port}",
        worker_enabled=_env_bool("REPRODUTY_WORKER_ENABLED", True),
        feishu_bridge_enabled=_env_bool("REPRODUTY_FEISHU_BRIDGE_ENABLED", False),
        worker_token=os.getenv("REPRODUTY_WORKER_TOKEN", "").strip(),
        lark_cli=os.getenv("REPRODUTY_LARK_CLI", "lark-cli"),
        task_timeout_seconds=int(os.getenv("REPRODUTY_TASK_TIMEOUT_SECONDS", "60")),
        max_log_bytes=int(os.getenv("REPRODUTY_MAX_LOG_BYTES", "131072")),
        trusted_git_hosts=tuple(
            host.strip().lower()
            for host in os.getenv(
                "REPRODUTY_TRUSTED_GIT_HOSTS", "github.com,gitee.com"
            ).split(",")
            if host.strip()
        ),
        allowed_executables=tuple(
            name.strip().lower()
            for name in os.getenv(
                "REPRODUTY_ALLOWED_EXECUTABLES",
                "python,python.exe,python3,python3.exe,pytest,pytest.exe,node,node.exe",
            ).split(",")
            if name.strip()
        ),
        repair_enabled=_env_bool("REPRODUTY_REPAIR_ENABLED", True),
        repair_max_attempts=int(os.getenv("REPRODUTY_REPAIR_MAX_ATTEMPTS", "3")),
        runner_mode=os.getenv("REPRODUTY_RUNNER_MODE", "local").strip().lower(),
        runner_docker_image=os.getenv(
            "REPRODUTY_RUNNER_DOCKER_IMAGE",
            "python:3.12-slim",
        ),
        runner_resource_cpus=os.getenv("REPRODUTY_RUNNER_RESOURCE_CPUS", "").strip(),
        runner_resource_memory_mb=int(os.getenv("REPRODUTY_RUNNER_RESOURCE_MEMORY_MB", "0")),
        deepseek_api_key=os.getenv("DEEPSEEK_API_KEY", ""),
        deepseek_base_url=os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com").rstrip(
            "/"
        ),
        deepseek_model=os.getenv("DEEPSEEK_MODEL", "deepseek-chat"),
        proactive_guide_enabled=_env_bool("REPRODUTY_PROACTIVE_GUIDE_ENABLED", True),
        guide_user_open_id=os.getenv("REPRODUTY_GUIDE_USER_OPEN_ID", "").strip(),
        guide_min_interval_hours=int(os.getenv("REPRODUTY_GUIDE_MIN_INTERVAL_HOURS", "12")),
        access_token=os.getenv("REPRODUTY_ACCESS_TOKEN", "").strip(),
        auth_mode=os.getenv("REPRODUTY_AUTH_MODE", "token").strip().lower(),
        session_secret=os.getenv("REPRODUTY_SESSION_SECRET", "").strip(),
        llm_secret_key=os.getenv("REPRODUTY_LLM_SECRET_KEY", "").strip(),
        session_cookie=os.getenv("REPRODUTY_SESSION_COOKIE", "reproduty_session"),
        session_max_age=int(os.getenv("REPRODUTY_SESSION_MAX_AGE", "43200")),
        cookie_secure=_env_bool("REPRODUTY_COOKIE_SECURE", False),
        feishu_app_id=os.getenv("FEISHU_APP_ID", "").strip(),
        feishu_app_secret=os.getenv("FEISHU_APP_SECRET", "").strip(),
        feishu_redirect_uri=os.getenv("FEISHU_REDIRECT_URI", "").strip(),
        feishu_allowed_tenant_keys=tuple(
            key.strip()
            for key in os.getenv("FEISHU_ALLOWED_TENANT_KEYS", "").split(",")
            if key.strip()
        ),
        admin_open_ids=tuple(
            open_id.strip()
            for open_id in os.getenv("REPRODUTY_ADMIN_OPEN_IDS", "").split(",")
            if open_id.strip()
        ),
        acceptance_doc_enabled=_env_bool("REPRODUTY_ACCEPTANCE_DOC_ENABLED", False),
        acceptance_doc_folder_token=os.getenv(
            "REPRODUTY_ACCEPTANCE_DOC_FOLDER_TOKEN", ""
        ).strip(),
        acceptance_doc_folder_url=os.getenv(
            "REPRODUTY_ACCEPTANCE_DOC_FOLDER_URL", ""
        ).strip(),
        acceptance_doc_timeout_seconds=int(
            os.getenv("REPRODUTY_ACCEPTANCE_DOC_TIMEOUT_SECONDS", "120")
        ),
    )


settings = load_settings()
