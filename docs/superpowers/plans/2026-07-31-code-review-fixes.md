# 코드 리뷰 지적사항 수정 구현 계획 (2026-07-31)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `verification-hardening` 브랜치 리뷰에서 나온 5건(SQL 가드 우회 2건, 식별자 인용 탈출 1건, 스토어 계약 위반 1건, traces 상한 미검증 1건)을 회귀 테스트와 함께 고친다.

**Architecture:** 세 갈래다. (1) `safe_sql._scan`이 검사 사본을 만드는 방식을 고친다 — 인용 구간을 공백이 아닌 자리표시자로 남겨 `rstrip(";")`이 stacked statement를 삼키지 못하게 하고, 이중 따옴표 식별자만 벗겨낸 세 번째 사본을 만들어 file-function 검사가 인용된 함수명도 보게 한다. (2) 식별자 quoting을 leaf 모듈 `sql_ident.py` 하나로 모아 스토어와 MCP 툴이 같은 규칙을 쓰게 한다. (3) 호출자를 `store` 패키지 계약으로 되돌리고, `/api/traces`의 `limit`에 경계를 건다.

**Tech Stack:** Python 3.11+, DuckDB, FastMCP, FastAPI, pytest, uv

## Global Constraints

- 주석·독스트링은 전부 한국어 평서형("~한다", "~이다"), 이모지 금지. 기술 용어와 코드 식별자는 영문 유지.
- 회귀 테스트 독스트링에는 **과거에 무엇이 깨졌는지**를 남긴다.
- `UnsafeSQLError(...)`의 기존 에러 메시지 문자열은 테스트가 참조하므로 변경하지 않는다.
- `@mcp.tool()` 독스트링의 테이블·컬럼·툴 이름은 영문 그대로 둔다 (LLM 앵커 토큰).
- 모든 명령은 `uv run` 기준. 전체 검증은 `uv run pytest` (integration 포함).
- 커밋은 태스크 단위로 쪼갠다. 커밋 메시지는 한국어, 기존 컨벤션(`fix:`/`refactor:`/`docs:`) 유지.

---

## File Structure

| 파일 | 역할 | 변경 |
|---|---|---|
| `src/pubdata_mcp/server/safe_sql.py` | read-only SQL 가드 | 수정 (Task 1, 2) |
| `tests/test_safe_sql.py` | SQL 가드 회귀 테스트 | 수정 (Task 1, 2) |
| `src/pubdata_mcp/sql_ident.py` | SQL 식별자 quoting 단일 소스 | **신규** (Task 3) |
| `src/pubdata_mcp/store/duckdb_store.py` | DuckDB 백엔드 | 수정 (Task 3) |
| `src/pubdata_mcp/server/app.py` | MCP 툴 | 수정 (Task 3, 4) |
| `tests/test_server_tools.py` | MCP 툴 테스트 | 수정 (Task 3) |
| `src/pubdata_mcp/catalog.py` | 카탈로그 로직 | 수정 (Task 4) |
| `src/pubdata_mcp/observability.py` | 트레이스 로그 | 수정 (Task 5) |
| `src/pubdata_mcp/web/app.py` | FastAPI | 수정 (Task 5) |
| `tests/test_web_api.py`, `tests/test_observability_eval.py` | 웹/관측성 테스트 | 수정 (Task 5) |
| `CLAUDE.md`, `docs/review-fixes-2026-07.md` | 규약·수정 기록 | 수정 (Task 6) |

`sql_ident.py`를 **새 leaf 모듈**로 두는 이유: quoting 규칙이 두 계층(스토어 백엔드, MCP 툴)에 모두 필요한데, `store/__init__.py`에 export하면 `tests/test_store_interface.py::test_protocol_covers_every_exported_store_function`이 "export된 callable == Store 프로토콜 4개"를 강제하므로 깨진다. quoting은 백엔드 *계약*이 아니라 SQL 표기 규칙이므로 계약에 넣지 않는다. 반대로 `safe_sql.py`에 두면 `store`가 `server`를 import하는 계층 역전이 생긴다. 어느 쪽에도 속하지 않는 leaf 모듈이 정답이다.

---

### Task 1: stacked statement가 인용 구간 뒤에 숨는 구멍 막기

`_scan`은 인용 구간을 **공백 한 칸**으로 접는다. `;` 뒤의 내용이 전부 인용 구간이면 검사 사본에서 그 자리가 공백이 되고, `_scan` 말미의 `.strip()`과 `sanitize`의 `rstrip(";")`을 거치며 `;`가 trailing으로 취급돼 잘려나간다. 그러면 `";" in checked` 가드가 아무것도 못 본다. 178-179행 주석("두 사본 모두에서 평범한 문자이므로 정렬이 유지된다")은 사실이 아니다 — 두 사본은 길이도 꼬리도 다르다.

**Files:**
- Modify: `src/pubdata_mcp/server/safe_sql.py` (모듈 상수 추가, `_scan` 113-166, `sanitize` 174-185)
- Test: `tests/test_safe_sql.py`

**Interfaces:**
- Consumes: 없음
- Produces: `_scan(sql) -> tuple[str, str]` 유지 (Task 2에서 3-tuple로 확장), 모듈 상수 `_MASK: str`

- [ ] **Step 1: 실패하는 테스트를 작성한다**

`tests/test_safe_sql.py` 맨 아래 `test_stacked_statements_rejected` 바로 위에 추가:

```python
@pytest.mark.parametrize(
    "sql",
    [
        'SELECT 1; "tbl"',
        "SELECT 1; 'a'",
        "SELECT 1 ;$$x$$",
        r"SELECT 1; E'a'",
    ],
)
def test_stacked_statement_ending_in_a_quoted_span_is_rejected(sql):
    """보안 회귀 테스트: ';' 뒤가 전부 인용 구간이면 stacked 검사가 눈을 감았다.

    검사 사본은 인용 구간을 공백 하나로 접었다. 그래서 ';' 뒤에 인용 구간밖에
    없으면 그 꼬리가 공백이 되고, _scan 말미의 strip()과 sanitize의
    rstrip(";")이 ';'까지 함께 지워버려 '";" in checked' 가드가 발동하지
    않았다. duckdb.execute()는 문자열 안의 모든 문장을 실행하므로, 두 번째
    문장이 항상 구문 오류라는 사실만이 이를 막고 있었다 — 가드가 아니라
    DuckDB 문법의 우연이었다.
    """
    with pytest.raises(UnsafeSQLError):
        sanitize(sql, 100)


def test_trailing_semicolon_after_a_quoted_span_is_still_allowed():
    """끝에 붙은 세미콜론 하나는 여전히 허용된다 — 위 수정이 이를 막으면 안 된다."""
    out = sanitize("SELECT dong FROM apt_trade WHERE dong = 'a';", 100)
    assert "'a'" in out
    assert ";" not in out
```

- [ ] **Step 2: 실패를 확인한다**

```bash
uv run pytest tests/test_safe_sql.py -k "quoted_span" -v
```

기대: `test_stacked_statement_ending_in_a_quoted_span_is_rejected` 4건 모두 FAIL (`DID NOT RAISE UnsafeSQLError`), `test_trailing_semicolon_after_a_quoted_span_is_still_allowed`는 PASS.

- [ ] **Step 3: 자리표시자 상수를 추가한다**

`src/pubdata_mcp/server/safe_sql.py`의 `_FILE_FUNC` 정의(30-33행) 바로 아래에 추가:

```python
# 검사 사본에서 인용 구간을 대신하는 자리표시자. 공백이면 안 된다: _scan 말미의
# strip()과 sanitize의 rstrip(";")이 인용 구간만 남은 꼬리를 지워, 그 앞의 ';'를
# trailing으로 만들고 stacked-statement 검사를 통과시켜 버린다. 단어 문자가 아니므로
# 토큰 경계 역할은 공백과 똑같이 한다.
_MASK = "?"
```

- [ ] **Step 4: `_scan`이 인용 구간에 `_MASK`를 쓰게 한다**

`_scan` 본문에서 **인용 구간에 대응하는** `checked.append(" ")` 두 곳만 바꾼다 (주석에 대응하는 것은 그대로 공백으로 둔다 — 주석은 실제로 공백이 맞고, 주석 뒤의 `;`는 cleaned에서도 trailing이다).

127-132행 E-string 분기:

```python
            if word.group(0) in ("E", "e") and end < n and sql[end] == "'":
                span_end = _escape_string_end(sql, end)
                cleaned.append(sql[i:span_end])
                checked.append(_MASK)
                i = span_end
                continue
```

138-143행 인용 구간 분기:

```python
        span_end = _quoted_span_end(sql, i)
        if span_end is not None:
            cleaned.append(sql[i:span_end])
            checked.append(_MASK)
            i = span_end
            continue
```

- [ ] **Step 5: `_scan` 독스트링에서 "공백 하나"를 고친다**

113-116행의 `checked` 설명을 바꾼다:

```python
      ``checked`` — 같은 텍스트에서 모든 인용 구간을 자리표시자 하나로 접은 것. 구조
                    검사는 전부 여기서 돈다. 덕분에 SQL처럼 보이는 *데이터*(``'drop'``,
                    ``'a;b'``, ``$$a'b$$``)가 가드를 건드리지 못하고, 반대로 진짜
                    ``;``나 키워드가 짝이 어긋난 인용 안에 숨을 수도 없다.
```

- [ ] **Step 6: `sanitize`의 잘못된 주석을 실제 불변식으로 교체한다**

178-181행:

```python
    # 끝에 붙은 세미콜론 하나는 허용한다. 두 사본은 길이가 다르므로 인덱스가
    # 정렬되지는 않지만, 필요한 불변식은 더 약하다: 인용 구간이 검사 사본에서
    # 공백이 아닌 자리표시자로 남기 때문에, checked에서 trailing인 ';'는 cleaned
    # 에서도 반드시 trailing이다. 즉 두 사본의 "끝에 붙은 세미콜론" 판정이 일치한다.
    body = cleaned.rstrip(";")
    checked = masked.rstrip(";")
```

- [ ] **Step 7: 테스트를 돌려 통과를 확인한다**

```bash
uv run pytest tests/test_safe_sql.py -v
```

기대: 전부 PASS. 특히 기존 `test_keyword_inside_string_literal_allowed`, `test_quoted_identifier_matching_a_keyword_is_allowed`, `test_existing_limit_is_capped_by_wrapping`가 그대로 통과해야 한다 (`_MASK`가 단어 문자가 아니므로 토큰 분리는 공백과 동일).

- [ ] **Step 8: 커밋한다**

```bash
git add src/pubdata_mcp/server/safe_sql.py tests/test_safe_sql.py
git commit -m "fix(safe_sql): 인용 구간 뒤에 숨은 stacked statement 차단

인용 구간을 공백으로 마스킹해 ';' 뒤가 전부 인용 구간이면 rstrip(\";\")에
세미콜론까지 잘려나갔다. 공백이 아닌 자리표시자로 바꿔 두 사본의 trailing
세미콜론 판정을 일치시킨다.

Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>"
```

---

### Task 2: 인용된 함수명이 file-access 가드를 우회하는 구멍 막기

`_FILE_FUNC.search(checked)`는 이중 따옴표 식별자가 이미 지워진 사본을 뒤진다. DuckDB는 `"read_csv"('/etc/passwd')`처럼 인용된 이름도 함수로 resolve하므로(실행 시 `PermissionException: Cannot access file` — 즉 함수 바인딩까지는 성공하고 `enable_external_access=False`만 막는다), 첫 번째 방어선이 조용히 적용되지 않는다. 모듈 독스트링은 실행 *전에* 거부한다고 약속한다.

**Files:**
- Modify: `src/pubdata_mcp/server/safe_sql.py` (`_scan` 103-166, `sanitize` 174·197)
- Test: `tests/test_safe_sql.py`

**Interfaces:**
- Consumes: Task 1의 `_MASK`
- Produces: `_scan(sql) -> tuple[str, str, str]` — `(cleaned, checked, idents)`. `idents`는 `checked`와 같되 이중 따옴표 식별자만 따옴표를 벗겨 내용을 남긴 사본이며, **file-function 검사 전용**이다. 키워드·`;`·LIMIT 검사는 계속 `checked`에서 돈다.

- [ ] **Step 1: 실패하는 테스트를 작성한다**

`tests/test_safe_sql.py`의 `test_column_named_like_a_reader_still_allowed` 바로 아래에 추가:

```python
@pytest.mark.parametrize(
    "sql",
    [
        'SELECT * FROM "read_csv"(\'/etc/passwd\')',
        'SELECT * FROM "read_csv_auto"(\'/etc/passwd\')',
        'SELECT * FROM "glob"(\'/Users/*\')',
        'SELECT * FROM "parquet_scan"(\'/tmp/x.parquet\')',
    ],
)
def test_quoted_file_access_function_rejected(sql):
    """보안 회귀 테스트: 따옴표를 씌운 함수명이 file-access 가드를 지나쳤다.

    file-function 검사가 이중 따옴표 식별자를 이미 마스킹한 사본에서 돌았기
    때문에 이름이 정규식에 아예 도달하지 못했다. DuckDB는 인용된 이름도 함수로
    resolve한다 — 실행하면 함수는 바인딩되고 enable_external_access=False가
    비로소 막았다. 즉 엔진 플래그 하나에만 의존하는 상태였다.
    """
    with pytest.raises(UnsafeSQLError):
        sanitize(sql, 100)


def test_quoted_column_named_like_a_reader_still_allowed():
    """차단되는 것은 호출뿐이다: 인용된 read_ 컬럼명은 그대로 허용해야 한다."""
    out = sanitize('SELECT "read_count" FROM apt_trade', 100)
    assert '"read_count"' in out
```

- [ ] **Step 2: 실패를 확인한다**

```bash
uv run pytest tests/test_safe_sql.py -k "quoted_file_access or quoted_column_named" -v
```

기대: `test_quoted_file_access_function_rejected` 4건 FAIL (`DID NOT RAISE`), `test_quoted_column_named_like_a_reader_still_allowed` PASS.

- [ ] **Step 3: `_scan`이 세 번째 사본을 만들게 한다**

시그니처와 독스트링(103-117행):

```python
def _scan(sql: str) -> tuple[str, str, str]:
    """``sql``을 한 번만 토크나이즈해 ``(cleaned, checked, idents)``를 반환한다.

    좌→우 단일 패스라는 점이 핵심이다. 하나의 tokenizer가 인용 상태를 단독으로
    관리하므로, 주석 제거와 가드 masking이 인용 구간의 시작·끝을 두고 서로 다르게
    판단할 수 없다. 앞서 있었던 두 건의 우회는 정확히 그 불일치에서 나왔다.

      ``cleaned`` — 인용 구간 밖의 주석을 제거하고, 인용 구간은 원문 그대로 둔다.
                    실제로 실행되는 것은 이쪽이므로, ``--``나 ``/*``를 포함한 값이나
                    식별자(``'A동 3--4'``)가 온전히 살아남는다.
      ``checked`` — 같은 텍스트에서 모든 인용 구간을 자리표시자 하나로 접은 것. 구조
                    검사는 전부 여기서 돈다. 덕분에 SQL처럼 보이는 *데이터*(``'drop'``,
                    ``'a;b'``, ``$$a'b$$``)가 가드를 건드리지 못하고, 반대로 진짜
                    ``;``나 키워드가 짝이 어긋난 인용 안에 숨을 수도 없다.
      ``idents``  — ``checked``와 같되 이중 따옴표 식별자만 따옴표를 벗겨 내용을
                    남긴다. DuckDB는 ``"read_csv"(...)``처럼 인용된 이름도 함수로
                    resolve하므로 file-function 검사는 여기서 돈다. 금칙 키워드
                    검사를 여기서 돌리면 안 된다 — ``"drop"``은 statement가 아니라
                    데이터이고, 그 구분이 사라진다.
    """
```

본문: `idents: list[str] = []`를 `checked` 옆에 선언하고, 각 분기에서 아래처럼 채운다.

```python
    cleaned: list[str] = []
    checked: list[str] = []
    idents: list[str] = []
    i, n = 0, len(sql)
    while i < n:
        word = _WORD.match(sql, i)
        if word:
            end = word.end()
            # E 접두사는 뒤따르는 리터럴을 backslash-escape 문자열로 바꾼다. \'가
            # 닫는 인용부호로 읽히지 않도록 둘을 함께 소비한다.
            if word.group(0) in ("E", "e") and end < n and sql[end] == "'":
                span_end = _escape_string_end(sql, end)
                cleaned.append(sql[i:span_end])
                checked.append(_MASK)
                idents.append(_MASK)
                i = span_end
                continue
            cleaned.append(word.group(0))
            checked.append(word.group(0))
            idents.append(word.group(0))
            i = end
            continue

        span_end = _quoted_span_end(sql, i)
        if span_end is not None:
            span = sql[i:span_end]
            cleaned.append(span)
            checked.append(_MASK)
            # 이중 따옴표 식별자는 함수 이름일 수 있으므로 내용을 남겨 file-function
            # 검사에 노출한다. 문자열 리터럴은 데이터이므로 마스킹된 채로 둔다.
            idents.append(span[1:-1] if span.startswith('"') else _MASK)
            i = span_end
            continue

        ch = sql[i]
        if ch == "-" and i + 1 < n and sql[i + 1] == "-":
            # 라인 주석: 줄 끝까지 버린다 (개행은 남긴다).
            i += 2
            while i < n and sql[i] != "\n":
                i += 1
            cleaned.append(" ")
            checked.append(" ")
            idents.append(" ")
            continue
        if ch == "/" and i + 1 < n and sql[i + 1] == "*":
            # 블록 주석: 닫는 */까지 (또는 입력 끝까지) 버린다.
            i += 2
            while i < n and not (sql[i] == "*" and i + 1 < n and sql[i + 1] == "/"):
                i += 1
            i += 2
            cleaned.append(" ")
            checked.append(" ")
            idents.append(" ")
            continue
        cleaned.append(ch)
        checked.append(ch)
        idents.append(ch)
        i += 1
    return "".join(cleaned).strip(), "".join(checked).strip(), "".join(idents).strip()
```

- [ ] **Step 4: `sanitize`가 세 번째 사본을 쓰게 한다**

174행:

```python
    cleaned, masked, idents = _scan(sql)
```

197-201행:

```python
    # 인용된 식별자를 벗겨낸 사본에서 찾는다. DuckDB는 "read_csv"(...)도 함수로
    # resolve하므로, 마스킹된 사본에서 찾으면 따옴표 한 쌍으로 가드를 지나갈 수 있다.
    file_func = _FILE_FUNC.search(idents)
    if file_func:
        raise UnsafeSQLError(
            f"file-access function is not allowed: {file_func.group(1)}"
        )
```

- [ ] **Step 5: 테스트를 돌려 통과를 확인한다**

```bash
uv run pytest tests/test_safe_sql.py -v
```

기대: 전부 PASS. 특히 `test_quoted_identifier_matching_a_keyword_is_allowed`(금칙어 검사는 `checked`에서만 돌아야 함)와 `test_dollar_quoted_string_does_not_hide_file_function`가 통과해야 한다.

- [ ] **Step 6: DuckDB에 대고 실제로 거부되는지 확인한다**

```bash
uv run python -c "
from pubdata_mcp.server.safe_sql import sanitize, UnsafeSQLError
for s in ['SELECT * FROM \"read_csv\"(\'/etc/hosts\')', 'SELECT * FROM \"glob\"(\'/etc/*\')']:
    try:
        print('LEAKED:', sanitize(s, 100))
    except UnsafeSQLError as e:
        print('rejected:', e)
"
```

기대: 두 줄 모두 `rejected: file-access function is not allowed: ...`.

- [ ] **Step 7: 커밋한다**

```bash
git add src/pubdata_mcp/server/safe_sql.py tests/test_safe_sql.py
git commit -m "fix(safe_sql): 인용된 함수명의 file-access 가드 우회 차단

file-function 검사가 이중 따옴표 식별자를 마스킹한 사본에서 돌아
\"read_csv\"(...)가 정규식에 도달하지 못했다. 식별자만 벗겨낸 사본을
_scan이 함께 내주고 그 위에서 검사한다.

Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>"
```

---

### Task 3: 식별자 quoting을 단일 소스로 모으고 MCP 툴에 적용

`price_stats`/`correlate`는 `f'"{table}"'` 식으로 따옴표를 직접 붙인다. 102행 주석은 "스키마 whitelist로 검증했으므로 안전"이라 하지만, whitelist는 이름의 *존재*만 증명하지 이름에 `"`가 없다는 것은 증명하지 않는다. 실제 마트에 `a" , (SELECT 42) AS "b`라는 테이블이 있으면 페이로드가 두 번째 FROM 항목으로 파싱된다. 같은 브랜치에서 추가된 `duckdb_store._quote_ident`가 이미 올바른 규칙을 갖고 있는데 서버가 쓰지 않는다.

**Files:**
- Create: `src/pubdata_mcp/sql_ident.py`
- Modify: `src/pubdata_mcp/store/duckdb_store.py:36-38, 62-84, 101`
- Modify: `src/pubdata_mcp/server/app.py:64-69, 102-107`
- Test: `tests/test_server_tools.py`

**Interfaces:**
- Consumes: 없음
- Produces: `pubdata_mcp.sql_ident.quote_ident(name: str) -> str` — 이름을 `"`로 감싸고 내부 `"`를 `""`로 두 배로 늘린다. `duckdb_store._quote_ident`는 삭제되고 이것으로 대체된다.

- [ ] **Step 1: 실패하는 테스트를 작성한다**

`tests/test_server_tools.py` 맨 아래에 추가 (파일 상단 import에 `from pubdata_mcp.sql_ident import quote_ident` 추가):

```python
def test_price_stats_quotes_a_table_name_containing_a_quote(seeded_db):
    """보안 회귀 테스트: whitelist는 이름의 존재만 증명한다 — quote 부재는 아니다.

    이름을 f-string으로 감싸기만 하면 이름 안의 '"'가 인용을 닫아버린다.
    아래 payload의 ', (SELECT 42) AS "b' 부분이 두 번째 FROM 항목으로 파싱돼
    'Table with name a does not exist'로 터졌다 — 식별자 밖으로 탈출한 것이다.
    """
    from pubdata_mcp.store import duckdb_store

    evil = 'a" , (SELECT 42) AS "b'
    with duckdb_store.connect() as conn:
        conn.execute(
            f"CREATE TABLE {quote_ident(evil)} (sigungu VARCHAR, price_manwon BIGINT)"
        )
        conn.execute(f"INSERT INTO {quote_ident(evil)} VALUES ('강남구', 100)")

    res = price_stats(table=evil, group_by="sigungu")
    assert "error" not in res, res
    assert res["rows"][0][0] == "강남구"


def test_correlate_quotes_a_column_name_containing_a_quote(seeded_db):
    """컬럼명도 같은 경로다: table_schema()가 준 이름이 그대로 SQL에 보간된다."""
    from pubdata_mcp.store import duckdb_store

    evil_col = 'v" , 1 AS "z'
    with duckdb_store.connect() as conn:
        conn.execute(
            f'CREATE TABLE q1 ("region_code" VARCHAR, {quote_ident(evil_col)} DOUBLE)'
        )
        conn.execute("INSERT INTO q1 VALUES ('11680', 1.0)")

    res = correlate("q1", evil_col, "apt_trade", "price_manwon")
    assert "error" not in res, res
```

- [ ] **Step 2: 실패를 확인한다**

```bash
uv run pytest tests/test_server_tools.py -k "containing_a_quote" -v
```

기대: 두 테스트 모두 collection 단계에서 `ModuleNotFoundError: No module named 'pubdata_mcp.sql_ident'`로 FAIL.

- [ ] **Step 3: `sql_ident.py`를 만든다**

`src/pubdata_mcp/sql_ident.py`:

```python
"""SQL 식별자 quoting. 스토어 백엔드와 MCP 툴이 함께 쓰는 leaf 모듈.

식별자를 SQL에 문자열로 보간할 때 라이브 스키마 whitelist 검증만으로는 부족하다.
whitelist는 그 이름이 *존재한다*는 것만 증명하지, 이름 안에 ``"``가 없다는 것은
증명하지 않는다. 따옴표가 들어 있으면 보간된 값이 인용을 닫고 FROM 절을 하나 더
만들 수 있다.

계약(``store.base.Store``)이 아니라 표기 규칙이므로 store 패키지에 export하지
않는다 — export하면 "Store 프로토콜 = 스토어가 내보내는 callable 전부"라는
불변식이 깨진다. 반대로 ``server.safe_sql``에 두면 store가 server를 import하는
계층 역전이 생긴다. 두 계층이 같은 규칙을 쓰도록 어느 쪽에도 속하지 않는 여기
한 곳에 둔다 — 규칙이 갈라지는 것 자체가 결함이다.
"""
from __future__ import annotations


def quote_ident(name: str) -> str:
    """``name``을 SQL 식별자로 quote한다. 내장된 ``"``는 두 배로 늘려 escape한다."""
    return '"' + name.replace('"', '""') + '"'
```

- [ ] **Step 4: `duckdb_store`가 이 모듈을 쓰게 한다**

`src/pubdata_mcp/store/duckdb_store.py` — import에 `from ..sql_ident import quote_ident` 추가하고, 36-38행의 `_quote_ident` 정의를 삭제한다. 101행:

```python
        rows = conn.execute(f"PRAGMA table_info({quote_ident(table)})").fetchall()
```

`load_rows`의 식별자 보간도 같은 함수로 통일한다 (64, 69, 70, 76, 82행). 이름이 개발자가 쓴 `Dataset` 정의에서 오므로 현재 위험은 없지만, 규칙이 한 파일 안에서 두 갈래로 남는 것을 없앤다:

```python
    col_defs = ", ".join(f"{quote_ident(col)} {types[col]}" for col in columns)
    part = dataset.partition_col

    with connect() as conn:
        if part is None:
            conn.execute(f"DROP TABLE IF EXISTS {quote_ident(dataset.name)}")
        conn.execute(
            f"CREATE TABLE IF NOT EXISTS {quote_ident(dataset.name)} ({col_defs})"
        )

        if part is not None:
            part_values = sorted({row.get(part) for row in rows})
            placeholders = ", ".join("?" for _ in part_values)
            conn.execute(
                f"DELETE FROM {quote_ident(dataset.name)} "
                f"WHERE {quote_ident(part)} IN ({placeholders})",
                part_values,
            )

        placeholders = ", ".join("?" for _ in columns)
        conn.executemany(
            f"INSERT INTO {quote_ident(dataset.name)} VALUES ({placeholders})",
            [[row.get(col) for col in columns] for row in rows],
        )
```

- [ ] **Step 5: `price_stats`와 `correlate`가 이 모듈을 쓰게 한다**

`src/pubdata_mcp/server/app.py` — import에 `from ..sql_ident import quote_ident` 추가. 64-69행:

```python
    sql = (
        f"SELECT {quote_ident(group_by)} AS grp, COUNT(*) AS trades, "
        f"ROUND(AVG(price_manwon)) AS avg_manwon, "
        f"MIN(price_manwon) AS min_manwon, MAX(price_manwon) AS max_manwon "
        f"FROM {quote_ident(table)} "
        f"GROUP BY {quote_ident(group_by)} ORDER BY avg_manwon DESC"
    )
```

102-107행 — 주석의 잘못된 근거도 함께 고친다:

```python
    # whitelist는 이 이름들이 존재한다는 것만 증명한다. 안에 '"'가 없다는 것은
    # 증명하지 않으므로, 보간 전에 반드시 quote_ident로 escape한다.
    on = " AND ".join(f"a.{quote_ident(k)} = b.{quote_ident(k)}" for k in join_keys)
    sql = (
        f"SELECT ROUND(corr(a.{quote_ident(col_a)}, b.{quote_ident(col_b)}), 4) "
        f"AS correlation, COUNT(*) AS n "
        f"FROM {quote_ident(table_a)} a JOIN {quote_ident(table_b)} b ON {on}"
    )
```

- [ ] **Step 6: 테스트를 돌려 통과를 확인한다**

```bash
uv run pytest tests/test_server_tools.py tests/test_pipeline.py tests/test_store_interface.py -v
```

기대: 전부 PASS. 특히 `test_price_stats_rejects_injected_table`(payload가 whitelist에서 거부되는 기존 경로)과 `test_signatures_match_the_protocol`이 그대로 통과해야 한다.

- [ ] **Step 7: 커밋한다**

```bash
git add src/pubdata_mcp/sql_ident.py src/pubdata_mcp/store/duckdb_store.py src/pubdata_mcp/server/app.py tests/test_server_tools.py
git commit -m "fix(server): 식별자 보간에 quote escape 적용

whitelist는 이름의 존재만 증명하고 '\"' 부재는 증명하지 않아, 따옴표가 든
테이블/컬럼명이 인용을 탈출해 FROM 절을 하나 더 만들 수 있었다. quoting
규칙을 sql_ident 모듈 하나로 모아 스토어와 MCP 툴이 함께 쓴다.

Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>"
```

---

### Task 4: 스토어 계약대로 호출자 되돌리기

`store/__init__.py`는 "호출자는 `duckdb_store`를 직접 import하지 말라, 그래야 백엔드 교체가 여기 한 줄"이라 하고 `store/base.py`는 "`catalog`와 `server/app.py`는 정확히 이 네 callable로만 접근한다"고 한다. 둘 다 지금 사실이 아니다 — 두 모듈이 `duckdb_store`를 직접 import해 9곳에서 호출한다. `eval/run.py`와 `scripts_entry.py`는 이미 계약대로 쓰고 있으므로, 문서를 낮추지 말고 코드를 맞춘다.

**Files:**
- Modify: `src/pubdata_mcp/catalog.py:10, 15, 32, 36`
- Modify: `src/pubdata_mcp/server/app.py:16, 46, 62, 72, 86, 91, 92, 109`
- Test: 신규 테스트 없음 — 기존 스위트가 회귀를 잡는다 (아래 Step 1 참고)

**Interfaces:**
- Consumes: `pubdata_mcp.store`의 `list_tables`, `table_schema`, `run_query` (Task 3에서 바뀌지 않음)
- Produces: 없음

- [ ] **Step 1: 현재 위반 상태를 눈으로 확인한다**

```bash
grep -rn "from .*store import duckdb_store" src
```

기대: `src/pubdata_mcp/catalog.py:10`과 `src/pubdata_mcp/server/app.py:16` 두 줄. 수정 후 이 명령은 아무것도 출력하지 않아야 한다 (테스트는 `duckdb_store.connect()`를 계속 쓰므로 `src`만 본다).

- [ ] **Step 2: `catalog.py`를 계약 import로 바꾼다**

10행을 바꾸고:

```python
from .store import list_tables, table_schema
```

호출부 3곳에서 `duckdb_store.` 접두사를 뗀다 (15행 `set(list_tables())`, 32행 `if table not in list_tables():`, 36행 `schema = table_schema(table)`).

- [ ] **Step 3: `server/app.py`를 계약 import로 바꾼다**

16행을 바꾸고:

```python
from ..store import list_tables, run_query, table_schema
```

이 모듈이 정의하는 MCP 툴 이름(`list_datasets`, `describe_schema`, `query_sql`, `price_stats`, `correlate`)과 겹치는 것이 없으므로 별칭 없이 그대로 받는다. 호출부는 다음과 같이 바뀐다:

- 46행: `return run_query(safe, settings.max_rows)`
- 62행: `if table not in set(list_tables()):`
- 72행: `return run_query(safe, settings.max_rows)`
- 86행: `tables = set(list_tables())`
- 91-92행: `cols_a = {c["name"] for c in table_schema(table_a)}` / `cols_b = {c["name"] for c in table_schema(table_b)}`
- 109행: `res = run_query(sanitize(sql, settings.max_rows), settings.max_rows)`

- [ ] **Step 4: import 시점 바인딩이 테스트를 깨지 않는지 확인한다**

`from ..store import run_query`는 import 시점에 이름을 바인딩하므로, 테스트가 `duckdb_store.run_query`를 monkeypatch하면 그 패치가 보이지 않는다. 현재 그런 테스트가 있는지 확인한다:

```bash
grep -rn "monkeypatch.*\(list_tables\|table_schema\|run_query\|load_rows\)" tests
```

기대: 출력 없음 (테스트는 `settings.duckdb_path`만 monkeypatch한다). 만약 출력이 있으면 그 테스트는 패치 대상을 `pubdata_mcp.catalog.<name>` / `pubdata_mcp.server.app.<name>`로 바꿔야 한다.

- [ ] **Step 5: 전체 테스트를 돌린다**

```bash
uv run pytest -q
```

기대: 121 passed (Task 1-3에서 추가한 테스트만큼 증가). 특히 `tests/test_catalog.py`, `tests/test_web_api.py`, `tests/test_mcp_integration.py`(서버 subprocess E2E)가 통과해야 한다.

- [ ] **Step 6: 커밋한다**

```bash
git add src/pubdata_mcp/catalog.py src/pubdata_mcp/server/app.py
git commit -m "refactor(store): catalog/server를 store 계약 import로 되돌림

store/__init__.py와 base.py가 문서화한 '호출자는 네 callable로만 접근한다'가
이 두 모듈에서 지켜지지 않아, 백엔드 교체가 세 파일 수정을 요구하는 상태였다.

Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>"
```

---

### Task 5: `/api/traces`의 `limit`에 경계 걸기

`read_recent`는 `lines[-limit:]`로 자른다. `limit=0`이면 `lines[0:]` — 상한이 아니라 로그 전체다. `limit=-5`는 `lines[5:]`로 정반대가 된다. 엔드포인트는 쿼리스트링 값을 검증 없이 그대로 넘긴다.

**Files:**
- Modify: `src/pubdata_mcp/observability.py:35-47`
- Modify: `src/pubdata_mcp/web/app.py:17, 50-53`
- Test: `tests/test_observability_eval.py`, `tests/test_web_api.py`

**Interfaces:**
- Consumes: 없음
- Produces: `read_recent(limit: int = 20)`는 `limit <= 0`에 대해 `[]`를 반환한다. `GET /api/traces`는 `limit`이 `[1, 200]` 밖이면 422를 반환한다.

- [ ] **Step 1: 실패하는 테스트를 작성한다**

`tests/test_observability_eval.py`의 `test_read_recent_missing_file` 아래:

```python
def test_read_recent_non_positive_limit_returns_nothing(temp_trace):
    """회귀 테스트: lines[-limit:]는 limit=0에서 전체 로그를 내준다 — 상한의 정반대다."""
    observability.record_run("q1", _fake_result())
    observability.record_run("q2", _fake_result())
    assert observability.read_recent(0) == []
    assert observability.read_recent(-5) == []
```

`tests/test_web_api.py` 맨 아래:

```python
# --- traces 상한: limit은 상한이지 그 반대가 아니다 ---
@pytest.mark.parametrize("limit", [0, -5])
def test_traces_rejects_non_positive_limit(seeded_client, limit):
    """회귀 테스트: limit=0은 read_recent에서 lines[0:]이 되어 트레이스 로그 전체를
    반환했고, limit=-5는 lines[5:]로 앞부분을 건너뛰었다. 엔드포인트가 경계다."""
    assert seeded_client.get(f"/api/traces?limit={limit}").status_code == 422


def test_traces_accepts_a_normal_limit(seeded_client):
    r = seeded_client.get("/api/traces?limit=5")
    assert r.status_code == 200
    assert isinstance(r.json()["runs"], list)
```

- [ ] **Step 2: 실패를 확인한다**

```bash
uv run pytest tests/test_observability_eval.py -k non_positive tests/test_web_api.py -k traces -v
```

기대: `test_read_recent_non_positive_limit_returns_nothing` FAIL (`assert [{...}, {...}] == []`), `test_traces_rejects_non_positive_limit` 2건 FAIL (`200 != 422`).

- [ ] **Step 3: `read_recent`에 하한 가드를 넣는다**

`src/pubdata_mcp/observability.py:35-40`:

```python
def read_recent(limit: int = 20) -> list[dict]:
    """가장 최근 트레이스 항목들을 반환한다 (최신순).

    ``limit``이 0 이하면 빈 리스트다. 아래의 ``lines[-limit:]``는 0에 대해 슬라이스
    전체를 내주므로("0건 요청"이 "전부"가 된다), 여기서 막지 않으면 상한이 정반대로
    동작한다.
    """
    if limit <= 0:
        return []
    path = settings.trace_log_path
```

- [ ] **Step 4: 엔드포인트에서 범위를 강제한다**

`src/pubdata_mcp/web/app.py` 17행:

```python
from fastapi import FastAPI, Query
```

50-53행:

```python
@app.get("/api/traces")
def traces(limit: int = Query(default=20, ge=1, le=200)) -> dict:
    """관측성 로그에서 가져온 최근 에이전트 실행 기록 (최신순).

    ``limit``은 클라이언트가 주는 값이므로 경계를 강제한다. 상한이 없으면 트레이스
    로그가 커질수록 응답이 무한정 커지고, 0 이하는 슬라이스 의미상 상한이 아니라
    "전부"로 뒤집힌다.
    """
    return {"runs": read_recent(limit)}
```

- [ ] **Step 5: 테스트를 돌려 통과를 확인한다**

```bash
uv run pytest tests/test_observability_eval.py tests/test_web_api.py -v
```

기대: 전부 PASS.

- [ ] **Step 6: 커밋한다**

```bash
git add src/pubdata_mcp/observability.py src/pubdata_mcp/web/app.py tests/test_observability_eval.py tests/test_web_api.py
git commit -m "fix(web): /api/traces의 limit에 경계 강제

lines[-limit:]는 limit=0에서 로그 전체를, 음수에서 앞부분 건너뛰기를 내줬다.
엔드포인트에서 [1, 200]을 강제하고 read_recent에도 하한 가드를 둔다.

Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>"
```

---

### Task 6: 규약·수정 기록 갱신

`CLAUDE.md`의 Conventions는 "SQL 식별자를 보간할 때는 라이브 스키마 화이트리스트로 검증한 뒤 사용"이라고만 적고 있고 `server/app.py`를 모범 사례로 가리킨다. Task 3이 증명했듯 이 규약만으로는 부족했다. `docs/review-fixes-2026-07.md`는 이 저장소가 리뷰 수정을 기록해 온 곳이므로 이번 회차도 같은 형식으로 남긴다.

**Files:**
- Modify: `CLAUDE.md` (Conventions 절)
- Modify: `docs/review-fixes-2026-07.md` (맨 아래 새 절)

**Interfaces:**
- Consumes: Task 1-5의 최종 코드
- Produces: 없음

- [ ] **Step 1: `CLAUDE.md`의 식별자 규약을 고친다**

기존 항목:

```markdown
- 커넥터/스토어에서 SQL 식별자를 문자열 보간할 때는 반드시 라이브 스키마 화이트리스트로 검증한 뒤
  사용 (`server/app.py`의 `correlate`, `price_stats` 참고).
```

를 다음으로 바꾼다:

```markdown
- SQL 식별자를 문자열 보간할 때는 **두 가지를 모두** 한다: 라이브 스키마 화이트리스트로 검증하고,
  `sql_ident.quote_ident()`로 감싼다. 화이트리스트는 그 이름이 *존재한다*는 것만 증명하지 이름
  안에 `"`가 없다는 것은 증명하지 않으므로, 검증만으로는 인용 탈출을 막지 못한다
  (`server/app.py`의 `correlate`, `price_stats` 참고).
```

- [ ] **Step 2: `docs/review-fixes-2026-07.md`에 이번 회차를 기록한다**

파일 맨 아래에 다음 형식으로 추가한다 (기존 절들의 표 형식을 그대로 따른다):

```markdown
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
검사에 보이지 않았다(#2). 3은 "화이트리스트 검증 = 안전"이라는 잘못된 등식이었다. 검증은 존재를
증명할 뿐 문자 구성은 증명하지 않는다.

## 추가된 테스트

- `test_safe_sql.py` (+7): 인용 구간 뒤 stacked statement 4종, trailing 세미콜론 허용 유지,
  인용된 file-function 4종, 인용된 `read_` 컬럼명 허용 유지.
- `test_server_tools.py` (+2): `"`가 든 테이블명·컬럼명이 실제 마트에서 정상 동작.
- `test_web_api.py` (+3), `test_observability_eval.py` (+1): `limit` 경계.

## 검증

| 항목 | 결과 |
|---|---|
| `uv run pytest` (integration 포함) | (실행 후 채운다) |
| `cd frontend && npm run typecheck && npm run test` | (실행 후 채운다) |
```

- [ ] **Step 3: 전체 검증을 돌리고 표를 채운다**

```bash
uv run pytest 2>&1 | tail -5
cd frontend && npm run typecheck && npm run test 2>&1 | tail -5
```

두 명령의 실제 출력을 위 표의 "(실행 후 채운다)" 자리에 옮겨 적는다. 프론트엔드는 이번 변경과
무관하지만 CI가 함께 돌리므로 초록임을 확인한다.

- [ ] **Step 4: 커밋한다**

```bash
git add CLAUDE.md docs/review-fixes-2026-07.md
git commit -m "docs: 3차 리뷰 수정 기록 및 식별자 quoting 규약 명문화

Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>"
```

---

## 최종 검증

- [ ] `uv run pytest` — 전부 통과 (integration 포함)
- [ ] `uv run ruff check src tests` — 신규 위반 없음
- [ ] `grep -rn "from .*store import duckdb_store" src` — 출력 없음
- [ ] `grep -rn '_quote_ident' src` — 출력 없음 (`quote_ident`로 통일됨)
- [ ] `cd frontend && npm run typecheck && npm run test` — 통과
- [ ] 변경된 파일에 TODO/placeholder/`test.skip`이 없는지 확인

## 범위 밖

- 리뷰가 "문제없음"으로 확인한 항목(`_scan` 토크나이저의 DuckDB 방언 대응, `enable_external_access=False`,
  CatalogView 요청 토큰 경합 가드, `/api/eval` 계약, `/api/*` 우선 마운트, CI `uv sync --frozen`)은 건드리지 않는다.
- `pubdata-eval`은 Ollama가 필요하므로 이 계획의 검증 단계에 넣지 않는다 (CI도 제외한다).
