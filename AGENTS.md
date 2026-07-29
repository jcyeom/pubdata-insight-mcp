<!-- Generated: 2026-07-20 | Updated: 2026-07-20 -->

# pubdata-insight-mcp

## Purpose
한국 공공데이터(data.go.kr)를 수집·정규화해 DuckDB 데이터마트에 적재하고, 그 마트를 MCP 서버로
노출한 뒤 Ollama 로컬 LLM 에이전트가 자연어 질문에 툴콜로 답하는 end-to-end 파이프라인입니다.
데이터 엔지니어링(수집·정규화·안전한 쿼리 서빙)과 AI 오케스트레이션(MCP + LLM 툴콜)을 한 저장소에
담은 백엔드 포트폴리오 프로젝트입니다.

파이프라인 방향:
`data.go.kr → ingest → DuckDB → MCP server (stdio) → Ollama agent host → web/CLI`

## Key Files

| File | Description |
|------|-------------|
| `pyproject.toml` | 프로젝트 메타/의존성. `[project.scripts]`가 5개 콘솔 스크립트를 정의하고, `[tool.pytest.ini_options]`가 `asyncio_mode="auto"`·`testpaths=["tests"]`를 설정 |
| `uv.lock` | uv 잠금 파일. Docker 빌드가 `uv sync --frozen`으로 사용 |
| `README.md` | 사용자용 문서 (아키텍처, 빠른 시작, Docker, Claude Desktop 연결, 로드맵) |
| `CLAUDE.md` | Claude Code용 저장소 가이드. 아키텍처 요약과 컨벤션의 요약본 |
| `Dockerfile` | 2-스테이지 빌드 (node:20 SPA 빌드 → python:3.11 앱). 첫 기동 시 마트가 비면 mock 데이터 자동 시드 후 `pubdata-web` 실행 |
| `docker-compose.yml` | Linux host networking 기준. Docker Desktop 대안 설정이 주석에 있음 |
| `.env.example` | `PUBDATA_` prefix 환경변수 템플릿 (API 키, Ollama 호스트/모델, `MAX_ROWS`) |
| `.gitignore` | `data/`, `frontend/dist/`, `.venv/`, `.omc/`, `.claude/` 등 제외 |

## Subdirectories

| Directory | Purpose |
|-----------|---------|
| `src/` | Python 패키지 루트 (see `src/AGENTS.md`) |
| `frontend/` | Vite + React SPA (see `frontend/AGENTS.md`) |
| `tests/` | pytest 스위트 (see `tests/AGENTS.md`) |
| `docs/` | 설계 문서 (see `docs/AGENTS.md`) |
| `data/` | 런타임 산출물 (`pubdata.duckdb`, `traces.jsonl`, `eval_report.json`). gitignore — 커밋 금지 |

## For AI Agents

### Working In This Directory
- 의존성/실행은 **모두 `uv` 기준**입니다. `pip`/`python` 직접 호출 금지.
  ```bash
  uv sync                 # 의존성 설치 (dev 포함: uv sync --extra dev)
  uv run pytest           # 전체 테스트
  uv run pubdata-ingest apt_trade --region 11680 --ym 202406
  uv run pubdata-server   # MCP 서버 단독 (stdio)
  uv run pubdata-agent "질문"
  uv run pubdata-web      # http://localhost:8000
  uv run pubdata-eval     # 골든 eval (실패 시 exit 1)
  ```
- 설정값을 추가할 때는 반드시 `src/pubdata_mcp/config.py`의 `Settings`에 넣고 `.env.example`에도
  같은 키를 문서화하세요. 하드코딩된 경로/한계값을 새로 만들지 마세요.
- **API 키 없이 동작해야 합니다.** `PUBDATA_DATA_GO_KR_KEY`가 비면 커넥터가 결정론적 mock으로
  폴백합니다. 이 오프라인 보장을 깨는 변경(네트워크 필수화)은 하지 마세요.
- 새 콘솔 스크립트는 `[project.scripts]`에 등록하고 대응하는 `main()`을 만드세요.

### Testing Requirements
- `uv run pytest` — Ollama 없이 통과해야 합니다 (SQL 가드/파이프라인/관측성/eval 스코어링).
- `uv run pubdata-eval` — Ollama가 필요합니다. 에이전트 품질 회귀 검증이며, Ollama를 띄울 수 없어
  **CI에서는 제외**됩니다. 대신 `tests/test_eval_contract.py`가 골든값을 오프라인에서 고정합니다.
- Lint: `ruff check` (설정 파일은 아직 없음).
- 프론트엔드: `cd frontend && npm run build` (타입체크 포함), `npm run test` (vitest).
- CI(`.github/workflows/ci.yml`): PR마다, 그리고 main 푸시마다 위 pytest와 프론트엔드
  `tsc`/`vitest`를 돌립니다. 기능 브랜치는 PR을 열어야 CI가 돕니다.

### Common Patterns
- **주석·독스트링은 한국어**입니다 (Python·TypeScript 공통, 테스트 포함). 평서형 기술문,
  이모지·아이콘 없음, 기술 용어와 코드 식별자는 영문 유지. 상세 규약과 예외 목록은
  `CLAUDE.md`의 Conventions 절을 보세요 — 특히 `SYSTEM_PROMPT`·에러 메시지·`CASES`처럼
  **주석처럼 보이지만 동작에 영향을 주는 값**은 건드리면 안 됩니다.
- 모든 모듈이 `from __future__ import annotations`로 시작합니다.
- 데이터 산출물은 전부 `data/` 아래. 경로는 `config.py`의 `settings`에서만 가져옵니다.
- 에이전트가 참조하는 테이블/컬럼명은 **절대 임의 생성 금지** (예: `district` 아님 `sigungu`).

## Dependencies

### External
- `mcp>=1.2.0` — FastMCP 서버 + stdio 클라이언트
- `duckdb>=1.1.0` — 데이터마트
- `fastapi` / `uvicorn` — 웹 API + SPA 서빙
- `ollama>=0.4.0` — 로컬 LLM 툴콜 클라이언트
- `pydantic` / `pydantic-settings` — 설정 및 요청 모델
- `httpx` — data.go.kr HTTP 호출
- `rich` — CLI 출력
- dev: `pytest`, `pytest-asyncio`

### Runtime (외부 프로세스)
- **Ollama** — 호스트에서 실행. **tool-calling 지원 모델 필수** (`qwen2.5` / `llama3.1` / `mistral`).
  `gemma3`와 구 `llama3`는 툴콜 미지원. `ollama pull qwen2.5:7b`.

<!-- MANUAL: Any manually added notes below this line are preserved on regeneration -->
