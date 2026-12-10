FROM node:22-bookworm-slim AS frontend-build

WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build


FROM node:22-bookworm-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    REPRODUTY_HOST=0.0.0.0 \
    REPRODUTY_PORT=8787 \
    REPRODUTY_LARK_CLI=lark-cli

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ca-certificates \
        curl \
        git \
        python3 \
        python3-pip \
        python3-venv \
    && npm install --global @larksuite/cli@1.0.100 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
RUN python3 -m venv /app/.venv

COPY backend/pyproject.toml /app/backend/pyproject.toml
COPY backend/app /app/backend/app
RUN /app/.venv/bin/pip install --no-cache-dir /app/backend

COPY fixtures /app/fixtures
COPY --from=frontend-build /app/frontend/dist /app/frontend/dist
COPY docker/entrypoint.sh /app/docker/entrypoint.sh
COPY scripts/feishu_sidecar.py /app/scripts/feishu_sidecar.py
RUN chmod +x /app/docker/entrypoint.sh \
    && mkdir -p /app/data/reports /app/data/workspaces /home/appuser/.lark-cli \
    && useradd --create-home --uid 10001 appuser \
    && chown -R appuser:appuser /app /home/appuser

USER appuser
EXPOSE 8787

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD /app/.venv/bin/python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8787/api/health', timeout=3)"

ENTRYPOINT ["/app/docker/entrypoint.sh"]
