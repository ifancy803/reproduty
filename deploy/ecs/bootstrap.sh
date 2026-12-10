#!/usr/bin/env bash
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/reproduty}"
SITE_ADDRESS="${SITE_ADDRESS:-}"
NODE_VERSION="${NODE_VERSION:-22.14.0}"
CADDY_VERSION="${CADDY_VERSION:-2.10.0}"

if [[ "$(id -u)" -ne 0 ]]; then
  printf '请使用 root 运行该脚本\n' >&2
  exit 1
fi
if [[ ! -f "$APP_DIR/.env.production" ]]; then
  printf '缺少 %s/.env.production\n' "$APP_DIR" >&2
  exit 1
fi
if [[ -z "$SITE_ADDRESS" ]]; then
  PUBLIC_IP="$(curl -fsS --max-time 10 https://api.ipify.org || true)"
  if [[ -z "$PUBLIC_IP" ]]; then
    printf '无法自动识别公网 IP，请设置 SITE_ADDRESS\n' >&2
    exit 1
  fi
  SITE_ADDRESS="reproduty.${PUBLIC_IP}.sslip.io"
fi

log() {
  printf '[ReproDuty ECS] %s\n' "$*"
}

log "安装系统依赖"
dnf install -y ca-certificates curl git tar xz python3 python3-pip

log "安装 Node.js ${NODE_VERSION}"
NODE_ROOT="/usr/local/lib/nodejs/node-v${NODE_VERSION}-linux-x64"
if [[ ! -x "$NODE_ROOT/bin/node" ]]; then
  NODE_ARCHIVE="/tmp/node-v${NODE_VERSION}-linux-x64.tar.xz"
  curl -fL --retry 3 \
    "https://npmmirror.com/mirrors/node/v${NODE_VERSION}/node-v${NODE_VERSION}-linux-x64.tar.xz" \
    -o "$NODE_ARCHIVE"
  mkdir -p /usr/local/lib/nodejs
  tar -xJf "$NODE_ARCHIVE" -C /usr/local/lib/nodejs
fi
ln -sfn "$NODE_ROOT/bin/node" /usr/local/bin/node
ln -sfn "$NODE_ROOT/bin/npm" /usr/local/bin/npm
ln -sfn "$NODE_ROOT/bin/npx" /usr/local/bin/npx

log "安装 lark-cli"
if [[ ! -x /usr/local/bin/lark-cli ]]; then
  NPM_CONFIG_REGISTRY=https://registry.npmmirror.com \
    "$NODE_ROOT/bin/npm" install -g @larksuite/cli@1.0.100
  ln -sfn "$NODE_ROOT/bin/lark-cli" /usr/local/bin/lark-cli
fi

log "创建 Python 环境"
if command -v python3.11 >/dev/null 2>&1; then
  PYTHON_BIN="$(command -v python3.11)"
elif command -v python3.12 >/dev/null 2>&1; then
  PYTHON_BIN="$(command -v python3.12)"
elif dnf install -y python3.11 python3.11-pip >/dev/null 2>&1 &&
  command -v python3.11 >/dev/null 2>&1; then
  PYTHON_BIN="$(command -v python3.11)"
else
  MINICONDA_DIR="/opt/miniconda3"
  if [[ ! -x "$MINICONDA_DIR/bin/python" ]]; then
    MINICONDA_INSTALLER="/tmp/miniconda3.sh"
    curl -fL --retry 3 \
      "https://mirrors.tuna.tsinghua.edu.cn/anaconda/miniconda/Miniconda3-py311_24.11.1-0-Linux-x86_64.sh" \
      -o "$MINICONDA_INSTALLER"
    bash "$MINICONDA_INSTALLER" -b -p "$MINICONDA_DIR"
  fi
  PYTHON_BIN="$MINICONDA_DIR/bin/python"
fi
"$PYTHON_BIN" -m venv "$APP_DIR/.venv"
PIP_INDEX_URL="${PIP_INDEX_URL:-https://pypi.tuna.tsinghua.edu.cn/simple}" \
  "$APP_DIR/.venv/bin/python" -m pip install --upgrade pip setuptools wheel
PIP_INDEX_URL="${PIP_INDEX_URL:-https://pypi.tuna.tsinghua.edu.cn/simple}" \
  "$APP_DIR/.venv/bin/python" -m pip install "$APP_DIR/backend"

log "初始化飞书 CLI（不输出 Secret）"
set -a
# shellcheck disable=SC1091
source "$APP_DIR/.env.production"
set +a
if [[ -n "${FEISHU_APP_ID:-}" && -n "${FEISHU_APP_SECRET:-}" ]]; then
  printf '%s' "$FEISHU_APP_SECRET" |
    /usr/local/bin/lark-cli config init \
      --app-id "$FEISHU_APP_ID" \
      --app-secret-stdin \
      --brand feishu
else
  printf '警告：FEISHU_APP_ID 或 FEISHU_APP_SECRET 为空，飞书事件桥不会工作\n' >&2
fi

log "安装 Caddy"
if [[ ! -x /usr/local/bin/caddy ]]; then
  if dnf install -y caddy >/dev/null 2>&1 && [[ -x /usr/bin/caddy ]]; then
    ln -sfn /usr/bin/caddy /usr/local/bin/caddy
  else
    CADDY_ARCHIVE="/tmp/caddy_${CADDY_VERSION}_linux_amd64.tar.gz"
    curl -fL --retry 3 \
      "https://github.com/caddyserver/caddy/releases/download/v${CADDY_VERSION}/caddy_${CADDY_VERSION}_linux_amd64.tar.gz" \
      -o "$CADDY_ARCHIVE"
    tar -xzf "$CADDY_ARCHIVE" -C /usr/local/bin caddy
    chmod +x /usr/local/bin/caddy
  fi
fi
id caddy >/dev/null 2>&1 || useradd --system --home /var/lib/caddy --shell /sbin/nologin caddy
mkdir -p /etc/caddy /var/lib/caddy
chown -R caddy:caddy /var/lib/caddy
cat > /etc/caddy/Caddyfile <<EOF
{
    # The instance already has an application on :80. Keep Caddy's redirect
    # listener on a private port and acquire the certificate via TLS-ALPN on :443.
    http_port 8080
    https_port 443
}

https://${SITE_ADDRESS} {
    encode zstd gzip
    reverse_proxy 127.0.0.1:8787
    log {
        output discard
    }
    header {
        Strict-Transport-Security "max-age=31536000; includeSubDomains"
        X-Content-Type-Options "nosniff"
        Referrer-Policy "strict-origin-when-cross-origin"
    }
}
EOF

log "安装 systemd 服务"
mkdir -p "$APP_DIR/data/reports" "$APP_DIR/data/workspaces"
sed -i 's/^REPRODUTY_FEISHU_BRIDGE_ENABLED=.*/REPRODUTY_FEISHU_BRIDGE_ENABLED=false/' \
  "$APP_DIR/.env.production"
install -m 0644 "$APP_DIR/deploy/ecs/reproduty.service" /etc/systemd/system/reproduty.service
install -m 0644 "$APP_DIR/deploy/ecs/reproduty-feishu.service" /etc/systemd/system/reproduty-feishu.service
install -m 0644 "$APP_DIR/deploy/ecs/reproduty-lark-auth-refresh.service" /etc/systemd/system/reproduty-lark-auth-refresh.service
install -m 0644 "$APP_DIR/deploy/ecs/reproduty-lark-auth-refresh.timer" /etc/systemd/system/reproduty-lark-auth-refresh.timer
install -m 0644 "$APP_DIR/deploy/ecs/caddy.service" /etc/systemd/system/caddy.service
systemctl daemon-reload
systemctl enable reproduty.service reproduty-feishu.service caddy.service
systemctl enable --now reproduty-lark-auth-refresh.timer
systemctl restart reproduty.service reproduty-feishu.service caddy.service

log "等待服务健康检查"
for _ in $(seq 1 30); do
  if curl -fsS --max-time 3 http://127.0.0.1:8787/api/health >/dev/null; then
    break
  fi
  sleep 2
done

curl -fsS http://127.0.0.1:8787/api/health
printf '\n'
systemctl --no-pager --full status reproduty.service reproduty-feishu.service caddy.service | sed -n '1,80p'
printf '\n站点地址: https://%s\n' "$SITE_ADDRESS"
