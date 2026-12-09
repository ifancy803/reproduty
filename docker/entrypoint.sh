#!/bin/sh
set -eu

if [ -n "${FEISHU_APP_ID:-}" ] && [ -n "${FEISHU_APP_SECRET:-}" ]; then
  if [ ! -f "${HOME}/.lark-cli/config.json" ]; then
    printf '%s' "${FEISHU_APP_SECRET}" | \
      lark-cli config init \
        --app-id "${FEISHU_APP_ID}" \
        --app-secret-stdin \
        --brand feishu
  fi
fi

exec /app/.venv/bin/uvicorn app.main:app \
  --app-dir /app/backend \
  --host 0.0.0.0 \
  --port "${REPRODUTY_PORT:-8787}"
