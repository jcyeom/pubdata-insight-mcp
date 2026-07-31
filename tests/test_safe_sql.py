"""read-only SQL 가드에 대한 테스트."""
import pytest

from pubdata_mcp.server.safe_sql import UnsafeSQLError, sanitize


def test_select_gets_limit_appended():
    out = sanitize("SELECT * FROM apt_trade", 100)
    assert out.lower().endswith("limit 100")


def test_with_cte_allowed():
    out = sanitize("WITH t AS (SELECT 1 AS x) SELECT x FROM t", 50)
    assert out.lower().startswith("with")


def test_existing_limit_is_capped_by_wrapping():
    out = sanitize("SELECT * FROM apt_trade LIMIT 999999", 100)
    assert "_capped" in out
    assert out.lower().endswith("limit 100")


@pytest.mark.parametrize(
    "sql",
    [
        "DROP TABLE apt_trade",
        "INSERT INTO apt_trade VALUES (1)",
        "UPDATE apt_trade SET price_manwon = 0",
        "DELETE FROM apt_trade",
        "ATTACH 'evil.db' AS e",
        "PRAGMA table_info('apt_trade')",
        "COPY apt_trade TO 'out.csv'",
    ],
)
def test_forbidden_statements_rejected(sql):
    with pytest.raises(UnsafeSQLError):
        sanitize(sql, 100)


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM read_csv_auto('/etc/passwd')",
        "SELECT * FROM read_csv('/etc/passwd')",
        "SELECT * FROM read_parquet('/tmp/x.parquet')",
        "SELECT * FROM read_json_auto('/tmp/x.json')",
        "SELECT * FROM glob('/Users/*')",
        "SELECT * FROM parquet_scan('/tmp/x.parquet')",
        "SELECT * FROM parquet_metadata('/tmp/x.parquet')",
        "SELECT * FROM parquet_schema('/tmp/x.parquet')",
        "SELECT * FROM parquet_file_metadata('/tmp/x.parquet')",
        "SELECT * FROM parquet_full_metadata('/tmp/x.parquet')",
        "SELECT * FROM parquet_kv_metadata('/tmp/x.parquet')",
        "SELECT * FROM parquet_bloom_probe('/tmp/x.parquet', 'col', 1)",
        "SELECT * FROM query('SELECT 1')",
    ],
)
def test_file_access_functions_rejected(sql):
    """DuckDB는 테이블 함수를 통해 로컬 파일시스템을 읽을 수 있다.

    키워드 블록리스트만으로는 이를 막지 못하므로, 실행 전에 이름으로 거부한다
    (read-only 커넥션도 엔진 레벨에서 다시 한번 차단한다). parquet_scan 외의
    parquet_* 메타데이터 함수들도 `duckdb_functions()`로 확인하면 전부 로컬 경로를
    VARCHAR로 받는다. query()는 파일 함수가 아니라 인용 문자열 하나를 SQL로
    실행하는 테이블 함수인데, 그 문자열이 checked/idents 두 사본 모두에서 인용
    구간으로 마스킹되기 때문에 안에 read_csv(...)나 금칙 키워드를 숨기면 FORBIDDEN·
    _FILE_FUNC 검사는 그 내용을 전혀 보지 못하고 통째로 우회당한다 — 이 정적 가드
    선에서는 회피 가능하다는 뜻이다. 다만 sandbox 탈출은 아니다: 실행 자체는
    `duckdb_store.connect(read_only=True)`가 여는 `enable_external_access=False`
    커넥션에서 여전히 `PermissionException`으로 막힌다 (직접 재현 확인). 즉
    parquet_metadata류와 같은 부류의 결함 — 가드가 실행 *전에* 거부하지 못하는
    구멍 — 이며, 엔진 플래그 방어선은 살아 있다.
    """
    with pytest.raises(UnsafeSQLError):
        sanitize(sql, 100)


def test_query_nested_sql_bypass_rejected():
    """보안 회귀 테스트: query()에 넘긴 인용 문자열은 그 자체가 실행되는 SQL이다.

    문자열 리터럴은 checked/idents 사본 양쪽에서 마스킹되므로, 그 안에 숨긴
    read_csv(...) 호출이 _FILE_FUNC 정규식에 아예 도달하지 못했다. query()의 호출
    자체를 이름으로 거부해야 하는 이유가 이것이다.
    """
    with pytest.raises(UnsafeSQLError):
        sanitize(
            "SELECT * FROM query('SELECT * FROM read_csv(''/etc/hosts'')')",
            100,
        )


def test_column_named_like_a_reader_still_allowed():
    """차단되는 것은 함수 *호출*뿐이며, 단지 read_로 시작하는 식별자는 아니다."""
    out = sanitize("SELECT read_count FROM apt_trade", 100)
    assert "read_count" in out


def test_column_named_like_parquet_reader_still_allowed():
    """parquet_[a-z_]*로 넓힌 뒤에도 호출이 아닌 컬럼명은 여전히 허용돼야 한다."""
    out = sanitize("SELECT parquet_count FROM apt_trade", 100)
    assert "parquet_count" in out


def test_column_named_like_query_reader_still_allowed():
    """query를 목록에 넣은 뒤에도 query_로 시작하는 컬럼명은 호출이 아니므로 허용된다."""
    out = sanitize("SELECT query_id FROM apt_trade", 100)
    assert "query_id" in out


@pytest.mark.parametrize(
    "sql",
    [
        'SELECT * FROM "read_csv"(\'/etc/passwd\')',
        'SELECT * FROM "read_csv_auto"(\'/etc/passwd\')',
        'SELECT * FROM "glob"(\'/Users/*\')',
        'SELECT * FROM "parquet_scan"(\'/tmp/x.parquet\')',
        'SELECT * FROM "parquet_metadata"(\'/tmp/x.parquet\')',
        'SELECT * FROM "parquet_schema"(\'/tmp/x.parquet\')',
        'SELECT * FROM "parquet_file_metadata"(\'/tmp/x.parquet\')',
        'SELECT * FROM "parquet_full_metadata"(\'/tmp/x.parquet\')',
        'SELECT * FROM "parquet_kv_metadata"(\'/tmp/x.parquet\')',
        'SELECT * FROM "parquet_bloom_probe"(\'/tmp/x.parquet\', \'col\', 1)',
        'SELECT * FROM "query"(\'SELECT 1\')',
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


def test_keyword_inside_string_literal_allowed():
    """문자열 리터럴 안의 금칙어는 문(statement)이 아니라 데이터다 — 허용해야 한다."""
    out = sanitize("SELECT apt_name FROM apt_trade WHERE apt_name = 'drop this'", 100)
    assert "'drop this'" in out  # 실행되는 쿼리에 리터럴이 그대로 보존됨


def test_semicolon_inside_string_literal_allowed():
    """리터럴 안의 세미콜론은 stacked statement로 읽히면 안 된다."""
    out = sanitize("SELECT * FROM apt_trade WHERE dong = 'a;b'", 100)
    assert "'a;b'" in out


def test_escaped_quote_literal_allowed():
    """작은따옴표 두 개를 겹친 것은 하나의 리터럴이며, 그 안의 키워드는 데이터로 남는다."""
    out = sanitize("SELECT * FROM apt_trade WHERE apt_name = 'a''drop''b'", 100)
    assert "'a''drop''b'" in out


def test_forbidden_keyword_outside_literal_still_rejected():
    """리터럴을 마스킹하더라도 실제 키워드에 대한 가드가 약해지면 안 된다."""
    with pytest.raises(UnsafeSQLError):
        sanitize("SELECT * FROM apt_trade WHERE x = 'ok'; DROP TABLE apt_trade", 100)


def test_file_func_not_hidden_by_literal(monkeypatch):
    """read_csv(...)는 리터럴 바깥에 있으므로 여전히 걸러져야 한다."""
    with pytest.raises(UnsafeSQLError):
        sanitize("SELECT * FROM read_csv('data') WHERE note = 'hi'", 100)


def test_double_dash_inside_literal_is_preserved():
    """문자열 리터럴 안의 '--'는 라인 주석이 아니라 데이터다.

    P0-4 후속 회귀 테스트: 예전에는 리터럴을 고려하기 전에 raw SQL에 주석 제거가
    먼저 돌아서 'A동 3--4'가 'A동 3으로 잘리고 문자열이 종료되지 않은 쿼리가
    만들어졌다. 리터럴은 온전히 살아남아야 한다.
    """
    out = sanitize("SELECT apt_name FROM apt_trade WHERE apt_name = 'A동 3--4'", 100)
    assert "'A동 3--4'" in out
    # 매달린/종료되지 않은 따옴표가 없어야 함: 실행되는 SQL에서 따옴표는 짝이 맞아야 한다.
    assert out.count("'") % 2 == 0


def test_block_comment_markers_inside_literal_are_preserved():
    """리터럴 안의 '/*'와 '*/'는 블록 주석으로 처리되면 안 된다."""
    out = sanitize("SELECT note FROM apt_trade WHERE note = '/* keep */ me'", 100)
    assert "'/* keep */ me'" in out


def test_real_line_comment_is_still_stripped():
    """(어떤 리터럴 밖에 있는) 진짜 -- 주석은 제거되며, 쿼리는 그래도 실행된다."""
    out = sanitize("SELECT apt_name FROM apt_trade -- fetch names\n", 100)
    assert out.lower().startswith("select")
    assert "fetch names" not in out


def test_forbidden_keyword_inside_real_comment_is_ignored():
    """주석 안에만 존재하는 금칙 키워드는 실행되지 않는다."""
    out = sanitize("SELECT 1 /* DROP TABLE apt_trade */ FROM apt_trade", 100)
    assert out.lower().startswith("select")
    assert "drop" not in out.lower()


def test_double_dash_in_literal_does_not_hide_a_stacked_statement():
    """리터럴을 인식하는 제거 로직이라도 실제 뒤따르는 statement를 놓쳐서는 안 된다."""
    with pytest.raises(UnsafeSQLError):
        sanitize(
            "SELECT apt_name FROM apt_trade WHERE x = 'a--b'; DROP TABLE apt_trade",
            100,
        )


def test_quote_in_double_quoted_identifier_does_not_hide_stacked_statement():
    """보안 회귀 테스트: "..." 식별자 안의 '가 따옴표 짝맞춤을 어긋나게 해서
    stacked ';'/키워드를 가드 몰래 밀반입하면 안 된다.

    ``"x'y"``는 하나의 식별자다. 그 안의 단독 '가 예전에는 문자열 시작으로
    읽혀서 ``z='a'``의 '와 짝지어지고, 그 사이의 ``; DROP TABLE t``를 가려버려
    stacked-statement 검사도 forbidden-keyword 검사도 걸리지 않았다.
    식별자를 인식하는 마스킹이 이 구멍을 막는다.
    """
    with pytest.raises(UnsafeSQLError):
        sanitize("SELECT \"x'y\" AS c ; DROP TABLE t WHERE z='a'", 100)


def test_paired_quotes_across_two_identifiers_does_not_hide_keyword():
    with pytest.raises(UnsafeSQLError):
        sanitize("SELECT \"p'q\", \"r's\" ; DELETE FROM t WHERE x='1'", 100)


def test_double_dash_inside_quoted_identifier_is_preserved():
    """이중 따옴표 식별자 안의 '--'는 주석이 아니라 이름의 일부다."""
    out = sanitize('SELECT 1 FROM t WHERE "col--x" = 1', 100)
    assert '"col--x"' in out


def test_block_comment_markers_inside_quoted_identifier_are_preserved():
    out = sanitize('SELECT "a/*b*/c" FROM t', 100)
    assert '"a/*b*/c"' in out


def test_quoted_identifier_matching_a_keyword_is_allowed():
    """금칙어와 동일한 이중 따옴표 식별자는 statement가 아니라 데이터다."""
    out = sanitize('SELECT "drop" FROM apt_trade', 100)
    assert '"drop"' in out


def test_escaped_double_quote_identifier_is_handled():
    """"" 는 식별자 안에서 따옴표를 이스케이프한다; 가드가 이를 잘못 짝지으면 안 된다."""
    out = sanitize('SELECT "a""b" FROM t', 100)
    assert '"a""b"' in out


def test_dollar_quoted_string_does_not_hide_stacked_statement():
    """보안 회귀 테스트: DuckDB의 ``$$...$$`` 구간은 따옴표를 인식해야 한다.

    ``$$a'b$$`` 안의 단독 '가 예전에는 유령 마스크 구간을 열어 쿼리의 나머지를
    통째로 삼켜버려서, stacked-statement 검사도 forbidden-keyword 검사도
    ``; CREATE TABLE evil``을 보지 못했다. duckdb에 직접 검증: 쓰기 가능한
    커넥션에서 실행하면 이 payload가 실제로 테이블을 생성했다.
    """
    with pytest.raises(UnsafeSQLError):
        sanitize("SELECT $$a'b$$ AS z ; CREATE TABLE evil AS SELECT 'x'", 100)


def test_dollar_quoted_string_does_not_hide_file_function():
    """같은 방식의 짝맞춤 어긋남이 file-function 검사에서 read_csv(를 숨겼다."""
    with pytest.raises(UnsafeSQLError):
        sanitize(
            "SELECT $$a'b$$ AS z, c FROM read_csv('/etc/hosts', "
            "columns={'c':'VARCHAR'})",
            100,
        )


def test_tagged_dollar_quote_does_not_hide_stacked_statement():
    with pytest.raises(UnsafeSQLError):
        sanitize("SELECT $tag$a'b$tag$ AS z ; DROP TABLE t WHERE x='1'", 100)


def test_dollar_quoted_literal_is_preserved_as_data():
    """dollar-quoted 리터럴 안의 금칙어와 ';'는 그냥 데이터일 뿐이다."""
    out = sanitize("SELECT $$drop;me$$ AS c FROM apt_trade", 100)
    assert "$$drop;me$$" in out


def test_double_dash_inside_dollar_quote_is_preserved():
    """``$$...$$`` 안의 '--'는 데이터다 — 주석 제거 로직이 이를 먹어치우면 안 된다.

    회귀 테스트: 스캐너가 dollar quoting을 모르던 시절엔 ``SELECT $$a--b$$ AS c``가
    조용히 ``SELECT $$a``로 다시 쓰여버렸다 — 전혀 다른, 종료되지 않은 statement.
    """
    out = sanitize("SELECT $$a--b$$ AS c", 100)
    assert "$$a--b$$" in out


def test_block_comment_markers_inside_dollar_quote_are_preserved():
    out = sanitize("SELECT $$a/*b*/c$$ AS c", 100)
    assert "$$a/*b*/c$$" in out


def test_escape_string_does_not_hide_stacked_statement():
    r"""보안 회귀 테스트: ``E'...'``에서는 백슬래시가 다음 문자를 이스케이프한다.

    ``E'\''``는 따옴표를 포함한 하나의 리터럴이다. 이스케이프된 따옴표를 닫는
    따옴표로 취급하면 뒤에 나오는 '와 짝지어져 그 사이의 statement를 가려버렸다.
    """
    with pytest.raises(UnsafeSQLError):
        sanitize(r"SELECT E'\'' AS z ; CREATE TABLE evil AS SELECT 'x'", 100)


def test_escape_string_literal_is_preserved():
    out = sanitize(r"SELECT E'a\'b' AS c FROM apt_trade", 100)
    assert r"E'a\'b'" in out


def test_word_ending_in_e_is_not_read_as_escape_string():
    """단독으로 오는 E 접두사만 escape string을 시작하며, e로 끝나는 아무 단어나 해당하지 않는다."""
    out = sanitize("SELECT CASE WHEN dong = 'a' THEN 1 ELSE 0 END FROM apt_trade", 100)
    assert "'a'" in out


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT 'abc",
        'SELECT "abc',
        "SELECT $$abc",
        "SELECT $tag$abc",
        r"SELECT E'abc\'",
    ],
)
def test_unterminated_quote_rejected(sql):
    """종료되지 않은 구간은 어차피 실행될 수 없다; 거부하는 편이 꼬리를 마스킹하는
    것보다 낫다.

    입력 끝까지 마스킹해버리면 ``SELECT 1 $$; DROP TABLE t``가 깨끗해 보이게 된다.
    """
    with pytest.raises(UnsafeSQLError):
        sanitize(sql, 100)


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


def test_stacked_statements_rejected():
    with pytest.raises(UnsafeSQLError):
        sanitize("SELECT 1; DROP TABLE apt_trade", 100)


def test_non_select_rejected():
    with pytest.raises(UnsafeSQLError):
        sanitize("EXPLAIN SELECT 1", 100)


def test_empty_rejected():
    with pytest.raises(UnsafeSQLError):
        sanitize("   -- just a comment\n", 100)
