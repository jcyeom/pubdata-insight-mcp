<!-- Parent: ../AGENTS.md -->
<!-- Generated: 2026-07-20 | Updated: 2026-07-20 -->

# pubdata_mcp

## Purpose
애플리케이션 패키지 전체. 계층별 서브패키지(ingest → store → server → host → web/eval)와, 그 계층들이
공유하는 횡단 모듈(`config`, `catalog`, `observability`)로 구성됩니다. 데이터는 한 방향으로 흐릅니다:
커넥터가 수집 → 스토어가 DuckDB에 적재 → MCP 서버가 툴로 노출 → 호스트 에이전트가 툴콜 → 웹/CLI가 표시.

## Key Files

| File | Description |
|------|-------------|
| `__init__.py` | 패키지 docstring + `__version__ = "0.1.0"` |
| `config.py` | **설정의 단일 소스.** `REPO_ROOT`/`DATA_DIR` 상수와 pydantic-settings `Settings` (env prefix `PUBDATA_`, `.env` 로드). 모듈 로드 시 생성되는 싱글턴 `settings`를 전 계층이 임포트 |
| `catalog.py` | 데이터셋 카탈로그 로직 (`list_datasets` / `describe_schema` / `catalog_text`). `CONNECTORS` 메타데이터와 라이브 DuckDB 스키마를 합침 |
| `sql_ident.py` | `quote_ident(name)` — SQL 식별자 quoting. store와 server가 공유하는 leaf 모듈 (계약이 아니라 표기 규칙이라 어느 계층에도 속하지 않음) |
| `observability.py` | `record_run` (트레이스 JSONL append, best-effort·never raises) / `read_recent` (최신순 조회) |
| `scripts_entry.py` | `pubdata-ingest` CLI. argparse로 `dataset`(CONNECTORS 중 선택) `--region` `--ym`을 받아 fetch → `load_rows` |

## Subdirectories

| Directory | Purpose |
|-----------|---------|
| `ingest/` | 공공데이터 커넥터 계층 + `CONNECTORS` 레지스트리 (see `ingest/AGENTS.md`) |
| `store/` | DuckDB 적재/조회 (see `store/AGENTS.md`) |
| `server/` | FastMCP 서버 + read-only SQL 가드 (see `server/AGENTS.md`) |
| `host/` | Ollama MCP 호스트 에이전트 (see `host/AGENTS.md`) |
| `web/` | FastAPI 웹 API + SPA 서빙 (see `web/AGENTS.md`) |
| `eval/` | 골든 케이스 평가 하네스 (see `eval/AGENTS.md`) |

## For AI Agents

### Working In This Directory
- **`catalog.py`는 중복 방지를 위해 존재합니다.** MCP 서버 툴(`server/app.py`)과 웹 HTTP
  엔드포인트(`web/app.py`)가 **둘 다 이 함수를 호출**합니다. 카탈로그 로직을 어느 한쪽에 다시
  구현하지 마세요 — 변경은 `catalog.py`에서만.
- **`config.py`가 모든 경로·한계값의 단일 소스**입니다 (`duckdb_path`, `trace_log_path`,
  `frontend_dist`, `max_rows`=1000, `query_timeout_s`, `ollama_host`/`ollama_model`).
  새 값을 하드코딩하지 말고 `Settings`에 필드를 추가한 뒤 `.env.example`에도 기록하세요.
  `REPO_ROOT`는 이 파일 기준 2단계 위이며, Docker 이미지에서는 `/app`으로 해석되도록 설계됐습니다.
- **`observability.record_run`은 절대 예외를 던지면 안 됩니다.** 전체를 `try/except Exception: pass`로
  감싼 것은 의도된 설계입니다 (로깅 실패가 요청을 깨뜨리지 않도록).
- 계층 방향을 지키세요: `store`는 `ingest.base`만 참조, `server`는 `catalog`/`store`를 참조,
  `host`는 서버를 subprocess로만 접근. 역방향 임포트를 만들지 마세요.

### Testing Requirements
- 관측성 변경 → `tests/test_observability_eval.py`
- 카탈로그/스키마 변경 → `tests/test_pipeline.py`의 `test_schema_has_documented_columns`
- 테스트는 `monkeypatch.setattr(settings, ...)`로 설정을 덮어씁니다. `settings`가 싱글턴이므로
  모듈 레벨에서 값을 캡처하지 말고 항상 `settings.<field>`를 런타임에 읽으세요.

### Common Patterns
- 모든 모듈이 `from __future__ import annotations`로 시작.
- 함수 docstring에 "왜"를 남깁니다 (예: idempotent 적재 이유, temperature=0 이유).
- 에러는 예외 대신 `{"error": "..."}` dict로 반환하는 곳이 많습니다 (MCP 툴 계층) — 에이전트가
  읽고 스스로 고칠 수 있게 하기 위함입니다.

## Dependencies

### Internal
- `config.py` ← 거의 모든 모듈이 임포트하는 최하위 의존성

### External
`pydantic-settings`, `duckdb`, `mcp`, `fastapi`, `ollama`, `httpx`, `rich`

<!-- MANUAL: -->
