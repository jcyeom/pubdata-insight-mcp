"""Read-only SQL validation for the MCP query tool.

DuckDB is opened read-only as a second line of defense, but we reject unsafe SQL
*before* execution so the agent gets a clear error and we never rely solely on the
connection flag. Rules:
  - exactly one statement (no stacked queries)
  - must begin with SELECT or WITH
  - no DDL/DML/side-effecting keywords anywhere
  - a LIMIT is enforced (appended when the query omits one)
"""
from __future__ import annotations

import re

# Side-effecting / escaping keywords rejected as standalone tokens.
FORBIDDEN = {
    "insert", "update", "delete", "drop", "create", "alter", "truncate",
    "attach", "detach", "copy", "export", "import", "install", "load",
    "pragma", "set", "call", "vacuum", "analyze", "grant", "revoke",
    "replace", "merge", "reindex",
}

_COMMENT_LINE = re.compile(r"--[^\n]*")
_COMMENT_BLOCK = re.compile(r"/\*.*?\*/", re.DOTALL)
_WORD = re.compile(r"[a-zA-Z_][a-zA-Z0-9_]*")
_LIMIT = re.compile(r"\blimit\b", re.IGNORECASE)
# A single-quoted string literal, with '' as the escaped inner quote. Masked out
# before keyword/semicolon checks so literal data ('drop', 'a;b') isn't misread as
# SQL. The literal stays intact in the returned query — only the *checked* copy is
# masked.
_STRING_LIT = re.compile(r"'(?:[^']|'')*'")

# DuckDB reaches the local filesystem through table functions rather than keywords,
# so the FORBIDDEN set above cannot catch them. Match the *call* form only, so a
# column merely named e.g. read_count stays allowed.
_FILE_FUNC = re.compile(
    r"\b(read_[a-z_]*|[a-z_]*_scan|glob|sniff_csv)\s*\(",
    re.IGNORECASE,
)


class UnsafeSQLError(ValueError):
    """Raised when a query violates the read-only policy."""


def _strip_comments(sql: str) -> str:
    sql = _COMMENT_BLOCK.sub(" ", sql)
    sql = _COMMENT_LINE.sub(" ", sql)
    return sql.strip()


def sanitize(sql: str, max_rows: int) -> str:
    """Validate ``sql`` and return an execution-ready read-only query.

    Raises ``UnsafeSQLError`` on any violation.
    """
    cleaned = _strip_comments(sql)
    if not cleaned:
        raise UnsafeSQLError("empty query")

    body = cleaned.rstrip(";")
    # All structural checks run on a copy with string literals blanked out, so a
    # keyword or ';' that is merely data does not trip the guard. The original body
    # (literals intact) is what actually executes.
    checked = _STRING_LIT.sub(" ", body)

    # Reject stacked statements. A single trailing semicolon is allowed.
    if ";" in checked:
        raise UnsafeSQLError("multiple statements are not allowed")

    lowered = checked.lower()
    first = _WORD.search(lowered)
    if not first or first.group(0) not in ("select", "with"):
        raise UnsafeSQLError("only SELECT / WITH queries are allowed")

    tokens = set(_WORD.findall(lowered))
    hit = tokens & FORBIDDEN
    if hit:
        raise UnsafeSQLError(f"forbidden keyword(s): {', '.join(sorted(hit))}")

    file_func = _FILE_FUNC.search(checked)
    if file_func:
        raise UnsafeSQLError(
            f"file-access function is not allowed: {file_func.group(1)}"
        )

    # Enforce a row cap. If the caller already limited rows, keep the lower value
    # by wrapping; otherwise append our limit.
    if _LIMIT.search(checked):
        return f"SELECT * FROM ({body}) AS _capped LIMIT {max_rows}"
    return f"{body} LIMIT {max_rows}"
