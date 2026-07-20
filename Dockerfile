# pubdata-mcp web app image. Ollama is expected to run on the host (or another
# container); this image ships the ingest pipeline, MCP server, and web UI.

# --- Stage 1: build the React SPA -----------------------------------------
FROM node:20-slim AS frontend
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json* ./
RUN npm ci || npm install
COPY frontend/ ./
RUN npm run build            # -> /build/frontend/dist

# --- Stage 2: python app ---------------------------------------------------
FROM python:3.11-slim

# uv for fast, reproducible installs.
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

WORKDIR /app

# Install dependencies first (better layer caching).
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
RUN uv sync --frozen --no-dev

# Built SPA — config.py resolves frontend_dist to /app/frontend/dist (REPO_ROOT=/app).
COPY --from=frontend /build/frontend/dist ./frontend/dist

ENV PUBDATA_DUCKDB_PATH=/data/pubdata.duckdb \
    PUBDATA_OLLAMA_HOST=http://host.docker.internal:11434 \
    PATH="/app/.venv/bin:$PATH"

EXPOSE 8000
VOLUME ["/data"]

# Seed the mart on first boot if empty, then serve the web UI.
CMD ["sh", "-c", "test -f $PUBDATA_DUCKDB_PATH || (for r in 11680 11650 11440; do pubdata-ingest apt_trade --region $r; pubdata-ingest weather --region $r; pubdata-ingest air_quality --region $r; done); pubdata-web"]
