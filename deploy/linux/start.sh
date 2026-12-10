#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

if [[ ! -x .venv/bin/uvicorn ]]; then
  printf '请先运行 deploy/linux/install.sh\n' >&2
  exit 1
fi
if [[ ! -f .env.production ]]; then
  printf '缺少 .env.production\n' >&2
  exit 1
fi

mkdir -p data/reports data/workspaces
if [[ -f data/reproduty.pid ]] && kill -0 "$(cat data/reproduty.pid)" 2>/dev/null; then
  printf 'ReproDuty 已在运行，PID=%s\n' "$(cat data/reproduty.pid)"
  exit 0
fi

set -a
# shellcheck disable=SC1091
source .env.production
set +a

# setsid 让服务脱离当前 SSH 会话，避免会话断开时被回收
setsid .venv/bin/uvicorn app.main:app \
  --app-dir backend \
  --host "${REPRODUTY_HOST:-0.0.0.0}" \
  --port "${REPRODUTY_PORT:-8787}" \
  </dev/null > data/reproduty.log 2>&1 &
PID="$!"

sleep 3
if ! kill -0 "$PID" 2>/dev/null; then
  printf 'ReproDuty 启动失败\n' >&2
  tail -n 80 data/reproduty.log >&2 || true
  exit 1
fi
echo "$PID" > data/reproduty.pid

printf 'ReproDuty 已启动，PID=%s（已脱离 SSH 会话）\n' "$PID"
printf '健康检查：http://127.0.0.1:%s/api/health\n' "${REPRODUTY_PORT:-8787}"
printf '日志：%s/data/reproduty.log\n' "$ROOT"
