# ============================================================
# Stage 1: Dependency Builder (Debian + uv -> /app/.venv)
# ============================================================
FROM python:3.12-slim-bookworm AS builder

COPY --from=ghcr.io/astral-sh/uv:latest /uv /bin/

ENV PYTHONDONTWRITEBYTECODE=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# ============================================================
# Stage 2: Minimal Runtime (No uv, No Node, Prebuilt static/)
# ============================================================
FROM python:3.12-slim-bookworm AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH" \
    DATAI_DATA_DIR=/app/data \
    DATAI_PROFILES_DIR=/app/data/profiles \
    DATAI_APP_DB=/app/data/app.db \
    DATAI_AUTH_ENABLED=true \
    DATAI_REQUIRE_LOGIN=true

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY --from=builder /app/.venv /app/.venv
COPY server.py main.py ./
COPY engine/ ./engine/
COPY routes/ ./routes/
COPY static/ ./static/

RUN mkdir -p /app/data/profiles /app/data/assets

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8000/api/health || exit 1

CMD ["uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8000"]
