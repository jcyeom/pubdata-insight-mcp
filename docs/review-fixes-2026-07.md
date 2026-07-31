# 코드리뷰 지적 5건 수정 결과 (2026-07-21)

`/code-review`(high recall) 리뷰에서 발견된 5건을 수정하고, 각 건에 회귀 테스트를
추가한 뒤 모듈 단위 + MCP 서브프로세스 E2E 파이프라인으로 검증한 기록.

## 요약

| # | 심각도 | 위치 | 결함 | 수정 |
|---|--------|------|------|------|
| 1 | 높음(보안픽스 무력화) | `server/safe_sql.py` | 주석 제거가 문자열 마스킹보다 먼저 raw SQL에 실행돼 리터럴 내 `--`/`/* */`를 주석으로 오인 → 실행 SQL 손상 | 리터럴 인식 단일 패스 스캐너로 `_strip_comments` 교체 |
| 2 | 중간 | `views/CatalogView.tsx` | 스키마 fetch race — 이전 클릭의 느린 응답이 현재 카드 스키마를 덮어씀 | `useRef` 요청 토큰으로 최신 응답만 반영 |
| 3 | 중간 | `web/app.py` `/api/eval` + `views/EvalView.tsx` | 엔드포인트가 임의 dict를 spread → `cases` 없는 리포트에서 Eval 탭 크래시 | 백엔드가 `cases: list`일 때만 `available:true`(계약 경계) + 프론트 `?? []` 방어 |
| 4 | 낮음 | `web/app.py` | async 핸들러가 동기 DuckDB I/O를 직접 호출 → 이벤트 루프 블로킹 | 순수 동기 read-only 핸들러를 `def`로 전환(스레드풀 오프로드) |
| 5 | 낮음 | `.github/workflows/ci.yml` | push 트리거가 feature 브랜치명 하드코딩 → 브랜치 변경 시 CI 침묵 | `on.push` 브랜치 allowlist 제거(모든 브랜치) |

## 상세

### #1 safe_sql — 리터럴 인식 주석 제거 (높음)

**결함.** `sanitize()`는 `_strip_comments(sql)`을 raw SQL에 먼저 적용한 뒤에야
문자열 리터럴을 마스킹했다. 정규식 `--[^\n]*` / `/\*.*?\*/`는 리터럴 내부를 구분하지
못하므로, 값에 `--`가 든 정상 쿼리가 손상됐다.

```
query_sql("SELECT apt_name FROM apt_trade WHERE apt_name = 'A동 3--4'")
  → _strip_comments가 '--4' 이후를 주석으로 제거
  → 실행 SQL "…apt_name = 'A동 3" (미종료 문자열) → DuckDB 오류
```

직전 커밋 `1c89571`(P0-4)이 도입한 "리터럴을 데이터로 취급" 보호는 **검사용 복사본
(`checked`)에만** 적용됐고, 실제 실행 body에는 이미 주석이 제거된 상태라 무력화됐다.

**수정.** `_strip_comments`를 좌→우 단일 패스 스캐너로 교체. 단일 인용부호 문자열
상태(`''` 이스케이프 포함)를 추적하며 **리터럴 밖에서만** `--`/`/* */`를 제거한다.
불필요해진 `_COMMENT_LINE`/`_COMMENT_BLOCK` 정규식은 제거(dead code).

- 리터럴 밖 실제 주석: 정상 제거 → 금칙 키워드가 주석 안에만 있으면 무시.
- 리터럴 안의 `--`/`/*`: 그대로 보존 → 실행 SQL이 유효.
- 리터럴 밖의 `;`(스택 구문)·금칙 키워드: 여전히 차단(회귀 방지 테스트 포함).

### #2 CatalogView — fetch race 방어 (중간)

**결함.** 카드 A 클릭 후(스키마 fetch A) 카드 B를 클릭하면(fetch B), A 응답이 B보다
늦게 도착할 때 `setSchema(A)`가 마지막에 실행돼 `selected=B`인데 A의 컬럼이 표시됐다.
응답 순서가 역전되면 잘못된 스키마가 **지속적으로** 남는다.

**수정.** 단조 증가 `reqIdRef`(useRef) 토큰 도입. `openSchema` 진입 시 토큰을 증가시켜
직전 in-flight 요청을 무효화하고, 응답을 반영하기 전 `reqId === reqIdRef.current`를
확인한다. 카드 닫기(토글) 경로에서도 토큰을 증가시켜 대기 중 응답의 늦은 반영을 막는다.

### #3 /api/eval 계약 + EvalView 방어 (중간)

**결함.** `/api/eval`은 비-dict만 걸러내고 유효한 dict는 그대로 spread했다. 손으로
작성했거나 구버전 `eval_report.json`이 `cases` 키를 빠뜨리면 `{available:true, …}`를
반환 → 프론트 `report.cases.map`이 `undefined.map` TypeError → Eval 탭 렌더 실패.

**수정(올바른 고도).** 계약 경계인 엔드포인트에서 `isinstance(data.get("cases"), list)`
까지 확인해, 렌더 가능한 EvalReport 형태일 때만 `available:true`. 아니면 "eval 먼저
실행" 프롬프트로 degrade. 프론트는 belt-and-suspenders로 `(report.cases ?? [])`.

### #4 web 핸들러 이벤트 루프 블로킹 (낮음)

**결함.** `/api/datasets`, `/api/datasets/{table}/schema`, `/api/catalog`,
`/api/eval`, `/api/traces`, `/api/health`가 `async def`이면서 내부에서 동기 DuckDB
커넥션/쿼리·파일 I/O를 직접 호출 → 단일 이벤트 루프가 블로킹돼 동시 `/api/ask` 등이 대기.

**수정.** 순수 동기 read-only 핸들러를 `def`로 전환. Starlette가 sync 핸들러를
스레드풀에서 실행하므로 이벤트 루프를 막지 않는다. 에이전트 코루틴을 await하는
`/api/ask`만 `async def` 유지.

### #5 CI push 브랜치 하드코딩 (낮음)

**결함.** `on.push.branches: [main, verification-hardening]` — feature 브랜치명이
박혀 있어 다른 브랜치로 작업이 옮겨가면 push CI가 조용히 실행되지 않는다(PR만 트리거).

**수정.** `on.push` 브랜치 allowlist 제거 → 모든 push·PR에서 실행. concurrency 취소
설정은 유지.

## 추가된 테스트

**백엔드 (`tests/`)**
- `test_safe_sql.py` (+6): 리터럴 내 `--` 보존·인용부호 균형, 리터럴 내 `/* */` 보존,
  실제 주석 제거, 주석 안 금칙 키워드 무시, 리터럴 뒤 스택 구문은 여전히 차단.
- `test_web_api.py` (+2): `cases` 없는 dict → `available:false`, `cases` 비-리스트 → `available:false`.

**프론트엔드 (`frontend/src/views/`)**
- `CatalogView.test.tsx` K8: deferred promise로 응답 순서를 역전시켜, 이전 카드의 stale
  스키마 응답이 무시되는지 검증.
- `EvalView.test.tsx` E7: `available:true`인데 `cases` 누락 시 크래시 없이 요약만 렌더.

## 검증 결과

| 대상 | 명령 | 결과 |
|------|------|------|
| 백엔드 (모듈 + integration/MCP 서브프로세스 E2E) | `pytest -q` (integration 포함) | **94 passed** |
| 프론트엔드 타입 | `tsc --noEmit` | **통과** |
| 프론트엔드 유닛/컴포넌트 | `vitest run` | **28 passed** (5 파일) |
| safe_sql 표적 동작 | 스탠드얼론 스크립트 | 리터럴 보존·주석 제거·스택 차단 모두 OK |

- integration 테스트(`test_mcp_integration.py`)가 MCP 서버를 subprocess로 띄우고
  stdio 툴콜을 돌리는 end-to-end 경로를 커버 → 파이프라인 `ingest → DuckDB → MCP
  server → 툴` 구간을 오프라인(mock) 검증.
- Ollama가 필요한 에이전트 전체 루프(`pubdata-eval`, `/api/ask`)는 이 환경/CI 범위 밖
  (프로젝트 정책상 제외). 해당 계약은 `test_eval_contract.py`가 오프라인 고정.
- `ruff`는 이 환경 미설치라 lint는 미실행(도구 부재).

## 변경 파일

```
.github/workflows/ci.yml                |  4 ++-
frontend/src/views/CatalogView.tsx      | 16 +++-   frontend/src/views/CatalogView.test.tsx | 39 +++
frontend/src/views/EvalView.tsx         |  2 +-    frontend/src/views/EvalView.test.tsx    | 15 +++
src/pubdata_mcp/server/safe_sql.py      | 54 +++++   tests/test_safe_sql.py                  | 42 +++
src/pubdata_mcp/web/app.py              | 28 ++++    tests/test_web_api.py                   | 23 +++
```

---

# 2차 수정 (2026-07-22): safe_sql 큰따옴표 식별자 미인식

1차 수정 직후 재리뷰(`/code-review` high recall)에서, `safe_sql`의 문자열 추적이
**홑따옴표(`'…'`)만** 인식하고 **큰따옴표 식별자(`"…"`)를 구분하지 않는** 동일 근원의
결함 2건이 추가로 드러났다. 둘 다 재현 검증했다.

## 결함 (동일 근원, 두 발현)

### #A 가드 우회 (높음) — 검증됨

```
sanitize("SELECT \"x'y\" AS c ; DROP TABLE t WHERE z='a'", 100)  → 우회 통과(수정 전)
```

`sanitize`는 구조 검사를 위해 `checked = _STRING_LIT.sub(" ", body)`로 문자열을
공백 마스킹했다. `_STRING_LIT`은 `'…'`만 인식하므로, 큰따옴표 식별자 `"x'y"` **안의**
`'`를 문자열 시작으로 오인 → 뒤의 `z='a'`의 `'`와 짝지어 `' ; DROP TABLE t WHERE z='`
구간을 통째로 마스킹했다. 그 결과 `checked`에서 `;`와 `DROP`이 사라져 **stacked-statement
검사와 forbidden-keyword 검사 둘 다 통과**, 반환 쿼리에는 `; DROP TABLE t`가 그대로 남았다.

read-only 커넥션이 실제 DROP은 막지만, 모듈 독트린("실행 *전에* 거부하며 커넥션 플래그에만
의존하지 않는다")이 깨진 **방어심층 우회**다. read-only가 허용하는 일부 연산을 밀어넣을
여지도 생긴다.

### #B 쿼리 손상 (중간) — 검증됨

```
sanitize('SELECT 1 FROM t WHERE "col--x" = 1', 100)  → 'SELECT 1 FROM t WHERE "col LIMIT 100'(수정 전)
```

`_strip_comments` 스캐너가 큰따옴표 식별자를 인식하지 않아, 식별자 `"col--x"` 안의 `--`를
라인 주석으로 처리해 이후를 삭제 → 미종료 식별자로 DuckDB 오류. 1차 수정이 홑따옴표
리터럴의 동일 결함은 고쳤지만 식별자에는 같은 blindness가 남아 있었다.

## 수정 (올바른 고도 — 근원 일반화)

문자열 추적을 `'…'`와 `"…"` **양쪽**으로 확장. 특수 케이스를 덧대지 않고 스캐너/마스킹의
"인용 영역" 개념 자체를 일반화했다.

- **마스킹** `_STRING_LIT` → `_QUOTED`: `'(?:[^']|'')*'` **또는** `"(?:[^"]|"")*"`
  (각각 `''`/`""` 이스케이프)를 좌→우로 매칭. 식별자를 통째로 소비하므로 내부 `'`가
  따옴표 짝을 깨뜨리지 못한다. 부수 효과로 `"drop"`·`"select"` 같은 **키워드형 인용
  식별자를 데이터로 허용**(기존 false-positive 거부 개선).
- **주석 제거** `_strip_comments`: `in_ident`(큰따옴표, `""` 이스케이프) 상태 추가.
  `in_string`과 상호배타. 식별자 안의 `--`/`/* */`는 보존.

## 추가된 테스트 (`tests/test_safe_sql.py` +6)

- `test_quote_in_double_quoted_identifier_does_not_hide_stacked_statement` — #A 보안 회귀.
- `test_paired_quotes_across_two_identifiers_does_not_hide_keyword` — 식별자 2개로 짝지어 키워드 숨기기 차단.
- `test_double_dash_inside_quoted_identifier_is_preserved` / `..._block_comment_..._preserved` — #B.
- `test_quoted_identifier_matching_a_keyword_is_allowed` — 인용 식별자=데이터.
- `test_escaped_double_quote_identifier_is_handled` — `""` 이스케이프.

## 검증

| 항목 | 결과 |
|------|------|
| 표적 검증(우회 3종 REJECT / 손상 2종 PASS·intact / 인용식별자 2종 PASS / 기존 회귀 5종) | 12/12 OK |
| 인접 엣지(문자열 내 `"` 데이터, 불균형 따옴표가 `;` 못 숨김, 빈 식별자) | 3/3 OK |
| `pytest -q` (모듈 + integration/MCP 서브프로세스 E2E) | **100 passed** (safe_sql 36) |

**불변식 재확립**: 인용 영역(문자열·식별자) 밖의 `;`·금칙 키워드·file-func는 여전히 전부
차단. 불균형 따옴표는 아무것도 마스킹하지 않으므로 `;`를 숨길 수 없다(무매칭 → 원본 노출 →
거부).

---

# 3차 수정 (2026-07-31): 검증 강화 브랜치 리뷰 5건

`verification-hardening` 브랜치에 대한 `/code-review`에서 나온 지적 5건.

| # | 심각도 | 위치 | 증상 | 수정 |
|---|---|---|---|---|
| 1 | 높음 | `server/safe_sql.py` | 인용 구간을 공백으로 마스킹해, `;` 뒤가 전부 인용 구간이면 `rstrip(";")`이 세미콜론까지 지워 stacked 검사가 무력화 | 인용 구간을 공백이 아닌 자리표시자(`_MASK`)로 접어 두 사본의 trailing 세미콜론 판정을 일치시킴 |
| 2 | 중간 | `server/safe_sql.py` | file-function 검사가 식별자를 마스킹한 사본에서 돌아 `"read_csv"(...)`가 정규식에 도달하지 못함 | `_scan`이 식별자만 벗겨낸 세 번째 사본(`idents`)을 내주고 그 위에서 검사 |
| 3 | 중간 | `server/app.py` | 화이트리스트 통과 식별자를 f-string으로 감싸기만 해, 이름 안의 `"`가 인용을 탈출 | `sql_ident.quote_ident()` 신설, 스토어·MCP 툴이 공유 |
| 4 | 낮음 | `store/__init__.py` | "호출자는 `duckdb_store`를 직접 import하지 않는다"는 문서가 `catalog.py`·`server/app.py`에서 이미 위반 | 두 모듈을 계약 import로 되돌림 |
| 5 | 낮음 | `web/app.py` | `/api/traces?limit=0`이 `lines[0:]`이 되어 트레이스 로그 전체 반환 | 엔드포인트에서 `[1, 200]` 강제 + `read_recent` 하한 가드 |

## 근원

1·2는 같은 뿌리다. `_scan`의 검사 사본이 인용 구간을 **공백**으로 접었고, 그 선택이 두 방향으로
샜다 — 공백이라서 `strip()`/`rstrip(";")`에 함께 지워졌고(#1), 내용이 사라져서 인용된 함수명이
검사에 보이지 않았다(#2). 수정은 사본을 하나 더 분리했다: `idents`는 이중 따옴표 식별자의 내용을
보존해 file-function 검사에 노출하고, `checked`는 자리표시자(`_MASK`, 공백이 아닌 `?`)로 통일해
trailing 세미콜론 판정이 두 사본에서 어긋나지 않게 했다.

3은 "화이트리스트 검증 = 안전"이라는 잘못된 등식이었다. 검증은 이름이 *존재한다*는 것만
증명하지, 문자 구성(따옴표 포함 여부)은 증명하지 않는다. `sql_ident.quote_ident()`를 신설해
store와 server 양쪽이 같은 escape 규칙을 쓰게 했다(store 내부에만 있던 `_quote_ident`는
제거). `server/app.py`의 `price_stats` 주석도 `correlate`와 같은 잘못된 근거("화이트리스트
검증만으로 안전")를 담고 있어 함께 정정했다.

4는 문서와 코드의 불일치였다: `store/__init__.py`는 "호출자는 `duckdb_store`를 직접 import하지
않는다"고 약속했지만 `catalog.py`와 `server/app.py`가 이미 이를 어기고 있었다. 두 모듈을 계약
import(`list_tables`/`table_schema`/`run_query`)로 되돌리는 김에, `store/base.py`의 독스트링
한 문장도 정정했다 — "프로덕션이 `from ..store import duckdb_store` 형태로 쓴다"는 근거가 이번
수정 이후로는 사실이 아니게 됐기 때문이다(지금은 이 형태를 쓰는 프로덕션 호출자가 없다).

5는 `read_recent`의 `lines[-limit:]`가 `limit=0`에서 슬라이스 전체를 내주는, 파이썬 슬라이스
관용의 흔한 함정이었다 — "0건 요청"이 "전부"로 뒤집힌다. 엔드포인트(`Query(ge=1, le=200)`)와
`read_recent` 자체(`limit <= 0` 가드) 두 곳 모두 막아 방어심층을 유지했다.

## 추가된 테스트

함수 기준 +9, `@pytest.mark.parametrize` 확장을 포함한 테스트 케이스 기준 +16 (스위트 전체는
121 → 137).

- `test_safe_sql.py` (+4 함수 / +10 케이스): 인용된 file-access 함수명 4종 거부(parametrize),
  인용된 `read_` 컬럼명 허용 유지, 인용 구간 뒤에 숨은 stacked statement 4종 거부(parametrize),
  인용 구간 뒤 trailing 세미콜론 허용 유지.
- `test_server_tools.py` (+2 함수 / +2 케이스): `"`가 든 테이블명(`price_stats`)·컬럼명
  (`correlate`)이 실제 마트에서 정상 동작.
- `test_web_api.py` (+2 함수 / +3 케이스): `limit=0`·`limit=-5` 거부(parametrize), 정상
  `limit` 허용.
- `test_observability_eval.py` (+1 함수 / +1 케이스): `read_recent(0)`·`read_recent(-5)`가
  빈 리스트를 반환.

## 검증

| 항목 | 결과 |
|---|---|
| `uv run pytest` (integration 포함) | **137 passed**, 1 warning in 4.37s — 경고는 기존 서드파티 `StarletteDeprecationWarning`(`fastapi/testclient.py`가 쓰는 httpx 유래)이며 이번 변경과 무관 |
| `cd frontend && npm run typecheck` | **통과** (`tsc --noEmit` 에러 없음) |
| `cd frontend && npm run test` | **28 passed** (5 파일) |

# 4차 수정 (2026-07-31): 3차 수정에 대한 최종 브랜치 리뷰

3차 수정 7개 커밋(`0089702..c17d591`)을 대상으로 한 최종 브랜치 리뷰에서 나온 지적.
3차가 닫은 `safe_sql` 구멍 두 건과 **같은 부류**의 누락이 하나 더 있었고, 그것을 고치는
과정에서 성격이 다른 우회 경로가 하나 더 드러났다.

| # | 심각도 | 위치 | 증상 | 수정 |
|---|---|---|---|---|
| 1 | 중간 | `server/safe_sql.py` | `_FILE_FUNC`이 `parquet_metadata`·`parquet_schema` 등 `parquet_*` 메타데이터 함수를 놓쳐 정적 가드를 통과 | 정규식에 `parquet_[a-z_]*` 추가 |
| 2 | 중간 | `server/safe_sql.py` | `query('...')`에 넘긴 인용 문자열이 그 자체로 실행되는 SQL인데, `checked`·`idents` 양쪽에서 마스킹돼 안에 숨긴 `read_csv(...)`·금칙 키워드를 검사가 전혀 보지 못함 | 정규식에 `query` 추가 |
| 3 | 중간 | `store/AGENTS.md` | "식별자 보간은 항상 `"..."`로 인용한다"가 3차에서 정정한 `CLAUDE.md` 규약과 모순 — store에서 작업하는 에이전트를 3차가 없앤 결함으로 되돌림 | 2단 규칙(whitelist + `quote_ident()`)으로 정정 |
| 4 | 낮음 | `server/AGENTS.md` | `..store.duckdb_store` 참조가 3차 이후 노후화 | 계약 import 형태로 정정 |
| 5 | 낮음 | `pubdata_mcp/AGENTS.md` | Key Files 표에 신설 모듈 `sql_ident.py` 누락 | 행 추가 |
| 6 | 낮음 | `web/app.py`·`README.md`·`web/AGENTS.md` | `/api/traces`의 `[1, 200]` 경계가 세 곳 모두 미기재 | 세 곳에 명시 |
| 7 | 낮음 | `tests/test_server_tools.py` | 인용 회귀 테스트가 악성 이름을 `quote_ident()` 자신으로 만들어, 그 함수가 깨지면 실패가 assertion이 아니라 setup에서 남 | setup DDL을 손으로 escape한 리터럴로 고정 |
| 8 | 낮음 | `tests/` | `quote_ident()`에 대한 직접 단위 테스트 부재 | `tests/test_sql_ident.py` 신설 |

## 근원

1은 3차의 #2와 완전히 같은 부류다. `_FILE_FUNC`은 이름 목록이므로 목록에서 빠진 함수는
그냥 통과한다. `duckdb_functions()`로 확인하면 `parquet_metadata`·`parquet_schema`·
`parquet_file_metadata`·`parquet_full_metadata`·`parquet_kv_metadata`·`parquet_bloom_probe`가
전부 로컬 경로를 VARCHAR로 받아 읽는다. `parquet_[a-z_]*` 하나로 함께 잡는다
(`[a-z_]*_scan`이 이미 잡던 `parquet_scan`과 겹치지만 무해하다).

2는 성격이 다르다. `query()`는 파일 함수가 아니라 **인용 문자열 하나를 SQL로 실행하는**
테이블 함수다. 인용 구간은 `checked`와 `idents` 양쪽에서 마스킹되는 것이 설계상 옳으므로
(그래야 `'drop'` 같은 데이터가 가드를 건드리지 않는다), 그 안에 든 SQL은 구조 검사에
원리적으로 보이지 않는다. 사본을 더 만들어 해결할 문제가 아니라 호출 자체를 이름으로
거부해야 하는 경우다. `query_table`은 테이블명만 받아 카탈로그를 조회할 뿐 SQL을 실행하지
않으므로 대상이 아니다.

**한 가지 정정을 기록해 둔다.** 2를 처음 발견했을 때 "`query('SELECT * FROM
read_csv(''/etc/hosts'')')`가 read-only 커넥션에서 파일을 읽어내는 것을 확인했다"고
적었으나, **이는 사실이 아니었다.** 그 재현은 `enable_external_access=False`를 주지 않은
평범한 read-only 커넥션에서 이뤄진 것이고, `duckdb_store.connect(read_only=True)`가 실제로
여는 방식으로 다시 검증하면 `PermissionException: Cannot access file ... file system
operations are disabled by configuration`으로 막힌다. 즉 1도 2도 **sandbox 탈출이 아니라
1차 방어선(실행 전 정적 거부)의 구멍**이며, 엔진 플래그 방어선은 두 경우 모두 살아 있었다.
2단 방어가 실제로 작동한 사례로 남긴다.

3은 문서가 코드보다 오래 사는 문제였다. 3차가 `CLAUDE.md`의 규약을 고쳤지만
`store/AGENTS.md`에 같은 취지의 낡은 규칙이 남아, 그 디렉터리에서 작업하는 에이전트에게는
정정 이전 규칙이 여전히 유효해 보였다. 4·5·6도 같은 부류의 노후화다 — 코드를 고칠 때
그 코드를 설명하는 문서를 함께 훑어야 한다는 것을 다시 확인했다.

7은 회귀 테스트가 검증 대상 함수에 스스로 의존하던 문제다. `quote_ident()`가 깨지면
테스트는 실패하되 "보안 회귀"가 아니라 "fixture 고장"처럼 읽힌다.

## 추가된 테스트

함수 기준 +7, 케이스 기준 +21 (스위트 전체는 137 → 158).

- `test_safe_sql.py` (+3 함수 / +17 케이스): file-access 함수 parametrize를 6 → 13종으로,
  인용 철자 parametrize를 4 → 11종으로 확장(`parquet_*` 6종 + `query`를 양쪽 철자 모두).
  `query()` 중첩 SQL 우회 회귀 1건. `parquet_count`·`query_id`처럼 이름만 비슷한
  컬럼이 계속 허용되는지 확인하는 비회귀 2건.
- `test_sql_ident.py` (+4 함수 / +4 케이스, 신규): 평범한 식별자 무변경 래핑, 내장 `"`의
  이중화, 따옴표만으로 이뤄진 이름, 출력이 단일 well-formed 인용 식별자인지.
- `test_server_tools.py`: 테스트 수 변화 없음. 기존 2건의 setup DDL만 손으로 escape한
  리터럴로 교체.

## 검증

| 항목 | 결과 |
|---|---|
| `pytest` (integration 포함) | **158 passed**, 1 warning in 5.05s — 경고는 3차와 동일한 서드파티 `StarletteDeprecationWarning`이며 증가하지 않았다 |
| `cd frontend && npm run typecheck` | **통과** (`tsc --noEmit` 에러 없음) |
| `cd frontend && npm run test` | **28 passed** (5 파일) |
| `ruff check` | **실행하지 못했다** — `ruff`가 venv·PATH 어디에도 설치돼 있지 않다. `CLAUDE.md`는 lint를 `ruff check`로 적고 있으므로 이 브랜치의 lint는 미검증 상태다 |
| 가드 스팟체크 | `parquet_metadata(...)`·`parquet_schema(...)`와 인용 철자 `"parquet_metadata"(...)` 모두 거부, `SELECT parquet_count FROM t`·`SELECT read_count FROM apt_trade`·일반 `GROUP BY` 집계는 그대로 허용(오탐 없음) |
