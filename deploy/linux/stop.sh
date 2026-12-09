#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PID_FILE="$ROOT/data/reproduty.pid"
if [[ ! -f "$PID_FILE" ]]; then
  printf 'ReproDuty 未运行\n'
  exit 0
fi
PID="$(cat "$PID_FILE")"
if kill -0 "$PID" 2>/dev/null; then
  kill "$PID"
fi
rm -f "$PID_FILE"
printf 'ReproDuty 已停止\n'
