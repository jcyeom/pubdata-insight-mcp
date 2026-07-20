"""Central configuration loaded from environment / .env."""
from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# Repo root = two levels up from this file (src/pubdata_mcp/config.py -> repo root).
REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = REPO_ROOT / "data"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(REPO_ROOT / ".env"),
        env_prefix="PUBDATA_",
        extra="ignore",
    )

    # data.go.kr service key. When empty, ingestion falls back to bundled mock data
    # so the whole pipeline runs end-to-end without a key.
    data_go_kr_key: str = ""

    # DuckDB file location.
    duckdb_path: Path = DATA_DIR / "pubdata.duckdb"

    # Built React SPA (Vite `dist/`). Served by the web app when present; the repo
    # root maps to /app inside the Docker image, so this resolves there too.
    frontend_dist: Path = REPO_ROOT / "frontend" / "dist"

    # Ollama host + model used by the agent host. The model MUST support tool calling
    # (qwen2.5 / llama3.1 / mistral). Note: gemma3 and the original llama3 do NOT.
    ollama_host: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:7b"

    # Safety limits enforced by the MCP server's SQL tool.
    max_rows: int = 1000
    query_timeout_s: float = 15.0

    # Observability: agent runs are appended here as JSONL (best-effort).
    trace_log_path: Path = DATA_DIR / "traces.jsonl"

    def ensure_dirs(self) -> None:
        self.duckdb_path.parent.mkdir(parents=True, exist_ok=True)


settings = Settings()
