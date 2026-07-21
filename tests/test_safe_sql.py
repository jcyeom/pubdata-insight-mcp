"""Tests for the read-only SQL guard."""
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
    ],
)
def test_file_access_functions_rejected(sql):
    """DuckDB can read the local filesystem through table functions.

    The keyword blocklist alone does not stop these, so they are rejected by name
    before execution (the read-only connection blocks them again at the engine).
    """
    with pytest.raises(UnsafeSQLError):
        sanitize(sql, 100)


def test_column_named_like_a_reader_still_allowed():
    """Only function *calls* are blocked, not identifiers that merely start with read_."""
    out = sanitize("SELECT read_count FROM apt_trade", 100)
    assert "read_count" in out


def test_keyword_inside_string_literal_allowed():
    """A forbidden word inside a string literal is data, not a statement — allow it."""
    out = sanitize("SELECT apt_name FROM apt_trade WHERE apt_name = 'drop this'", 100)
    assert "'drop this'" in out  # literal preserved in the executed query


def test_semicolon_inside_string_literal_allowed():
    """A semicolon inside a literal must not read as a stacked statement."""
    out = sanitize("SELECT * FROM apt_trade WHERE dong = 'a;b'", 100)
    assert "'a;b'" in out


def test_escaped_quote_literal_allowed():
    """Doubled single-quotes are one literal; the keyword inside stays data."""
    out = sanitize("SELECT * FROM apt_trade WHERE apt_name = 'a''drop''b'", 100)
    assert "'a''drop''b'" in out


def test_forbidden_keyword_outside_literal_still_rejected():
    """Masking literals must not weaken the guard for real keywords."""
    with pytest.raises(UnsafeSQLError):
        sanitize("SELECT * FROM apt_trade WHERE x = 'ok'; DROP TABLE apt_trade", 100)


def test_file_func_not_hidden_by_literal(monkeypatch):
    """read_csv(...) is outside the literal, so it is still caught."""
    with pytest.raises(UnsafeSQLError):
        sanitize("SELECT * FROM read_csv('data') WHERE note = 'hi'", 100)


def test_stacked_statements_rejected():
    with pytest.raises(UnsafeSQLError):
        sanitize("SELECT 1; DROP TABLE apt_trade", 100)


def test_non_select_rejected():
    with pytest.raises(UnsafeSQLError):
        sanitize("EXPLAIN SELECT 1", 100)


def test_empty_rejected():
    with pytest.raises(UnsafeSQLError):
        sanitize("   -- just a comment\n", 100)
