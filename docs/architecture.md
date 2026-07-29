# 현재 사용 구조 (아키텍처)

작성일: 2026-07-29 · 기준 커밋: `ec0df2b` + 주석 한글화 변경분

이 문서는 **지금 코드가 실제로 어떻게 돌아가는지**를 기록합니다. 향후 계획은 마지막 절에만
있고, 명시적으로 "제안"이라고 표시했습니다.

| 알고 싶은 것 | 문서 |
|---|---|
| 설계 의도·컨벤션 | `CLAUDE.md` |
| 런타임 구조 (이 문서) | `docs/architecture.md` |
| 프론트엔드 세부 설계 | `docs/frontend-design.md` |
| 검증 전략 | `docs/verification-plan.md` |
| 과거 리뷰 수정 기록 | `docs/review-fixes-2026-07.md` |
| 주석 한글화·최종 점검 기록 | `docs/comment-localization-2026-07.md` |

코드 주석과 독스트링은 전부 한국어입니다. 작성 규약은 `CLAUDE.md`의 Conventions 절에 있습니다.

---

## 0. 한 줄 요약

한국 공공데이터를 수집·정규화해 **DuckDB 파일 하나**에 적재하고, 그 마트를 **MCP 서버**로 노출한 뒤,
**Ollama 로컬 LLM**이 툴콜로 자연어 질문에 답하는 파이프라인. 백엔드가 주력이고 프론트엔드는 얇습니다.

---

## 1. 런타임 프로세스 구성

"백엔드"가 한 덩어리가 아니라 **프로세스 3개**로 나뉘는 것이 이 프로젝트의 구조적 특징입니다.

```
┌─ 브라우저 ──────────────────────────────────┐
│  React SPA (frontend/dist)                  │
│   탭 3개: 질의응답 / 카탈로그 / Eval          │
└──────────────┬──────────────────────────────┘
               │ fetch('/api/*')  — 상대경로
               ▼
┌─ 프로세스 ① uvicorn :8000 ──────────────────┐
│  web/app.py     FastAPI (HTTP 백엔드)        │
│  host/agent.py  MCP 호스트 (툴콜 루프)        │
│  catalog.py     카탈로그 로직                 │
└───────┬──────────────────────┬──────────────┘
        │ stdio (subprocess)   │ HTTP
        ▼                      ▼
┌─ 프로세스 ② ────────────┐  ┌─ 프로세스 ③ ──────┐
│ python -m               │  │ Ollama :11434     │
│  pubdata_mcp.server.app │  │ qwen2.5:7b        │
│ = FastMCP 서버          │  │ (외부 데몬)        │
│   ├ 툴 5개               │  └───────────────────┘
│   └ 리소스 pubdata://... │
│         │ 임베디드        │
│         ▼                │
│  data/pubdata.duckdb     │
└──────────────────────────┘
```

- **프로세스 ②는 ①이 요청마다 띄웁니다.** `host/agent.py:72`가
  `StdioServerParameters(command=sys.executable, args=["-m", "pubdata_mcp.server.app"])`로
  subprocess를 생성하고 stdio 파이프로 MCP 프로토콜을 주고받습니다. 상주 서버가 아닙니다.
- **DuckDB는 서버가 아니라 임베디드 라이브러리**입니다. SQLite처럼 프로세스가 파일을 직접 엽니다.
  별도 DB 데몬이 없습니다.
- **프로세스 ③(Ollama)만 사전에 떠 있어야 합니다.** 나머지는 `uv run pubdata-web` 하나로 뜹니다.

### 진입점

| 명령 | 대상 | 띄우는 프로세스 |
|---|---|---|
| `uv run pubdata-web` | `web.app:main` → uvicorn `0.0.0.0:8000` | ① (+요청 시 ②) |
| `uv run pubdata-agent "질문"` | `host.agent:main` | CLI + ② |
| `uv run pubdata-server` | `server.app:main` | ② 단독 (Claude Desktop / MCP Inspector 연결용) |
| `uv run pubdata-ingest <ds>` | `scripts_entry:ingest_main` | 없음 (마트에 직접 씀) |
| `uv run pubdata-eval` | `eval.run:main` | ①의 에이전트 경로 재사용 |

---

## 2. 요청 하나가 흐르는 전 경로

`POST /api/ask {"question": "강남구 평균 거래가는?"}` 한 건을 끝까지 따라가면:

```
1. web/app.py:45          ask() → await run_agent(question)
2. host/agent.py:77       stdio_client로 MCP 서버 subprocess 기동
3. host/agent.py:80       session.list_tools() → 툴 5개 메타 수신
4. host/agent.py:38       _mcp_tools_to_ollama() → Ollama function-tool 스키마로 변환
5. host/agent.py:91       client.chat(model, messages, tools, temperature=0)
                          ↓ 모델이 tool_calls를 반환하는 동안 최대 8회 반복
6. host/agent.py:118      session.call_tool(name, args) → MCP 서버로 전달
7. server/app.py:35       @mcp.tool() query_sql(sql)
8. server/safe_sql.py     sanitize(sql, max_rows)  ← LLM 입력 검증
9. store/duckdb_store.py  run_query() — read-only 커넥션으로 실행
                          ↑ 결과를 role="tool" 메시지로 messages에 append → 5로 복귀
10. host/agent.py:104     tool_calls 없는 응답 = 최종 답변
11. observability.py:15   record_run() → data/traces.jsonl append (best-effort)
12. web/app.py:46         {answer, model, tools, steps, elapsed_ms, trace} 반환
```

**`trace`가 이 시스템의 중심 자료구조**입니다. 툴명·인자·결과 미리보기(800자)·소요시간을 담고,
웹 UI의 트레이스 패널, `data/traces.jsonl`, eval 채점이 전부 같은 구조를 소비합니다.

### 두 개의 경로가 공존합니다

에이전트를 거치지 않는 **직통 경로**가 따로 있습니다:

```
GET /api/datasets            → catalog.list_datasets()   ┐ MCP 서브프로세스를
GET /api/datasets/{t}/schema → catalog.describe_schema() ├ 거치지 않음
GET /api/catalog             → catalog.catalog_text()    ┘ (LLM도 거치지 않음)
```

`catalog.py`가 존재하는 이유가 이것입니다 — 카탈로그 로직을 MCP 툴에서 떼어내 평범한 함수로
만들어 두어서, **MCP 서버 툴과 웹 엔드포인트가 같은 함수를 호출**합니다. 카탈로그 관련 변경은
`catalog.py` 한 곳에서만 하면 됩니다.

---

## 3. 계층별 책임

| 계층 | 파일 | 책임 | 외부 의존 |
|---|---|---|---|
| 수집 | `ingest/` | 공공데이터 API 호출 → flat dict 정규화 | httpx, data.go.kr |
| 저장 | `store/` | 마트 적재/조회 | duckdb |
| 카탈로그 | `catalog.py` | 데이터셋 discovery/스키마 (MCP·웹 공용) | — |
| MCP 서버 | `server/` | 툴/리소스 노출, SQL 가드 | mcp (FastMCP) |
| 호스트 | `host/agent.py` | MCP↔Ollama 브리지, 툴콜 루프 | ollama, mcp client |
| HTTP | `web/app.py` | JSON API + SPA 서빙 | fastapi, uvicorn |
| 관측성 | `observability.py` | 실행 로그 JSONL | — |
| 평가 | `eval/` | 골든 케이스 3축 채점 | — |
| UI | `frontend/` | React+TS SPA | react, vite |

### 의존 방향

```
web ──> host ──> (stdio) ──> server ──> store ──> duckdb
 │                              │         ▲
 └──> catalog ──────────────────┘─────────┘
```

역방향 의존이 없습니다. `store`는 `ingest.base.Dataset`만 알고, `server`는 `store`를 알지만
`store`는 `server`를 모릅니다.

---

## 4. 데이터는 지금 어떻게 저장되는가

**전부 `data/` 아래 로컬 파일**입니다. `.gitignore`로 통째 제외됩니다(`data/`, `*.duckdb`,
`*.duckdb.wal`). 외부 DB·오브젝트 스토리지·캐시 서버가 하나도 없습니다.

| 파일 | 용도 | 형식 | 쓰는 곳 | 읽는 곳 |
|---|---|---|---|---|
| `data/pubdata.duckdb` | 데이터마트 (본체) | DuckDB | `load_rows` | `run_query`, `list_tables`, `table_schema` |
| `data/traces.jsonl` | 에이전트 실행 로그 | JSONL append | `record_run` | `/api/traces` |
| `data/eval_report.json` | 최근 eval 결과 | JSON | `eval/run.py` | `/api/eval` |

### 4.1 테이블 스키마는 코드에서 파생됩니다

마이그레이션 파일도 ORM 모델도 없습니다. `Dataset.columns`(커넥터가 선언)가 유일한 원천이고,
타입은 **첫 행의 파이썬 타입으로 추론**합니다 (`duckdb_store._duck_type`):

```
bool → BOOLEAN   int → BIGINT   float → DOUBLE   그 외 → VARCHAR
```

현재 3개 테이블:

| 테이블 | partition_col | 주요 컬럼 |
|---|---|---|
| `apt_trade` | `region_code` | `deal_date`, `sigungu`, `dong`, `apt_name`, `area_m2`, `price_manwon`, `build_year` |
| `weather` | `region_code` | `obs_date`, `region_code`, `avg_temp_c`, `precip_mm`, `avg_wind_ms` |
| `air_quality` | `region_code` | `obs_date`, `region_code`, `pm10`, `pm25`, `o3` |

`weather`와 `air_quality`가 `(obs_date, region_code)`를 공유하는 것이 `correlate` 툴의 조인 키
근거입니다. **크로스 도메인 상관분석 기능 전체가 이 공유 키에 의존**하므로, 두 커넥터의 컬럼명을
바꿀 때는 `server/app.py`의 `correlate`를 함께 봐야 합니다.

### 4.2 적재는 파티션 기반 idempotent

```sql
CREATE TABLE IF NOT EXISTS "apt_trade" (...)
DELETE FROM "apt_trade" WHERE "region_code" IN (?, ?)  -- 들어오는 파티션만
INSERT INTO "apt_trade" VALUES (?, ...)                 -- executemany
```

`partition_col`이 있으면 해당 지역만 교체하고 다른 지역은 남깁니다. 없으면 테이블 전체 DROP 후
재생성. 그래서 `pubdata-ingest`를 지역별로 반복 실행해도 안전합니다.

### 4.3 커넥션은 매번 열고 닫습니다

`duckdb_store.connect()`는 `@contextmanager`로, **호출마다 새 커넥션을 열고 닫습니다. 풀이 없습니다.**
DuckDB 파일 열기가 싸서 성립하는 구조이고, 이 성질이 `web/app.py`의 설계 근거이기도 합니다 —
읽기 엔드포인트를 `async def`가 아닌 **plain `def`로 선언**해 Starlette 스레드풀에서 돌리는데
(블로킹 I/O가 이벤트 루프를 막지 않도록), 공유 커넥션이 없으므로 스레드 안전 문제가 없습니다.
`web/app.py:34-38` 주석이 이 근거를 명시하고 있습니다.

### 4.4 마트가 없어도 죽지 않습니다

`list_tables()`는 파일이 없으면 예외 대신 `[]`를 반환합니다. ingest 전에 웹 서버를 띄워도
카탈로그 엔드포인트가 500을 내는 대신 "아무것도 적재 안 됨" 상태로 degrade됩니다.

---

## 5. 보안 경계

**신뢰할 수 없는 입력이 데이터에 닿는 경로는 단 하나** — MCP `query_sql` 툴의 `sql` 인자입니다.
LLM이 자유 문자열로 생성하므로 여기가 유일한 위험 지점이고, 방어를 이중으로 두었습니다.

```
LLM이 만든 SQL
   │
   ├─ ① server/safe_sql.py  sanitize()          ← 애플리케이션 계층
   │     단일 문장 강제 / SELECT·WITH만 / 금칙 키워드 26종 /
   │     파일 접근 테이블 함수 차단 / LIMIT 강제(max_rows=1000)
   │
   └─ ② store/duckdb_store.py  connect(read_only=True)  ← 엔진 계층
         read_only=True + enable_external_access=False
```

②만으로는 부족합니다: `read_only=True`는 `read_csv`/`glob` 같은 **테이블 함수의 로컬 파일 읽기를
막지 못합니다.** 그래서 `enable_external_access=False`를 함께 겁니다. 반대로 ①만 믿어서도 안 되므로
둘 다 유지합니다 — `safe_sql.py` 모듈 docstring이 "커넥션 플래그에만 의존하지 않는다"고 명시합니다.

### `sanitize()`의 핵심 — 단일 토크나이저

인용 구간 안의 SQL스러운 문자열(`'drop'`, `'a;b'`, `'A동 3--4'`)은 **데이터**이고, 그 밖의 것은
**구문**입니다. 이 경계를 잘못 잡으면 양방향으로 사고가 납니다:

- 경계를 넓게 잡으면 → 진짜 `;DROP`이 인용 구간 뒤에 숨음 (**가드 우회**)
- 경계를 좁게 잡으면 → 정상 쿼리의 리터럴이 잘림 (**쿼리 손상**)

그래서 `_scan()`이 **좌→우 단일 패스로 두 결과물을 동시에 생성**합니다:

- `cleaned` — 주석만 제거, 인용 구간 원문 유지 → **실제 실행되는 SQL**
- `checked` — 인용 구간을 공백 하나로 축약 → **모든 구조 검사용**

둘이 같은 스캔에서 나오므로 인용 구간 경계에 대해 어긋날 수 없습니다. 인식하는 구간은
`'…'`(`''` 이스케이프), `"…"`(`""` 이스케이프), `$$…$$` / `$tag$…$tag$`(DuckDB 달러 인용),
`E'…'`(백슬래시 이스케이프) 네 종류입니다. 미종료 구간은 마스킹하지 않고 **거부**합니다 —
끝까지 마스킹하면 `SELECT 1 $$; DROP TABLE t`가 깨끗해 보이기 때문입니다.

> 과거 회귀: 마스킹을 정규식으로, 주석 제거를 별도 스캐너로 하던 시절 두 로직이 인용 구간
> 경계에 대해 서로 다른 판단을 해서 우회가 뚫렸습니다. **SQL 가드를 수정할 때는
> `tests/test_safe_sql.py`(50 케이스)를 반드시 함께 돌리세요.**

### 식별자 보간

`price_stats`·`correlate`는 테이블/컬럼명을 SQL에 문자열 보간합니다. 두 툴 모두
**라이브 스키마 화이트리스트로 먼저 검증**한 뒤에만 보간합니다 (`duckdb_store.list_tables()` /
`table_schema()` 결과와 대조). 새 툴에서 식별자를 보간할 일이 있으면 이 패턴을 따르세요.

---

## 6. 확장 지점 (seam)

새 기능을 붙일 때 손대야 하는 곳입니다.

### 6.1 새 데이터셋 추가

1. `ingest/<source>.py`에 `Dataset` + `Connector` 구현
2. `ingest/__init__.py`의 `CONNECTORS` 레지스트리에 등록 ← **이것만 하면 됨**

`CONNECTORS`가 데이터셋 이름 → 커넥터 매핑의 단일 소스입니다. 카탈로그·MCP 툴·웹 API가 전부
이 레지스트리를 참조하므로 다른 파일 수정이 필요 없습니다.

### 6.2 새 MCP 툴 추가

`server/app.py`에 `@mcp.tool()` 데코레이터 함수 추가. docstring이 그대로 LLM에게 전달되는
툴 설명이 되므로(→ `_mcp_tools_to_ollama`), **docstring이 프롬프트의 일부**라고 생각하고 쓰세요.

### 6.3 저장 백엔드 교체 — `store/base.py`

`duckdb` 패키지를 직접 import하는 파일은 `store/duckdb_store.py` **하나뿐**입니다. 상위 계층은
아래 4개 함수만 호출합니다:

```python
load_rows(dataset, rows) -> int          # 쓰기
list_tables() -> list[str]               # 읽기
table_schema(table) -> list[ColumnInfo]  # 읽기
run_query(sql, max_rows) -> QueryResult  # 읽기
```

이 계약이 `store/base.py`의 `Store` Protocol로 명시되어 있고,
`tests/test_store_interface.py`가 구현이 계약에서 벗어나면 실패합니다(존재 여부 +
시그니처 + `__all__` 커버리지).

**`connect()`는 의도적으로 계약 밖입니다.** 살아 있는 DuckDB 커넥션을 yield하므로 구현 세부이고,
프로덕션 코드는 아무도 쓰지 않습니다(테스트만 마트 파일 생성/시드 목적으로 사용). 새 백엔드는
커넥션 객체를 노출할 필요가 없습니다.

`QueryResult`는 **공개 계약**이라는 점에 주의하세요 — MCP `query_sql`이 에이전트에게 주는 JSON이자
`/api/ask`를 거쳐 프론트엔드(`frontend/src/types.ts`)에 도달하는 형태입니다.

---

## 7. 설정

전부 `PUBDATA_` prefix 환경변수 또는 `.env` (`config.py`의 `Settings`, pydantic-settings).

| 설정 | 기본값 | 비고 |
|---|---|---|
| `data_go_kr_key` | `""` | **비어 있으면 mock 폴백** — 오프라인 전체 동작 |
| `duckdb_path` | `data/pubdata.duckdb` | |
| `frontend_dist` | `frontend/dist` | 없으면 빌드 안내 HTML |
| `ollama_host` | `http://localhost:11434` | |
| `ollama_model` | `qwen2.5:7b` | **툴콜 지원 모델 필수** |
| `max_rows` | `1000` | SQL 가드가 강제 |
| `query_timeout_s` | `15.0` | 선언되어 있으나 **현재 강제되지 않음** |
| `trace_log_path` | `data/traces.jsonl` | |

⚠️ `query_timeout_s`는 `Settings`에 있지만 실제로 쿼리에 적용하는 코드가 없습니다. DuckDB
임베디드 + 로컬 mock 데이터 규모에서는 문제가 드러나지 않았지만, 인지된 격차입니다.

⚠️ `ollama_model`은 **tool-calling 지원 모델**이어야 합니다 (`qwen2.5` / `llama3.1` / `mistral`).
`gemma3`와 구 `llama3`는 툴콜 미지원이라 조용히 실패합니다.

---

## 8. 검증 현황 (실측)

| 스위트 | 명령 | 결과 |
|---|---|---|
| Python | `uv run pytest` | **121 passed** (4.1s) |
| 프론트엔드 | `cd frontend && npm run test` | **28 passed** (5 files) |
| 타입체크 | `cd frontend && npm run typecheck` | exit 0 |
| 프론트 빌드 | `cd frontend && npm run build` | 성공 (148.62 kB, gzip 48.11 kB) |
| 파이프라인 스모크 | ingest → MCP stdio → 웹 API 실제 실행 | 22/22 통과 |

스모크 점검의 세부 항목과 Ollama 미실행으로 검증하지 못한 범위는
`docs/comment-localization-2026-07.md` §4를 참조하세요.

CI(`.github/workflows/ci.yml`)가 **PR마다, 그리고 main 푸시마다** pytest(integration 포함)와
프론트엔드 `tsc`/`vitest`를 돌립니다. `push` 트리거를 `main`으로 좁힌 것은 의도적입니다 —
필터를 빼면 PR 브랜치 push 하나에 push/pull_request 두 이벤트가 걸리는데, concurrency 그룹이
`github.ref` 기준이라(`refs/heads/*` vs `refs/pull/N/merge`) 서로 다른 그룹에 들어가 중복
제거가 되지 않습니다. 대가로 **PR을 열지 않은 브랜치는 CI가 돌지 않습니다.**

`pubdata-eval`은 Ollama가 필요해 **CI에서 제외**됩니다. 대신 `tests/test_eval_contract.py`가
eval 골든값을 오프라인에서 고정하므로, 기대값이 흔들리면 CI가 잡습니다.

---

## 9. 향후 실 DB 연동 시 고려사항 (제안 — 미구현)

> 아래는 현재 코드에 **없는** 내용입니다. §6.3의 seam을 근거로 한 설계 메모입니다.

교체 난이도는 대상에 따라 크게 갈립니다.

- **MotherDuck** — 가장 쉬움. 커넥션 문자열 교체 수준이고 SQL 방언이 같아 `safe_sql.py`가 그대로
  유효합니다. 단 `enable_external_access=False`가 원격에서 어떻게 동작하는지 확인 필요.
- **PostgreSQL / MySQL** — 중간. 아래 항목들이 걸립니다.
- **BigQuery / Snowflake** — 방언·인증·비용 모델이 전부 달라 사실상 재작성.

Postgres 기준으로 실제 바뀌는 것들:

1. **보안 모델이 근본적으로 달라집니다 (가장 중요).** Postgres에는 `read_only=True` /
   `enable_external_access=False`에 대응하는 게 없습니다. 대신 **SELECT 권한만 가진 읽기 전용 롤**을
   따로 파고 `default_transaction_read_only`, `statement_timeout`(→ `query_timeout_s`가 드디어
   강제됨)을 겁니다. 적재용/조회용 유저 분리는 오히려 지금보다 견고합니다.
   `safe_sql.FORBIDDEN`과 `_FILE_FUNC`도 방언별 분기가 필요합니다 — 현재 목록은 DuckDB 기준이라
   `COPY ... FROM PROGRAM`, `pg_read_file()`, `dblink` 같은 Postgres 고유 위험 구문이 빠져 있습니다.
2. **커넥션 풀이 필요해집니다.** §4.3의 "매번 열고 닫기"가 성립하지 않게 되고, 그러면
   `web/app.py`의 sync 핸들러 + 스레드풀 조합의 안전성 근거(공유 커넥션 없음)가 사라집니다.
3. **타입 추론 → 명시적 스키마.** `_duck_type`의 첫-행-추론은 임시 마트라 통하는 방식입니다.
   `Dataset.columns`를 `{컬럼: (타입, 설명)}`으로 확장하거나 마이그레이션 도구 도입.
4. **적재 방식.** `executemany` INSERT → `COPY FROM STDIN` + `INSERT ... ON CONFLICT DO UPDATE`.
5. **`PRAGMA table_info`** → `information_schema.columns`.
6. **트레이스/eval 저장소**도 DB로 옮길지 결정. 옮기면 `/api/traces`에 필터·페이지네이션을 붙일 수
   있지만, **best-effort 성질은 유지해야 합니다** — DB가 죽어도 사용자 질문은 답이 나가야 합니다.

권장 순서: 스토어 인터페이스 고정(**완료** — §6.3) → 기존 테스트를 백엔드 무관하게 파라미터화 →
새 구현 추가 + `settings`로 선택 → `safe_sql` 방언 분기 → 읽기 전용 롤/타임아웃 설정.
