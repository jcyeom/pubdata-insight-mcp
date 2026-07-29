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


def test_double_dash_inside_literal_is_preserved():
    """A '--' inside a string literal is data, not a line comment.

    Regression for the P0-4 follow-up: comment stripping used to run on the raw
    SQL before literals were considered, truncating 'A동 3--4' to 'A동 3 and
    producing an unterminated-string query. The literal must survive intact.
    """
    out = sanitize("SELECT apt_name FROM apt_trade WHERE apt_name = 'A동 3--4'", 100)
    assert "'A동 3--4'" in out
    # No dangling/unterminated quote: quotes must be balanced in the executed SQL.
    assert out.count("'") % 2 == 0


def test_block_comment_markers_inside_literal_are_preserved():
    """'/*' and '*/' inside a literal must not be treated as a block comment."""
    out = sanitize("SELECT note FROM apt_trade WHERE note = '/* keep */ me'", 100)
    assert "'/* keep */ me'" in out


def test_real_line_comment_is_still_stripped():
    """A genuine -- comment (outside any literal) is removed; the query still runs."""
    out = sanitize("SELECT apt_name FROM apt_trade -- fetch names\n", 100)
    assert out.lower().startswith("select")
    assert "fetch names" not in out


def test_forbidden_keyword_inside_real_comment_is_ignored():
    """A forbidden keyword that lives only inside a comment is not executed."""
    out = sanitize("SELECT 1 /* DROP TABLE apt_trade */ FROM apt_trade", 100)
    assert out.lower().startswith("select")
    assert "drop" not in out.lower()


def test_double_dash_in_literal_does_not_hide_a_stacked_statement():
    """The literal-aware strip must not let a real trailing statement slip through."""
    with pytest.raises(UnsafeSQLError):
        sanitize(
            "SELECT apt_name FROM apt_trade WHERE x = 'a--b'; DROP TABLE apt_trade",
            100,
        )


def test_quote_in_double_quoted_identifier_does_not_hide_stacked_statement():
    """Security regression: a ' inside a "..." identifier must not desync quote
    pairing and smuggle a stacked ';'/keyword past the guard.

    ``"x'y"`` is one identifier; the lone ' inside it used to be read as a string
    open, pairing with the ' in ``z='a'`` and masking the ``; DROP TABLE t``
    between them so neither the stacked-statement nor forbidden-keyword check
    fired. Identifier-aware masking closes that.
    """
    with pytest.raises(UnsafeSQLError):
        sanitize("SELECT \"x'y\" AS c ; DROP TABLE t WHERE z='a'", 100)


def test_paired_quotes_across_two_identifiers_does_not_hide_keyword():
    with pytest.raises(UnsafeSQLError):
        sanitize("SELECT \"p'q\", \"r's\" ; DELETE FROM t WHERE x='1'", 100)


def test_double_dash_inside_quoted_identifier_is_preserved():
    """A '--' inside a double-quoted identifier is part of the name, not a comment."""
    out = sanitize('SELECT 1 FROM t WHERE "col--x" = 1', 100)
    assert '"col--x"' in out


def test_block_comment_markers_inside_quoted_identifier_are_preserved():
    out = sanitize('SELECT "a/*b*/c" FROM t', 100)
    assert '"a/*b*/c"' in out


def test_quoted_identifier_matching_a_keyword_is_allowed():
    """A double-quoted identifier equal to a forbidden word is data, not a statement."""
    out = sanitize('SELECT "drop" FROM apt_trade', 100)
    assert '"drop"' in out


def test_escaped_double_quote_identifier_is_handled():
    """"" escapes a quote inside an identifier; the guard must not mis-pair on it."""
    out = sanitize('SELECT "a""b" FROM t', 100)
    assert '"a""b"' in out


def test_dollar_quoted_string_does_not_hide_stacked_statement():
    """Security regression: DuckDB ``$$...$$`` spans must be quote-aware.

    A lone ' inside ``$$a'b$$`` used to open a phantom mask span that swallowed the
    rest of the query, so neither the stacked-statement nor the forbidden-keyword
    check saw ``; CREATE TABLE evil``. Verified against duckdb: the payload really
    did create the table when run on a writable connection.
    """
    with pytest.raises(UnsafeSQLError):
        sanitize("SELECT $$a'b$$ AS z ; CREATE TABLE evil AS SELECT 'x'", 100)


def test_dollar_quoted_string_does_not_hide_file_function():
    """The same desync used to hide read_csv( from the file-function check."""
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
    """A forbidden word and a ';' inside a dollar-quoted literal are just data."""
    out = sanitize("SELECT $$drop;me$$ AS c FROM apt_trade", 100)
    assert "$$drop;me$$" in out


def test_double_dash_inside_dollar_quote_is_preserved():
    """A '--' inside ``$$...$$`` is data — the comment stripper must not eat it.

    Regression: the scanner did not know about dollar quoting, so
    ``SELECT $$a--b$$ AS c`` was silently rewritten to ``SELECT $$a`` — a different,
    unterminated statement.
    """
    out = sanitize("SELECT $$a--b$$ AS c", 100)
    assert "$$a--b$$" in out


def test_block_comment_markers_inside_dollar_quote_are_preserved():
    out = sanitize("SELECT $$a/*b*/c$$ AS c", 100)
    assert "$$a/*b*/c$$" in out


def test_escape_string_does_not_hide_stacked_statement():
    r"""Security regression: in ``E'...'`` a backslash escapes the next character.

    ``E'\''`` is one literal containing a quote. Treating the escaped quote as the
    closing quote paired it with a later ' and masked the statement in between.
    """
    with pytest.raises(UnsafeSQLError):
        sanitize(r"SELECT E'\'' AS z ; CREATE TABLE evil AS SELECT 'x'", 100)


def test_escape_string_literal_is_preserved():
    out = sanitize(r"SELECT E'a\'b' AS c FROM apt_trade", 100)
    assert r"E'a\'b'" in out


def test_word_ending_in_e_is_not_read_as_escape_string():
    """Only a standalone E prefix starts an escape string, not any word ending in e."""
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
    """Unterminated spans cannot execute anyway; rejecting beats masking the tail.

    Masking to end-of-input would let ``SELECT 1 $$; DROP TABLE t`` look clean.
    """
    with pytest.raises(UnsafeSQLError):
        sanitize(sql, 100)


def test_stacked_statements_rejected():
    with pytest.raises(UnsafeSQLError):
        sanitize("SELECT 1; DROP TABLE apt_trade", 100)


def test_non_select_rejected():
    with pytest.raises(UnsafeSQLError):
        sanitize("EXPLAIN SELECT 1", 100)


def test_empty_rejected():
    with pytest.raises(UnsafeSQLError):
        sanitize("   -- just a comment\n", 100)
