<!-- Parent: ../AGENTS.md -->
<!-- Generated: 2026-07-20 | Updated: 2026-07-20 -->

# store

## Purpose
DuckDB 데이터마트 접근 계층. 커넥터 출력을 idempotent하게 적재하고, 조회는 **read-only 커넥션**으로
수행합니다. 쓰기(`load_rows`)와 읽기(`list_tables`/`table_schema`/`run_query`)가 명확히 분리되어 있고,
읽기 경로는 MCP 서버가 노출하는 유일한 데이터 접근 통로입니다.

## Key Files

| File | Description |
|------|-------------|
| `base.py` | 백엔드 무관 계약: `Store` Protocol + `ColumnInfo`/`QueryResult` TypedDict |
| `__init__.py` | 계약 타입 + `list_tables`, `load_rows`, `run_query`, `table_schema` 재수출 (외부는 이 4개 함수만 사용) |
| `duckdb_store.py` | `Store`의 유일한 구현. `connect(read_only)` 컨텍스트 매니저, `_duck_type` 타입 추론, `load_rows` (파티션 기반 idempotent 적재), 조회 3종 |

## For AI Agents

### Working In This Directory
- **`base.py`의 `Store` Protocol이 이 계층의 계약입니다.** 함수 시그니처나 반환 형태를 바꾸면
  `tests/test_store_interface.py`가 실패합니다 — Protocol도 함께 갱신하세요. 새 스토어 함수를
  `__init__.py`의 `__all__`에 추가하면서 Protocol에 안 넣으면 커버리지 테스트가 잡습니다.
  `connect()`는 **의도적으로 계약 밖**입니다 (살아 있는 커넥션을 yield하는 구현 세부이고,
  프로덕션 호출자가 없습니다). `QueryResult`는 MCP 툴 응답이자 프론트엔드
  (`frontend/src/types.ts`)까지 도달하는 **공개 계약**이므로 필드명을 함부로 바꾸지 마세요.
- **`load_rows`의 idempotency 규칙**: `dataset.partition_col`이 있으면 들어온 행들의 파티션 값만
  `DELETE` 후 `INSERT` → 한 지역을 재적재해도 다른 지역은 보존됩니다. `partition_col`이 `None`이면
  `DROP TABLE` 후 전체 교체. 이 동작을 바꾸면 `tests/test_pipeline.py::test_multi_region_ingest_is_idempotent`가
  깨집니다.
- **조회 함수는 반드시 `connect(read_only=True)`를 씁니다.** 이것이 `server/safe_sql.py`의 정적
  검증과 짝을 이루는 이중 방어의 두 번째 층입니다. 읽기 함수에서 쓰기 커넥션을 열지 마세요.
- 컬럼 타입은 `rows[0]`의 값에서 추론합니다 (`_duck_type`). 첫 행에 `None`이 들어오면 `VARCHAR`로
  떨어지니, 커넥터는 첫 행에 대표 타입 값을 채워 주는 편이 안전합니다.
- `bool` 검사가 `int`보다 먼저 와야 합니다 (`isinstance(True, int)`가 참이므로) — `_duck_type`의
  분기 순서는 의도적입니다.
- 식별자 보간은 **두 가지를 모두** 합니다: 라이브 스키마 화이트리스트로 검증하고,
  `sql_ident.quote_ident()`로 감쌉니다. 화이트리스트는 그 이름이 *존재한다*는 것만
  증명하지 이름 안에 `"`가 없다는 것은 증명하지 않으므로, 손으로 `"..."`만 씌우면
  이름에 든 `"`가 인용을 탈출할 수 있습니다 (`server/app.py`의 `correlate`,
  `price_stats` 참고). 값은 반드시 `?` 플레이스홀더로 바인딩하세요 (`load_rows`의
  DELETE/INSERT 참고).
- `table_schema`는 `PRAGMA table_info`를 씁니다 — `safe_sql.sanitize`는 `pragma`를 금칙어로 막지만
  여기는 가드를 거치지 않는 내부 경로이므로 **사용자 입력 테이블명을 그대로 넘기지 않도록**
  호출부에서 `list_tables()` 화이트리스트로 먼저 검증해야 합니다 (`catalog.describe_schema`,
  `server/app.py`의 `correlate`가 그렇게 합니다).

### Testing Requirements
- `tests/test_pipeline.py`가 이 계층의 주 커버리지입니다. `tmp_path` 기반 임시 DuckDB를
  `monkeypatch.setattr(settings, "duckdb_path", ...)`로 주입합니다.
- 적재 시맨틱을 바꾸면 idempotency 테스트(재적재 후 행 수 4 유지)를 반드시 확인하세요.

### Common Patterns
- `run_query`는 `fetchmany(max_rows)`로 잘라 `{columns, rows, row_count, truncated}`를 반환합니다.
  `truncated` 플래그로 상한 도달을 호출부에 알립니다.
- `connect()`는 `settings.ensure_dirs()`를 먼저 호출해 `data/` 디렉터리를 보장합니다.

## Dependencies

### Internal
- `..config` — `settings.duckdb_path`, `ensure_dirs()`
- `..ingest.base` — `Dataset` 타입 (컬럼/파티션 메타)

### External
- `duckdb>=1.1.0`

<!-- MANUAL: -->
