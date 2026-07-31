# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Overview

한국 공공데이터(data.go.kr)를 수집·정규화해 DuckDB 데이터마트에 적재하고, 그 마트를 MCP 서버로
노출한 뒤 Ollama 로컬 LLM 에이전트가 자연어 질문에 툴콜로 답하는 end-to-end 파이프라인입니다.
파이프라인 방향: `data.go.kr → ingest → DuckDB → MCP server (stdio) → Ollama agent host → web/CLI`.

## Commands

의존성/실행은 모두 `uv` 기준입니다.

```bash
uv sync                    # 의존성 설치 (dev 포함하려면 uv sync --extra dev)
uv run pytest              # 전체 테스트 (SQL 가드/파이프라인/관측성/eval 스코어링/MCP 통합)
uv run pytest -m "not integration"  # 서버 subprocess 없이 빠르게
uv run pytest tests/test_safe_sql.py::test_stacked_statements_rejected  # 단일 테스트
uv run pubdata-eval        # 골든 eval 실행 (실패 시 exit 1, Ollama 필요 — 로컬/수동)
```

CI(`.github/workflows/ci.yml`)는 **PR마다, 그리고 main 푸시마다** `pytest`(integration 포함)와
프론트엔드 `tsc`/`vitest`를 돕니다. 기능 브랜치는 PR을 열어야 CI가 돕니다 — `push` 트리거를
`main`으로 좁혀야 PR 브랜치에서 push/pull_request 두 이벤트가 중복 실행되지 않습니다. `pubdata-eval`은 Ollama가 필요해 CI에서 제외되며, 대신
`tests/test_eval_contract.py`가 eval 골든값을 오프라인에서 고정합니다.

콘솔 스크립트 (모두 `[project.scripts]`에 정의, `scripts_entry`/각 모듈의 `main()`):

```bash
uv run pubdata-ingest apt_trade --region 11680 --ym 202406  # 커넥터 실행 → DuckDB 적재
uv run pubdata-server      # MCP 서버 단독 (stdio; Claude Desktop / MCP Inspector 연결용)
uv run pubdata-agent "질문"  # CLI 에이전트 (Ollama 필요)
uv run pubdata-web         # FastAPI 웹 UI + API → http://localhost:8000
```

프론트엔드 (Vite + React + **TypeScript** SPA, `frontend/`):

```bash
cd frontend && npm install     # 최초 1회
npm run dev                     # Vite dev 서버 :5173, /api는 :8000 백엔드로 프록시
npm run build                   # tsc --noEmit && vite build → frontend/dist (pubdata-web이 통합 서빙)
npm run typecheck               # tsc --noEmit (타입만)
npm run test                    # vitest run (컴포넌트/유닛 테스트)
```

Lint은 `ruff check` (프로젝트 메모리 기준; 설정 파일은 아직 없음).

## Runtime requirements

- **Ollama**: 에이전트(`pubdata-agent`/`pubdata-web`/`pubdata-eval`)는 호스트의 Ollama에
  연결하며 **tool-calling 지원 모델**이 필요합니다 (`qwen2.5` / `llama3.1` / `mistral`).
  `gemma3`와 구 `llama3`는 툴콜 미지원. `ollama pull qwen2.5:7b`.
- **API 키 없이 동작**: `PUBDATA_DATA_GO_KR_KEY`가 비어 있으면 커넥터가 결정론적 mock 데이터로
  폴백하므로 오프라인에서 전체 파이프라인이 돕니다. 서버/스토어/SQL 가드 테스트는 Ollama 없이 통과.
- 설정은 전부 `PUBDATA_` prefix 환경변수 / `.env` (pydantic-settings, `config.py`의 `Settings`).

## Architecture

`src/pubdata_mcp/` 아래 계층별 패키지. 핵심 흐름을 이해하려면 여러 파일을 함께 봐야 합니다.

- **`ingest/`** — 커넥터 계층. `base.py`의 `Connector`(ABC) + `Dataset`(테이블 메타: columns,
  `partition_col`)를 각 소스가 구현. `apt_trade`(실 API + mock), `weather`/`air_quality`(현재 mock).
  `__init__.py`의 `CONNECTORS` 레지스트리가 데이터셋 이름 → 커넥터 매핑의 단일 소스이며, 서버 툴과
  카탈로그가 이걸 참조합니다. 새 데이터셋 추가 = 커넥터 작성 후 이 레지스트리에 등록.
- **`store/duckdb_store.py`** — DuckDB 적재/조회. `load_rows`는 `partition_col` 기준 idempotent
  적재(해당 파티션만 DELETE 후 INSERT → 지역별 재적재 안전; partition 없으면 테이블 전체 교체).
  조회 함수(`list_tables`/`table_schema`/`run_query`)는 **read-only 커넥션**으로 엶.
- **`catalog.py`** — 데이터셋 카탈로그 로직(`list_datasets`/`describe_schema`/`catalog_text`)의
  단일 소스. MCP 서버 툴과 웹 HTTP 엔드포인트가 **둘 다 이 함수를 호출** (중복 금지). 카탈로그 관련
  변경은 여기서.
- **`server/`** — `FastMCP` 서버. 툴: `list_datasets`, `describe_schema`, `query_sql`,
  `price_stats`(apt_trade 집계), `correlate`(데이터셋 간 Pearson 상관). 리소스: `pubdata://catalog`.
  `list_datasets`/`describe_schema`/catalog 리소스는 `catalog.py`를 호출하는 얇은 래퍼.
- **`server/safe_sql.py`** — **read-only SQL 가드** (프로젝트의 핵심 보안 지점). `query_sql`은
  실행 전 `sanitize()`로 검증: 단일문 강제, SELECT/WITH만 허용, DDL/DML 등 금칙 키워드 차단,
  LIMIT 강제. DuckDB read-only 커넥션과 함께 이중 방어. SQL 관련 변경 시 `test_safe_sql.py` 필수.
- **`host/agent.py`** — MCP 호스트. MCP 서버를 subprocess(`python -m pubdata_mcp.server.app`)로
  띄우고 stdio로 연결, MCP 툴을 Ollama function-tool 스키마로 변환해 툴콜 루프(`max_steps=8`)를
  돎. **재현성을 위해 `temperature=0`**. 반환하는 `trace`(툴명/인자/결과/소요시간)가 웹 UI, 관측성,
  eval의 공통 데이터 구조입니다.
- **`web/app.py`** — FastAPI. API: `POST /api/ask`(→`host.agent.run` 그대로), `GET /api/health`,
  `GET /api/traces`, `GET /api/datasets`, `GET /api/datasets/{table}/schema`, `GET /api/catalog`,
  `GET /api/eval`(`data/eval_report.json`, 없으면 `{available:false}`). `frontend/dist`가 있으면
  `StaticFiles`로 SPA를 `/`에 mount(라우트 정의 후 **맨 마지막**, `/api/*` 우선), 없으면 빌드 안내
  HTML을 반환. dist 경로는 `config.py`의 `frontend_dist`.
- **`frontend/`** — Vite + React + **TypeScript** SPA (탭 3개: 질의응답/카탈로그/Eval). 의존성
  최소(React+Vite, 라우터/UI킷 없음), `fetch`로 상대경로 `/api/*` 호출. `src/types.ts`가 **백엔드
  응답 타입 계약의 단일 소스** — 백엔드 응답 형태가 바뀌면 여기부터 수정. 테스트는 Vitest+RTL
  (`*.test.tsx`, 뷰 옆에 병치). 스타일 톤은 기존 인라인 UI 계승. 빌드 산출물 `frontend/dist`는 gitignore.
  세부 설계·검증 케이스는 `docs/frontend-design.md`.
- **`observability.py`** — 모든 에이전트 실행을 `data/traces.jsonl`에 append (best-effort,
  실패해도 요청에 영향 없음). `agent.run`이 끝에서 `record_run` 호출.
- **`eval/`** — `cases.py`의 골든 케이스(mock 데이터 기반 결정론적 기대값)를 실 에이전트로 돌려
  answer-correctness(숫자 substring, 콤마 무시) / tool-trajectory / error-free 3축 채점.
  `data/eval_report.json` 저장, 전부 통과해야 exit 0.

## Conventions

- 데이터 산출물은 모두 `data/`(gitignore) 아래: `pubdata.duckdb`, `traces.jsonl`, `eval_report.json`.
  경로/한계값은 `config.py`의 `Settings`가 단일 소스 (`max_rows`=1000 등).
- 모든 커넥터 컬럼은 flat dict 스키마. `weather`와 `air_quality`는 `(obs_date, region_code)`를
  공유해 `correlate` 툴의 조인 키가 됩니다 — 크로스 도메인 상관분석이 이 공유 키에 의존.
- 에이전트가 참조하는 테이블/컬럼명은 절대 임의 생성 금지 (예: `district` 아님 `sigungu`).
  시스템 프롬프트(`agent.py`)와 `describe_schema` 툴이 이를 강제하도록 설계됨.
- SQL 식별자를 문자열 보간할 때는 **두 가지를 모두** 한다: 라이브 스키마 화이트리스트로 검증하고,
  `sql_ident.quote_ident()`로 감싼다. 화이트리스트는 그 이름이 *존재한다*는 것만 증명하지 이름
  안에 `"`가 없다는 것은 증명하지 않으므로, 검증만으로는 인용 탈출을 막지 못한다
  (`server/app.py`의 `correlate`, `price_stats` 참고).
- **주석과 독스트링은 한국어로 씁니다** (Python·TypeScript 공통, 테스트 포함). 평서형 기술문
  ("~한다", "~이다")을 쓰고 이모지·아이콘은 넣지 않습니다. 기술 용어와 코드 식별자는 영문 그대로
  둡니다 (`read-only`, `idempotent`, `partition_col`, `sigungu` 등) — 억지로 번역하지 마세요.
  주석은 "무엇을"이 아니라 **"왜"**를 적습니다. 특히 회귀 테스트 독스트링에는 과거에 무엇이
  깨졌는지를 남기세요.
- 다음은 주석이 아니라 **동작에 영향을 주는 값**이므로 번역·수정 대상이 아닙니다:
  `agent.py`의 `SYSTEM_PROMPT`(LLM 프롬프트), `UnsafeSQLError(...)`의 에러 메시지(테스트가 참조),
  `eval/cases.py`의 `CASES` 값(채점 기준), `Dataset`의 `title`/`description`/`columns`(MCP 카탈로그로 노출).
- 예외: `@mcp.tool()` 독스트링은 한국어로 쓰되 **테이블·컬럼·툴 이름은 영문 그대로** 유지합니다.
  이 독스트링은 `_mcp_tools_to_ollama`를 거쳐 그대로 LLM에게 전달되는 툴 설명이라, 식별자가
  모델이 잡는 앵커 토큰입니다.
