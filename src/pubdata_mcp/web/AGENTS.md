<!-- Parent: ../AGENTS.md -->
<!-- Generated: 2026-07-20 | Updated: 2026-07-20 -->

# web

## Purpose
FastAPI 애플리케이션. 에이전트·카탈로그·관측성·eval 결과를 JSON API로 노출하고, 빌드된 React SPA
(`frontend/dist`)를 같은 오리진(`:8000`)에서 정적 서빙합니다. 프론트엔드가 상대경로 `/api/*`만
호출하면 되도록 통합 서빙 구조를 유지합니다.

## Key Files

| File | Description |
|------|-------------|
| `__init__.py` | 패키지 docstring만 |
| `app.py` | `FastAPI` 인스턴스, `AskRequest` 모델, 7개 엔드포인트, SPA mount / 빌드 안내 폴백, `main()` (uvicorn `0.0.0.0:8000`) |

## API Surface

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/api/health` | 상태 + 설정된 모델·Ollama 호스트 |
| `POST` | `/api/ask` | `{question}` → `host.agent.run` 결과 그대로 (answer/trace/timings) |
| `GET` | `/api/traces?limit=20` | 최근 에이전트 실행 (최신순). `limit`은 `[1, 200]`으로 강제 (기본 20) |
| `GET` | `/api/datasets` | 데이터셋 카탈로그 (name/title/description/loaded) |
| `GET` | `/api/datasets/{table}/schema` | 컬럼명·타입·설명 |
| `GET` | `/api/catalog` | `{text}` 사람이 읽는 카탈로그 |
| `GET` | `/api/eval` | `data/eval_report.json`. 없거나 파싱 실패 시 `{"available": false}` |
| `GET` | `/` | SPA index (dist 없으면 빌드 안내 HTML) |

## For AI Agents

### Working In This Directory
- **`StaticFiles` mount는 반드시 모든 라우트 정의 뒤, 파일 맨 마지막에 와야 합니다.** `/`에 mount하면
  이후 등록되는 라우트가 가려집니다. 새 엔드포인트를 추가할 때는 `# --- Static SPA serving ---`
  주석 **위에** 넣으세요.
- 데이터셋/스키마/카탈로그 엔드포인트는 `catalog.py`를 호출하는 얇은 래퍼입니다. MCP 서버와 로직을
  공유하는 것이 목적이므로 여기에 별도 구현을 만들지 마세요.
- `/api/ask`는 `run_agent` 결과를 **가공 없이 그대로** 반환합니다. 응답 형태를 바꾸려면
  `host/agent.py`의 `run()` 계약과 `frontend/src/types.ts`를 함께 수정해야 합니다.
- `/api/eval`은 `settings.duckdb_path.parent / "eval_report.json"`를 읽습니다 — DuckDB 경로를 옮기면
  리포트 위치도 함께 따라갑니다. 리포트 부재는 에러가 아니라 `{"available": false}`로 표현하며,
  프론트가 이 분기로 "먼저 eval을 실행하세요" 안내를 띄웁니다. 이 계약을 유지하세요.
- SPA dist 경로는 `settings.frontend_dist`입니다 (`REPO_ROOT/frontend/dist`). Docker에서는
  `REPO_ROOT`가 `/app`이라 `/app/frontend/dist`로 해석됩니다.
- dist가 없을 때의 `_HINT_HTML` 폴백은 백엔드만 단독 실행하는 개발 흐름을 위한 것입니다. 제거하지 마세요.
- `main()`이 `"pubdata_mcp.web.app:app"` 문자열로 uvicorn을 띄우는 것은 import 문자열 방식이라
  reload 옵션과 호환되게 하기 위함입니다.

### Testing Requirements
- 현재 이 계층에 자동 테스트가 없습니다. 엔드포인트를 추가하면 `fastapi.testclient.TestClient`로
  `tests/`에 케이스를 추가하는 것을 권장합니다 (`/api/ask` 제외 — Ollama 의존).
- 수동 확인: `uv run pubdata-web` 후 `curl localhost:8000/api/health`, `/api/datasets`.
- 프론트 연동 확인: `cd frontend && npm run build` 후 서버 재시작 → `http://localhost:8000`.

### Common Patterns
- 모든 엔드포인트가 `async def`이며 `dict` 또는 `list[dict]`를 직접 반환 (FastAPI가 직렬화).
- 에러는 HTTP 예외 대신 페이로드 안의 `error` / `available` 필드로 표현합니다 — 프론트가 단일
  성공 경로로 렌더링할 수 있게 하기 위함입니다.

## Dependencies

### Internal
- `..catalog` — datasets / schema / catalog text
- `..host.agent` — `run as run_agent`
- `..observability` — `read_recent`
- `..config` — `settings.ollama_model`, `ollama_host`, `frontend_dist`, `duckdb_path`
- `frontend/dist` — 빌드 산출물 (see `../../../frontend/AGENTS.md`)

### External
- `fastapi`, `uvicorn`, `pydantic`

<!-- MANUAL: -->
