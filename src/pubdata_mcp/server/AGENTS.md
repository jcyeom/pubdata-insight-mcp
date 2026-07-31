<!-- Parent: ../AGENTS.md -->
<!-- Generated: 2026-07-20 | Updated: 2026-07-20 -->

# server

## Purpose
데이터마트를 MCP 프로토콜로 노출하는 FastMCP 서버 (stdio 트랜스포트). LLM이 호출할 수 있는 툴 5개와
카탈로그 리소스 1개를 제공하며, 그중 `query_sql`은 **이 저장소의 핵심 보안 지점**인 read-only SQL
가드를 통과해야만 실행됩니다. `pubdata-server`로 단독 실행해 Claude Desktop / MCP Inspector에
연결할 수 있고, `host/agent.py`가 subprocess로 띄우는 대상이기도 합니다.

## Key Files

| File | Description |
|------|-------------|
| `__init__.py` | 패키지 docstring만 |
| `app.py` | `FastMCP("pubdata-mcp")` 인스턴스. 툴 `list_datasets` / `describe_schema` / `query_sql` / `price_stats` / `correlate`, 리소스 `pubdata://catalog`, 엔트리포인트 `main()` |
| `safe_sql.py` | `sanitize(sql, max_rows)` 정적 SQL 검증 + `UnsafeSQLError`. `FORBIDDEN` 키워드 집합과 주석 제거·LIMIT 강제 로직 |

## For AI Agents

### Working In This Directory

**`safe_sql.py`를 수정할 때는 극도로 신중하세요.** 5가지 규칙이 모두 유지돼야 합니다:
1. 주석 제거 후 **단일 문장**만 허용 (후행 세미콜론 1개는 허용, 그 외 `;` 포함 시 거부)
2. 첫 단어가 `select` 또는 `with`여야 함 (`EXPLAIN`도 거부됨)
3. `FORBIDDEN` 키워드가 **토큰으로** 등장하면 거부 (insert/update/delete/drop/attach/copy/pragma/set/load 등)
4. `_FILE_FUNC` 차단 — DuckDB는 키워드가 아니라 테이블 함수(`read_csv(`, `glob(`, `*_scan(`)로
   로컬 파일에 닿으므로 `FORBIDDEN`만으로는 못 막습니다
5. LIMIT 강제 — 이미 LIMIT이 있으면 `SELECT * FROM (...) AS _capped LIMIT n`으로 감싸 상한을 덮어씀

가드를 완화하는 변경(키워드 제거, 다중문 허용 등)은 하지 마세요. DuckDB read-only 커넥션은
**두 번째** 방어선일 뿐이며, 가드는 에이전트에게 명확한 에러를 되돌려 주는 역할도 합니다.

**인용 구간 처리는 `_scan()` 하나가 단독으로 소유합니다.** 좌→우 단일 패스로 `cleaned`(실행용,
인용 원문 유지)와 `checked`(검사용, 인용 구간을 공백으로 축약)를 동시에 만듭니다. 이 둘을
따로 계산하는 구조로 되돌리지 마세요 — 마스킹과 주석 제거가 인용 경계를 다르게 판단해
가드가 우회된 회귀가 두 번 있었습니다. 인식 구간은 `'...'`(`''`), `"..."`(`""`),
`$$...$$` / `$tag$...$tag$`, `E'...'`(백슬래시 이스케이프) 네 종류이고, 미종료 구간은
마스킹하지 않고 **거부**합니다. 새 인용 문법을 지원하려면 `_quoted_span_end()` 한 곳만 고치면
됩니다. 수정 시 `tests/test_safe_sql.py`(50 케이스)를 반드시 함께 돌리세요.

- 툴에서 SQL 식별자를 문자열 보간할 때는 **반드시 화이트리스트로 먼저 검증**하세요:
  - `price_stats`는 `allowed_groups` 상수 집합으로 `group_by`를 검증
  - `correlate`는 `list_tables()` / `table_schema()`로 라이브 스키마를 조회해 테이블·컬럼을 검증
  새 툴을 추가할 때도 이 패턴을 따르세요. 검증 없는 f-string 보간은 금지입니다.
- 내부에서 만든 SQL도 예외 없이 `sanitize()`를 거쳐 실행합니다 (`price_stats`, `correlate` 참고).
- **`list_datasets` / `describe_schema` / `catalog_resource`는 `catalog.py`를 호출하는 얇은 래퍼입니다.**
  여기에 로직을 다시 구현하지 마세요 — 웹 API가 같은 함수를 공유합니다.
- 툴은 예외를 던지는 대신 `{"error": "..."}`를 반환합니다. 에러 문구는 에이전트가 읽고 스스로
  복구할 수 있도록 다음 행동을 지시하는 형태로 쓰세요 (예: "Call list_datasets first.",
  "Use describe_schema.").
- **툴 docstring은 곧 LLM에게 전달되는 툴 설명**입니다 (`_mcp_tools_to_ollama`가 그대로 사용).
  언제 이 툴을 써야 하는지를 명시적으로 적으세요.
- `correlate`의 조인 키 후보는 `("obs_date", "region_code")`로 하드코딩돼 있습니다. 새 공유 키를
  도입하려면 여기와 커넥터 스키마를 함께 갱신해야 합니다.
- stdio 트랜스포트이므로 **stdout에 아무것도 출력하지 마세요** — 프로토콜 스트림이 오염됩니다.

### Testing Requirements
- **SQL 관련 변경 시 `uv run pytest tests/test_safe_sql.py` 필수.** 금칙문 거부, 스택 쿼리 거부,
  LIMIT 래핑, WITH 허용, 빈 쿼리 거부를 검증합니다.
- 가드에 새 규칙을 추가하면 대응하는 테스트 케이스도 추가하세요.
- 툴 스키마/궤적을 바꾸면 `uv run pubdata-eval`로 에이전트가 여전히 올바른 툴을 고르는지 확인.

## Dependencies

### Internal
- `..catalog` — 데이터셋 목록/스키마/카탈로그 텍스트
- `..store` — 계약 callable `run_query`, `list_tables`, `table_schema` (`duckdb_store`를 직접 import하지 않는다)
- `..sql_ident` — `quote_ident()` (`correlate`/`price_stats`의 식별자 보간)
- `..config` — `settings.max_rows`
- 소비자: `..host.agent` (subprocess `python -m pubdata_mcp.server.app`)

### External
- `mcp` — `mcp.server.fastmcp.FastMCP`

<!-- MANUAL: -->
