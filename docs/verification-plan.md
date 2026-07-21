# 모듈별 검증 계획

작성일: 2026-07-20 · 대상 커밋: `0218c0e` + 미커밋 변경분(카탈로그 추출 리팩터링)

## 0. 현재 베이스라인 (실측)

| 스위트 | 명령 | 결과 |
|---|---|---|
| Python | `.venv/bin/python -m pytest -q` | **38 passed** (1.32s) |
| 프론트엔드 | `cd frontend && npx vitest run` | **26 passed** (5 files, 0.94s) |
| 타입체크 | `cd frontend && npx tsc --noEmit` | exit 0 |
| MCP stdio | 라운드트립 스모크 | 툴 5개 + `pubdata://catalog` 등록·호출 OK |

합계 64개 통과. **프론트엔드는 이미 잘 덮여 있으므로 이 계획의 우선순위 대상이 아닙니다.**

미설치: `pytest-cov`, `respx`(httpx 모킹). CI: **`.github/` 디렉터리 자체가 없음** —
`CLAUDE.md`는 eval이 "CI 연동됨"이라 기술하지만 사실이 아닙니다.

---

## 1. 우선순위 P0 — 검증 중 발견된 실제 결함 → **수정 완료 (2026-07-20)**

아래 3건은 계획 수립 과정에서 **실행으로 재현 확인**했고, 이후 TDD로 수정했습니다.
각 항목의 "수정" 절에 적용 내용과 검증 결과를 남깁니다. P0-4도 해소 완료(리터럴 인식).

수정 후 스위트: **54 passed** (Python, 기존 38 + 신규 16). 원래 재현 명령을 그대로 재실행해
모두 차단됨을 확인했고, MCP stdio 경로에서도 정상 쿼리 동작 / 공격 거부를 확인했습니다.

### P0-1 [HIGH] `query_sql`로 임의 파일 읽기 가능

`safe_sql.sanitize`는 금칙 **키워드**만 검사하므로 DuckDB의 파일 접근 **함수**를 막지 못하고,
read-only 커넥션도 이를 차단하지 않습니다. end-to-end로 확인:

```python
query_sql("SELECT * FROM read_csv_auto('/tmp/probe.csv')")
# -> {'columns': ['secret'], 'rows': [['value123']], 'row_count': 1}
query_sql("SELECT * FROM glob('/tmp/probe*')")
# -> {'columns': ['file'], 'rows': [['/tmp/probe.csv']]}
```

`read_parquet`, `read_csv`도 동일하게 통과. LLM 에이전트에 노출된 툴이므로, 프롬프트 인젝션이
곧 임의 파일 읽기로 이어집니다. `sanitize()` 주석의 "이중 방어" 전제가 이 경로에서는 성립하지 않음.

- **수정 (2층 방어)**:
  1. `safe_sql.py`에 `_FILE_FUNC` 정규식 추가 — `read_*(`/`*_scan(`/`glob(`/`sniff_csv(`를
     **호출 형태일 때만** 거부(컬럼명 `read_count`는 계속 허용). 에이전트에 명확한 에러 제공.
  2. `duckdb_store.connect(read_only=True)`에 `enable_external_access=False` 적용 —
     이름 블록리스트가 놓치는 미지의 함수까지 엔진에서 차단. 정상 DB 조회는 영향 없음(확인).
- **테스트**: `test_file_access_functions_rejected`(6 케이스 파라미터화),
  `test_column_named_like_a_reader_still_allowed`(과차단 방지),
  `test_run_query_cannot_read_local_files`(sanitize 우회해도 엔진이 차단),
  `test_query_sql_rejects_file_access`(툴 레벨).

### P0-2 [MED] `duckdb_store.table_schema`가 스택 쿼리를 실행

`PRAGMA table_info("{table}")` f-string 보간에 `"` 이스케이프가 없어 주입이 성립합니다:

```python
table_schema('apt_trade") ; PRAGMA table_info("weather')
# -> weather 스키마 반환 (두 번째 문장이 실제로 실행됨)
```

현재 MCP 경로는 `catalog.describe_schema`가 `list_tables()` 화이트리스트로 먼저 걸러
**직접 악용은 불가**하나, 방어가 호출자에게만 의존하는 잠재 결함입니다.

- **수정**: `_quote_ident()` 헬퍼 추가(`"` → `""` 이중화)해 `table_schema`의 `PRAGMA`에 적용.
  주입 페이로드 전체가 단일 식별자로 취급되어 `CatalogException`으로 거부됩니다.
- **테스트**: `test_table_schema_does_not_execute_injected_statement`.
- **주의**: 이제 미지 테이블에 대해 예외가 발생합니다. 상위 호출자(`catalog.describe_schema`,
  `correlate`)가 `list_tables()`로 먼저 거르므로 웹 API는 영향 없음
  (`test_dataset_schema_unknown_returns_error_not_404` 통과 유지).

### P0-3 [MED] `price_stats(table=...)` 미검증

`group_by`만 화이트리스트 검증되고 `table`은 그대로 보간됩니다. `table='apt_trade" WHERE 1=0--'`
는 sanitize를 통과해 DuckDB 바인더까지 도달합니다(주입된 `WHERE`가 파싱됨). 실행은 바인더 에러로
실패하지만, 에러 메시지가 스키마 후보 컬럼명을 노출합니다(정보 노출).

- **수정**: `price_stats`에 `table not in set(duckdb_store.list_tables())` 검증 추가 —
  `correlate`가 이미 쓰던 패턴과 통일. 주입 페이로드가 SQL에 도달하지 않습니다.
- **테스트**: `tests/test_server_tools.py` 신설 — `test_price_stats_rejects_injected_table`,
  `test_price_stats_rejects_unknown_table`, `test_price_stats_rejects_unknown_group_by`,
  `test_price_stats_returns_stats_for_seeded_table`(정상 경로 회귀 방지).

### P0-4 [LOW] sanitize 오탐 → **해소 완료 (2026-07-21)**

정당한 쿼리가 거부됐습니다 — 문자열 리터럴을 파싱하지 않았기 때문:

```python
"SELECT apt_name FROM apt_trade WHERE apt_name = 'drop this'"  # (구) forbidden keyword: drop
"SELECT * FROM apt_trade WHERE dong = 'a;b'"                    # (구) multiple statements
```

**수정 (리터럴 인식)**: `_STRING_LIT` 정규식(`'(?:[^']|'')*'`, `''` 이스케이프 포함)으로
검사 전에 문자열 리터럴을 공백 마스킹한 사본(`checked`)을 만들어, 세미콜론/금칙어/파일함수/
LIMIT 검사를 모두 그 사본으로 수행. **실행되는 쿼리는 원본(리터럴 보존)**. 위 두 쿼리는 이제
통과하며 리터럴이 그대로 유지됩니다.

**보안 회귀 없음(재현 검증)**: 리터럴 *밖*의 공격은 전부 차단 유지 —
`read_csv_auto('/etc/passwd')`, `SELECT 1; DROP...`, `WHERE x='a' ; DROP...`(리터럴 뒤 실제
세미콜론), `glob('/x') WHERE n='ok'` 모두 거부. 테스트: `test_keyword_inside_string_literal_allowed`,
`test_semicolon_inside_string_literal_allowed`, `test_escaped_quote_literal_allowed`(허용),
`test_forbidden_keyword_outside_literal_still_rejected`, `test_file_func_not_hidden_by_literal`(차단).

---

## 2. 우선순위 P1 — 커버리지 공백

### P1-1 `host/agent.py` → **완료 (2026-07-21)**

`tests/test_agent_host.py` 신설(9 테스트). 순수함수 5개 + 루프 4개(`_FakeSession`/`_FakeClient`로
Ollama·stdio 경계만 모킹, 루프 로직은 실제 코드). 검증력은 `run()`의 args 파싱과 max_steps 가드를
각각 일시 변조해 해당 테스트가 실패함을 확인(직후 원복). 아래 표의 항목을 모두 덮었습니다.
전체 스위트 67 passed.

| 대상 | 테스트 | 모킹 |
|---|---|---|
| `_mcp_tools_to_ollama` | 툴 스키마 변환, `description=None`/`inputSchema=None` 폴백 | 불필요(순수함수) |
| `_tool_result_text` | 다중 content 결합, text 없는 항목 스킵, 빈 결과 → `(no output)` | 불필요(순수함수) |
| `run()` 툴콜 루프 | `arguments`가 문자열 JSON일 때 파싱, 파싱 실패 시 `{}` 폴백 | `ollama.AsyncClient`, `stdio_client` |
| `run()` 에러 경로 | `call_tool` 예외 → `error=True`, 트레이스에 기록, 루프 계속 | 동일 |
| `run()` max_steps | 8스텝 소진 시 `(stopped: reached max tool-calling steps)` | 동일 |

순수함수 2개는 즉시 작성 가능(비용 최소·가치 높음). 루프 테스트는 `unittest.mock.AsyncMock`으로
`ollama.AsyncClient.chat`을 스크립팅하고 `ClientSession`을 가짜로 주입 — 의존성 추가 불필요.

### P1-2 mock ↔ eval 골든값 계약 → **완료 (2026-07-21)**

`tests/test_eval_contract.py` 신설(4 테스트). `CASES`의 `expect_values`를 직접 읽어
mock에서 재계산한 값과 대조하므로 이중 관리가 없습니다. 검증력은 mock 가격 계수를
`1500→1501`로 미세 변조해 강남/마포 테스트가 실패함을 확인(직후 원복). Ollama 불필요.
전체 스위트 58 passed.

`eval/cases.py`의 기대값이 mock 생성 공식에서 파생되는데 이를 고정하는 테스트가 없었습니다.
직접 계산해 일치를 확인했습니다:

- `_mock_rows('11680')` 평균 = **166556** (케이스 `avg_gangnam`, `compare_gangnam_mapo`)
- `_mock_rows('11440')` 평균 = **113092** (케이스 `compare_gangnam_mapo`)
- weather↔air_quality 상관 = **-0.9505**, n=28 (케이스 `wind_pm10_correlation`의 `-0.95`)

`apt_trade._mock_rows`의 가격 공식이나 weather/air_quality 시드가 바뀌면 eval이 조용히 깨지고,
**eval은 Ollama가 필요해 CI/오프라인에서 잡히지 않습니다.** Ollama 없이 도는 계약 테스트로
이 3개 값을 고정하는 것이 가장 비용 대비 효과가 큽니다.

- **테스트 (구현됨)**: `test_gangnam_average_satisfies_eval_case`,
  `test_mapo_average_satisfies_compare_case`, `test_wind_pm10_correlation_satisfies_eval_case`,
  `test_list_datasets_case_value_present_in_catalog` — 모두 `CASES`의 `expect_values`를 직접 참조.

### P1-3 MCP 툴 표면 → **완료 (2026-07-21)**

카탈로그 로직이 `catalog.py`로 추출되고 리소스 함수가 `catalog` → `catalog_resource`로 개명된
변경이 **커밋되지 않은 상태**입니다. `test_catalog.py`가 추출된 함수는 덮지만, MCP 툴이 올바르게
위임하는지·리소스가 개명 후에도 등록되는지는 아무도 검증하지 않습니다.

**완료 (2026-07-21)**: `tests/test_mcp_integration.py` 신설(4 테스트, `@pytest.mark.integration`).
서버 subprocess는 별도 프로세스라 임시 mart를 `PUBDATA_DUCKDB_PATH` env로 주입. 커버:
- `test_server_exposes_expected_tools` — 툴 5종 집합
- `test_server_registers_catalog_resource` — `catalog`→`catalog_resource` 개명 후에도 리소스 등록 + 본문 확인
- `test_list_datasets_tool_delegates_to_catalog_module` — 툴 결과 == `catalog.list_datasets()`
- `test_query_sql_tool_rejects_file_access` — P0-1 가드가 실제 MCP 경계에서도 유지

`pyproject.toml`에 `integration` 마커 등록. 분리 확인: 전체 75 / `-m "not integration"` 71+4deselect
/ `-m integration` 4. 검증력은 툴 위임을 무력화해 delegate 테스트가 실패함을 확인(원복).
subprocess 직렬화 특성(리스트 반환 → content 항목 N개)도 이 과정에서 문서화.

### P1-4 `ingest` 실 API 경로 → **완료 (2026-07-21, apt_trade)**

`tests/test_apt_trade_api.py` 신설(4 테스트). `httpx.get`을 monkeypatch로 대체해 XML 파싱·
`resultCode` 게이트·필드 정규화·행 스킵을 네트워크/키 없이 검증. 검증력은 콤마 제거와 resultCode
게이트를 각각 변조해 확인(직후 원복). 전체 71 passed.
**남음**: `weather`/`air_quality`는 현재 mock 전용이라 API 경로가 없음(생기면 동일 패턴 적용).

`apt_trade._fetch_api`의 XML 파싱·`resultCode` 에러 처리·타입 변환이 검증되지 않았습니다
(mock 경로만 `test_pipeline.py`가 간접 커버). 검증 항목:

- 정상 XML → 행 정규화(`dealAmount` 콤마 제거, `dealMonth` zfill, `float`/`int` 변환)
- `resultCode`가 `00`/`000`이 아닐 때 `RuntimeError`
- `amount`/`year` 누락 항목 스킵
- 미지 `region_code`의 `sido`/`sigungu` 빈 문자열 폴백

`respx` 설치 필요(또는 `httpx.MockTransport`로 의존성 없이 처리 — 후자 권장).

### P1-5 `config` / `scripts_entry` → **부분 완료 (2026-07-21, scripts_entry)**

`tests/test_scripts_entry.py` 신설(3 테스트). `ingest_main`을 `sys.argv` monkeypatch로
구동 — 적재 성공, 기본 인자, 잘못된 dataset 시 `argparse` 종료(`SystemExit`).
`scripts_entry.py` 0%→95%. **남음**: `config`의 `PUBDATA_*` 오버라이드는 이미 100%
커버(`test_apt_trade_api`/통합에서 env 주입으로 간접 검증)라 별도 테스트 불필요로 판단.

함께 채운 커버리지 공백:
- `server/app.py` `correlate` 에러 분기 3종(테이블/컬럼/조인키 없음) →
  `test_server_tools.py`에 추가(74%→79%).
- `host/agent.py` JSON 인자 파싱 실패 시 `{}` 폴백 → `test_agent_host.py`에 추가(90%→92%).

---

## 3. 우선순위 P2 — 인프라

### P2-1 CI 워크플로 신설 → **완료 (2026-07-21)**

`.github/workflows/ci.yml` 신설. push/PR 트리거, 두 잡 병렬:
- **backend**: `astral-sh/setup-uv` → `uv sync --frozen --extra dev` → `uv run pytest -q`
  (integration 포함, Ollama 불필요이므로 75개 전부 실행)
- **frontend**: `setup-node@20` + npm 캐시 → `npm ci` → `npm run typecheck` → `npm test`

`concurrency`로 같은 ref의 이전 실행 취소. `pubdata-eval`은 Ollama 필요라 제외 —
P1-2의 계약 테스트(`test_eval_contract.py`)가 eval 골든값 회귀를 오프라인에서 대신 감지.
`CLAUDE.md`의 부정확한 "CI 연동됨" 문구도 실제에 맞게 수정.
로컬 검증: YAML 파싱 + backend `pytest` 재현(75 passed). (uv 명령은 로컬 미설치라
setup-uv가 CI에서 설치; frontend 명령은 앞선 tsc/vitest 통과로 확인.)

### P2-2 커버리지 계측 → **측정 완료 (2026-07-21)**

`pytest-cov`를 로컬에 임시 설치해 `--cov=src/pubdata_mcp --cov-report=term-missing` 측정.
**전체 82%** (567 stmts, 101 miss). 주요 공백(우선순위 순):

| 모듈 | Cover | 미검증 핵심 |
|---|---|---|
| `scripts_entry.py` | **0%** | ingest CLI 진입점 전체 (P1-5) |
| `eval/run.py` | 42% | `_seed_if_empty`/`_run_all`/`main` — Ollama·출력 경로(테스트 난이도 높음) |
| `server/app.py` | 74% | `correlate` 에러 분기(테이블/컬럼/조인키 없음), 각 툴 에러 경로, `main` |
| `observability.py` | 83% | best-effort 예외 처리 경로 |
| `web/app.py` | 89% | `/api/ask`(agent 호출), hint HTML, `main` |
| `host/agent.py` | 90% | JSON 인자 파싱 실패 폴백(114-115), `main` |

주의: MCP 통합 테스트는 subprocess에서 돌아 커버리지에 잡히지 않으므로, `server/app.py`
실제 커버리지는 표시된 74%보다 높습니다(정상 경로는 통합 테스트가 덮음).

**CI 통합은 보류**: 상시 `--cov` 게이트로 만들려면 `pytest-cov`를 `dev` extra + `uv.lock`에
추가해야 하는데, 로컬에 `uv`가 없어 lock 갱신 불가(→ `uv sync --frozen`이 깨짐). 측정은
진단 목적으로 일회성 수행하고, 계측 후 `pytest-cov`는 제거해 재현성 유지.

데이터가 가리킨 다음 작업(**모두 완료 2026-07-21**): P1-5(scripts_entry 0%→95%),
`correlate` 에러 분기, `agent` JSON 폴백. 재측정 결과 **전체 82%→87%**, 82 passed.
남은 공백은 대부분 `main()`/`if __name__` 가드와 subprocess 통합에서만 실행되는 툴
래퍼(25,31행)라 우선순위 낮음.

---

## 4. 실행 순서

의존 관계를 반영한 웨이브:

**웨이브 A — 완료 (2026-07-20)**
- ~~P0-1 수정 + 테스트~~ ✅
- ~~P0-2, P0-3 수정 + 테스트~~ ✅ (P0-1과 함께 처리)

**웨이브 B — 완료 (2026-07-21)**
- ~~P1-2 mock↔eval 계약 테스트~~ ✅
- ~~P1-1 순수함수 + 툴콜 루프 테스트~~ ✅
- ~~P1-4 커넥터 API 경로 테스트 (apt_trade)~~ ✅

**웨이브 C**
- ~~P1-3 MCP 통합 테스트 (integration 마커 분리)~~ ✅ (2026-07-21)
- ~~P2-1 CI 워크플로~~ ✅ (2026-07-21)
- ~~P2-2 커버리지 계측 → 남은 공백 재평가~~ ✅ (2026-07-21, 87%)
- ~~P1-5 scripts_entry + correlate/agent 공백 채움~~ ✅ (2026-07-21)

**웨이브 D**
- ~~P0-4 오탐 처리 (리터럴 인식 파서 도입)~~ ✅ (2026-07-21)

---

## 5. 미해결 / 결정 필요

- ~~P0-1~P0-3을 이번 범위에서 고칠 것인가~~ → 수정 완료. **아직 커밋되지 않았습니다.**
- **미커밋 변경분을 어떻게 커밋할 것인가.** 현재 작업 트리에는 (a) 이전 세션의 카탈로그 추출
  리팩터링, (b) 이번 P0 보안 수정이 섞여 있습니다. 성격이 다르므로 분리 커밋을 권장합니다.
- **P0-4의 오탐을 버그로 볼 것인가 수용 가능한 트레이드오프로 볼 것인가.** 이번 수정으로
  자동 해소되지 않았습니다(리터럴 파서를 도입하지 않고 정규식 차단만 추가했으므로).
- **`_FILE_FUNC` 블록리스트의 유지보수 부담.** DuckDB가 새 파일 접근 함수를 추가하면 1층은
  놓칩니다. 2층(`enable_external_access=False`)이 이를 받아내도록 설계했으나, 확장 설치 등으로
  read-only 커넥션 설정이 우회될 여지는 재검토 필요.
- 세션 초기 `find`에 프론트엔드 테스트 파일 5개가 잡히지 않았다가 이후 나타난 현상이 있었습니다.
  파일 mtime(11:32)은 현 세션 시작 이전이라 이전 세션 산출물로 보이나, 원인은 규명되지 않았습니다.
