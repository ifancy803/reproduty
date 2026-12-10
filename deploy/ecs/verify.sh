#!/usr/bin/env bash
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/reproduty}"
ENV_FILE="$APP_DIR/.env.production"

fail() {
  printf 'FAIL %s\n' "$*" >&2
  exit 1
}

ok() {
  printf 'OK   %s\n' "$*"
}

[[ "$(id -u)" -eq 0 ]] || fail "请使用 root 运行"
[[ -f "$ENV_FILE" ]] || fail "缺少 $ENV_FILE"
[[ "$(stat -c '%a' "$ENV_FILE")" == "600" ]] ||
  fail "$ENV_FILE 权限必须是 600"

set -a
# shellcheck disable=SC1090
source "$ENV_FILE"
set +a

for name in \
  REPRODUTY_PUBLIC_BASE_URL \
  REPRODUTY_SESSION_SECRET \
  FEISHU_APP_ID \
  FEISHU_APP_SECRET \
  FEISHU_REDIRECT_URI \
  FEISHU_ALLOWED_TENANT_KEYS \
  REPRODUTY_ACCESS_TOKEN; do
  [[ -n "${!name:-}" ]] || fail "环境变量 $name 为空"
done
ok "生产环境变量完整"

for service in reproduty reproduty-feishu caddy; do
  systemctl is-active --quiet "$service" || fail "$service 未运行"
  ok "$service 正在运行"
done

local_health="$(curl -fsS --max-time 10 http://127.0.0.1:8787/api/health)" ||
  fail "本机健康接口不可用"
LOCAL_HEALTH="$local_health" python3 - <<'PY'
import json
import os

payload = json.loads(os.environ["LOCAL_HEALTH"])
assert payload["ok"] is True
assert payload["auth_mode"] == "feishu"
assert payload["feishu_bridge_enabled"] is False
PY
ok "本机 API、飞书登录模式和事件 sidecar 隔离正常"

public_health="$(curl -fsS --max-time 20 \
  "${REPRODUTY_PUBLIC_BASE_URL%/}/api/health")" ||
  fail "公网 HTTPS 健康接口不可用"
PUBLIC_HEALTH="$public_health" python3 - <<'PY'
import json
import os

payload = json.loads(os.environ["PUBLIC_HEALTH"])
assert payload["ok"] is True
assert payload["auth_mode"] == "feishu"
PY
ok "公网 HTTPS 可访问"

printf '\n服务状态：\n'
systemctl --no-pager --full status \
  reproduty.service reproduty-feishu.service caddy.service |
  sed -n '1,80p'

printf '\n验证通过：%s\n' "$REPRODUTY_PUBLIC_BASE_URL"
