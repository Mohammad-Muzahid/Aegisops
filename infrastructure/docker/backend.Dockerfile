# AegisOps API and investigation worker (same image; the worker runs `aegisops-worker`).
# Build from the repository root: docker build -f infrastructure/docker/backend.Dockerfile .
FROM ghcr.io/astral-sh/uv:0.12.24 AS uv

FROM python:3.12-slim AS build
COPY --from=uv /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
# dependencies first (cached while only source changes)
COPY pyproject.toml uv.lock .python-version ./
COPY backend/pyproject.toml backend/
COPY mcp/pyproject.toml mcp/
RUN uv sync --frozen --no-dev --package aegisops --no-install-workspace
COPY backend backend
COPY mcp mcp
RUN uv sync --frozen --no-dev --package aegisops --no-editable

FROM python:3.12-slim
# git: the software-engineering tools read repository history
RUN apt-get update && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 10001 --create-home aegis \
    && git config --system --add safe.directory /workspace \
    && git config --system --add safe.directory /workspace/data/sim-repo
# semgrep: the Security page; its own environment, so its pins never touch ours
RUN python -m venv /opt/semgrep && /opt/semgrep/bin/pip install --no-cache-dir semgrep==1.189.0 \
    && ln -s /opt/semgrep/bin/semgrep /usr/local/bin/semgrep
WORKDIR /app
COPY --from=build /app/.venv /app/.venv
COPY backend/alembic.ini backend/alembic.ini
COPY backend/migrations backend/migrations
COPY docs/runbooks docs/runbooks
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    AEGISOPS_API_HOST=0.0.0.0 AEGISOPS_ENVIRONMENT=production AEGISOPS_APP_REPO=
USER aegis
EXPOSE 8100
HEALTHCHECK --interval=15s --timeout=3s --retries=5 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8100/health', timeout=2)"]
CMD ["uvicorn", "aegisops.main:app", "--host", "0.0.0.0", "--port", "8100", "--workers", "2", "--proxy-headers"]
