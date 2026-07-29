"""환경변수 / .env로부터 로드되는 중앙 설정."""
from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# 저장소 루트 = 이 파일에서 두 단계 위 (src/pubdata_mcp/config.py -> repo root).
REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = REPO_ROOT / "data"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(REPO_ROOT / ".env"),
        env_prefix="PUBDATA_",
        extra="ignore",
    )

    # data.go.kr 서비스 키. 비어 있으면 커넥터가 내장 mock 데이터로 폴백하므로
    # 키 없이도 파이프라인 전체가 end-to-end로 동작한다.
    data_go_kr_key: str = ""

    # DuckDB 파일 위치.
    duckdb_path: Path = DATA_DIR / "pubdata.duckdb"

    # 빌드된 React SPA (Vite `dist/`). 존재하면 웹 앱이 이를 서빙한다; Docker 이미지
    # 내부에서는 저장소 루트가 /app으로 매핑되므로 여기서도 동일하게 resolve된다.
    frontend_dist: Path = REPO_ROOT / "frontend" / "dist"

    # 에이전트 호스트가 사용하는 Ollama host + model. 모델은 반드시 tool calling을
    # 지원해야 한다 (qwen2.5 / llama3.1 / mistral). gemma3와 구 llama3는 미지원임에 유의.
    ollama_host: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:7b"

    # MCP 서버의 SQL 툴이 강제하는 안전 한계값.
    max_rows: int = 1000
    query_timeout_s: float = 15.0

    # Observability: 에이전트 실행 기록이 여기에 JSONL로 append된다 (best-effort).
    trace_log_path: Path = DATA_DIR / "traces.jsonl"

    def ensure_dirs(self) -> None:
        self.duckdb_path.parent.mkdir(parents=True, exist_ok=True)


settings = Settings()
