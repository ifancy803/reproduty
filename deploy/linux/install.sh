#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

log() {
  printf '[ReproDuty] %s\n' "$*"
}

pick_python() {
  local candidate
  for candidate in python3.12 python3.11 python3; do
    if command -v "$candidate" >/dev/null 2>&1 &&
      "$candidate" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)' >/dev/null 2>&1; then
      command -v "$candidate"
      return 0
    fi
  done
  return 1
}

PYTHON_BIN="${PYTHON_BIN:-}"
if [[ -z "$PYTHON_BIN" ]]; then
  PYTHON_BIN="$(pick_python || true)"
fi
if [[ -z "$PYTHON_BIN" ]]; then
  if command -v uv >/dev/null 2>&1; then
    UV_BIN="$(command -v uv)"
  elif [[ -x "$HOME/.local/bin/uv" ]]; then
    UV_BIN="$HOME/.local/bin/uv"
  else
    log "未找到 Python 3.11+，正在安装 uv..."
    curl -LsSf https://astral.sh/uv/install.sh | sh
    UV_BIN="$HOME/.local/bin/uv"
  fi
  "$UV_BIN" python install 3.11
  PYTHON_BIN="$("$UV_BIN" python find 3.11)"
fi

log "使用 Python: $PYTHON_BIN"
"$PYTHON_BIN" --version

if [[ ! -d .venv ]]; then
  "$PYTHON_BIN" -m venv .venv
fi
VENV_PYTHON="$ROOT/.venv/bin/python"

"$VENV_PYTHON" -m pip install --upgrade pip setuptools wheel
"$VENV_PYTHON" -m pip install ./backend

if [[ ! -f .env.production ]]; then
  ACCESS_TOKEN="$("$VENV_PYTHON" -c 'import secrets; print(secrets.token_urlsafe(32))')"
  SESSION_SECRET="$("$VENV_PYTHON" -c 'import secrets; print(secrets.token_urlsafe(48))')"
  PRIVATE_IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
  PRIVATE_IP="${PRIVATE_IP:-127.0.0.1}"
  sed \
    -e "s|^REPRODUTY_PUBLIC_BASE_URL=.*|REPRODUTY_PUBLIC_BASE_URL=http://${PRIVATE_IP}:8787|" \
    -e "s|^FEISHU_REDIRECT_URI=.*|FEISHU_REDIRECT_URI=http://${PRIVATE_IP}:8787/api/auth/feishu/callback|" \
    -e "s|^REPRODUTY_AUTH_MODE=.*|REPRODUTY_AUTH_MODE=token|" \
    -e "s|^REPRODUTY_COOKIE_SECURE=.*|REPRODUTY_COOKIE_SECURE=false|" \
    -e "s|^REPRODUTY_SESSION_SECRET=.*|REPRODUTY_SESSION_SECRET=${SESSION_SECRET}|" \
    -e "s|^REPRODUTY_ACCESS_TOKEN=.*|REPRODUTY_ACCESS_TOKEN=${ACCESS_TOKEN}|" \
    -e "s|^REPRODUTY_FEISHU_BRIDGE_ENABLED=.*|REPRODUTY_FEISHU_BRIDGE_ENABLED=false|" \
    .env.production.example > .env.production
  chmod 600 .env.production
  log "已创建 .env.production（当前为令牌模式，令牌写入文件，不在终端打印）"
fi

log "安装完成。启动命令：$ROOT/deploy/linux/start.sh"
