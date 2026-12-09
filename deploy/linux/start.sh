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
source .env.production
set +a

nohup .venv/bin/uvicorn app.main:app \
  --app-dir backend \
  --host "${REPRODUTY_HOST:-0.0.0.0}" \
  --port "${REPRODUTY_PORT:-8787}" \
  > data/reproduty.log 2>&1 &
echo "$!" > data/reproduty.pid

sleep 2
if ! kill -0 "$(cat data/reproduty.pid)" 2>/dev/null; then
  tail -n 80 data/reproduty.log >&2 || true
  exit 1
fi

printf 'ReproDuty 已启动，PID=%s\n' "$(cat data/reproduty.pid)"
printf '健康检查：http://127.0.0.1:${REPRODUTY_PORT:-8787}/api/health\n'
printf '日志：%s/data/reproduty.log\n' "$ROOT"
