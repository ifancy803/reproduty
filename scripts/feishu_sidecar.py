from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import hmac
import json
import os
import signal
import sqlite3
import sys
import time
import traceback
from pathlib import Path
from typing import Any

import httpx


DATA_DIR = Path(os.getenv("REPRODUTY_SIDECAR_DATA_DIR", "/app/data"))
DB_PATH = DATA_DIR / "reproduty.db"
BACKEND_URL = os.getenv("REPRODUTY_SIDECAR_BACKEND_URL", "http://127.0.0.1:8787")
LOCK_PATH = DATA_DIR / "feishu-sidecar.lock"
LOG_PATH = DATA_DIR / "feishu-sidecar.log"
COOKIE_PATH = DATA_DIR / "feishu-sidecar-session"
PROJECT_ROOT = Path(__file__).resolve().parents[1]


def log(message: str) -> None:
    timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
    line = f"{timestamp} {message}\n"
    print(line, end="", flush=True)
    try:
        with LOG_PATH.open("a", encoding="utf-8") as handle:
            handle.write(line)
    except OSError:
        pass


def runtime_env() -> dict[str, str]:
    """Read container settings without exposing secrets in task metadata."""
    values = dict(os.environ)
    for name in (".env.production", ".env"):
        path = PROJECT_ROOT / name
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for raw in lines:
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            values.setdefault(key.strip(), value.strip())
    try:
        raw = Path("/proc/1/environ").read_bytes()
    except OSError:
        raw = b""
    for item in raw.split(b"\0"):
        if b"=" not in item:
            continue
        key, value = item.split(b"=", 1)
        values.setdefault(
            key.decode("utf-8", errors="replace"),
            value.decode("utf-8", errors="replace"),
        )
    return values


RUNTIME_ENV = runtime_env()
SIDECAR_TOKEN = RUNTIME_ENV.get("REPRODUTY_ACCESS_TOKEN", "").strip()


def pack_session() -> tuple[str, str]:
    try:
        cookie_name, cookie_value = COOKIE_PATH.read_text(encoding="utf-8").strip().split(
            "=", 1
        )
    except (OSError, ValueError):
        cookie_name = ""
        cookie_value = ""
    if cookie_name and cookie_value:
        return cookie_name, cookie_value

    secret = RUNTIME_ENV.get("REPRODUTY_SESSION_SECRET", "").strip()
    tenant_key = next(
        (
            item.strip()
            for item in RUNTIME_ENV.get("FEISHU_ALLOWED_TENANT_KEYS", "").split(",")
            if item.strip()
        ),
        "",
    )
    admin_open_id = next(
        (
            item.strip()
            for item in RUNTIME_ENV.get("REPRODUTY_ADMIN_OPEN_IDS", "").split(",")
            if item.strip()
        ),
        "",
    )
    if not admin_open_id:
        admin_open_id = RUNTIME_ENV.get("REPRODUTY_GUIDE_USER_OPEN_ID", "").strip()
    if not secret or not tenant_key or not admin_open_id:
        missing = [
            name
            for name, value in (
                ("REPRODUTY_SESSION_SECRET", secret),
                ("FEISHU_ALLOWED_TENANT_KEYS", tenant_key),
                (
                    "REPRODUTY_ADMIN_OPEN_IDS/REPRODUTY_GUIDE_USER_OPEN_ID",
                    admin_open_id,
                ),
            )
            if not value
        ]
        raise RuntimeError("sidecar missing configuration: " + ", ".join(missing))
    if not SIDECAR_TOKEN:
        raise RuntimeError("sidecar missing configuration: REPRODUTY_ACCESS_TOKEN")
    payload = {
        "v": 1,
        "exp": int(time.time()) + 3600,
        "open_id": admin_open_id,
        "name": "Feishu sidecar",
        "avatar_url": "",
        "tenant_key": tenant_key,
    }
    body = base64.urlsafe_b64encode(
        json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    ).rstrip(b"=")
    signature = base64.urlsafe_b64encode(
        hmac.new(secret.encode("utf-8"), body, hashlib.sha256).digest()
    ).rstrip(b"=")
    cookie_name = RUNTIME_ENV.get("REPRODUTY_SESSION_COOKIE", "reproduty_session")
    return cookie_name, f"{body.decode()}.{signature.decode()}"


def claim_message(message_id: str) -> bool:
    with sqlite3.connect(DB_PATH, timeout=30) as connection:
        cursor = connection.execute(
            "INSERT OR IGNORE INTO feishu_messages(message_id, processed_at) VALUES (?, ?)",
            (message_id, time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())),
        )
        connection.commit()
        return cursor.rowcount == 1


def release_message(message_id: str) -> None:
    with sqlite3.connect(DB_PATH, timeout=30) as connection:
        connection.execute(
            "DELETE FROM feishu_messages WHERE message_id = ?",
            (message_id,),
        )
        connection.commit()


def inbound_from_event(payload: dict[str, Any]) -> dict[str, str] | None:
    if payload.get("sender_type") == "bot":
        return None
    message_id = payload.get("message_id") or payload.get("id")
    chat_id = payload.get("chat_id")
    content = payload.get("content")
    sender_open_id = payload.get("sender_id")
    if (
        not isinstance(message_id, str)
        or not isinstance(chat_id, str)
        or not isinstance(content, str)
    ):
        return None
    return {
        "text": content,
        "chat_id": chat_id,
        "message_id": message_id,
        "sender_open_id": sender_open_id if isinstance(sender_open_id, str) else "",
    }


async def drain_stderr(process: asyncio.subprocess.Process) -> None:
    if process.stderr is None:
        return
    while line := await process.stderr.readline():
        text = line.decode("utf-8", errors="replace").strip()
        if text:
            log(f"lark-cli: {text[:500]}")


async def consume_once(cookie_name: str, cookie_value: str) -> None:
    command = [
        RUNTIME_ENV.get("REPRODUTY_LARK_CLI", "lark-cli"),
        "event",
        "consume",
        "im.message.receive_v1",
        "--as",
        "bot",
    ]
    process = await asyncio.create_subprocess_exec(
        *command,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stderr_task = asyncio.create_task(drain_stderr(process))
    log(f"event consumer started pid={process.pid}")
    try:
        assert process.stdout is not None
        async with httpx.AsyncClient(
            timeout=30,
            cookies={cookie_name: cookie_value},
        ) as client:
            while line := await process.stdout.readline():
                try:
                    payload = json.loads(line.decode("utf-8", errors="replace"))
                except json.JSONDecodeError:
                    log("ignored malformed event line")
                    continue
                inbound = inbound_from_event(payload)
                if inbound is None:
                    continue
                message_id = inbound["message_id"]
                if not claim_message(message_id):
                    log(f"duplicate message={message_id}")
                    continue
                try:
                    fresh_cookie_name, fresh_cookie_value = pack_session()
                    client.cookies.set(fresh_cookie_name, fresh_cookie_value)
                    response = await client.post(
                        f"{BACKEND_URL.rstrip('/')}/api/feishu/inbound",
                        json=inbound,
                        headers={"X-ReproDuty-Sidecar-Token": SIDECAR_TOKEN},
                    )
                    response.raise_for_status()
                    log(f"forwarded message={message_id}")
                except Exception:
                    release_message(message_id)
                    raise
    finally:
        if process.returncode is None:
            process.terminate()
            try:
                await asyncio.wait_for(process.wait(), timeout=5)
            except asyncio.TimeoutError:
                process.kill()
        stderr_task.cancel()


async def run_forever() -> None:
    cookie_name, cookie_value = pack_session()
    lock = LOCK_PATH.open("w")
    try:
        import fcntl

        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except (ImportError, BlockingIOError):
        log("another sidecar is already running")
        return

    stopping = asyncio.Event()
    loop = asyncio.get_running_loop()
    for signum in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(signum, stopping.set)
        except NotImplementedError:
            pass

    log("sidecar ready")
    while not stopping.is_set():
        try:
            consume = asyncio.create_task(consume_once(cookie_name, cookie_value))
            stop_task = asyncio.create_task(stopping.wait())
            done, _ = await asyncio.wait(
                {consume, stop_task},
                return_when=asyncio.FIRST_COMPLETED,
            )
            if stop_task in done:
                consume.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await consume
                break
            stop_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await stop_task
            await consume
        except asyncio.CancelledError:
            raise
        except Exception:
            log(traceback.format_exc(limit=8))
            try:
                await asyncio.wait_for(stopping.wait(), timeout=2)
            except asyncio.TimeoutError:
                pass
    log("sidecar stopped")


if __name__ == "__main__":
    try:
        asyncio.run(run_forever())
    except Exception:
        log(traceback.format_exc())
        sys.exit(1)
