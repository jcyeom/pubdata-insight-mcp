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

_WORD = re.compile(r"[a-zA-Z_][a-zA-Z0-9_]*")
_LIMIT = re.compile(r"\blimit\b", re.IGNORECASE)
# Opening delimiter of a DuckDB dollar-quoted string: $$ or $tag$.
_DOLLAR_OPEN = re.compile(r"\$([a-zA-Z_][a-zA-Z0-9_]*)?\$")

# DuckDB reaches the local filesystem through table functions rather than keywords,
# so the FORBIDDEN set above cannot catch them. Match the *call* form only, so a
# column merely named e.g. read_count stays allowed.
_FILE_FUNC = re.compile(
    r"\b(read_[a-z_]*|[a-z_]*_scan|glob|sniff_csv)\s*\(",
    re.IGNORECASE,
)


class UnsafeSQLError(ValueError):
    """Raised when a query violates the read-only policy."""


def _quoted_span_end(sql: str, i: int) -> int | None:
    """Return the index just past the quoted span starting at ``i``, else ``None``.

    Handles every span kind DuckDB understands, because each of them can carry a
    lone quote character that would otherwise desync the caller's quote pairing:
      - ``'text'``      standard literal, ``''`` escapes an inner quote
      - ``"ident"``     quoted identifier, ``""`` escapes an inner quote
      - ``$$text$$`` / ``$tag$text$tag$``   dollar-quoted literal, no escapes

    ``E'...'`` escape strings are recognised by :func:`_scan` (they begin with a
    word character) and closed by :func:`_escape_string_end`.

    Raises ``UnsafeSQLError`` when the span never closes: such SQL cannot execute,
    and treating the unterminated remainder as quoted data would let a stacked
    statement hide behind it.
    """
    n = len(sql)
    ch = sql[i]
    if ch in ("'", '"'):
        j = i + 1
        while j < n:
            if sql[j] == ch:
                if j + 1 < n and sql[j + 1] == ch:
                    j += 2  # doubled quote: escaped, span continues
                    continue
                return j + 1
            j += 1
        raise UnsafeSQLError("unterminated quoted string or identifier")
    if ch == "$":
        opening = _DOLLAR_OPEN.match(sql, i)
        if not opening:
            return None
        delimiter = opening.group(0)
        close = sql.find(delimiter, opening.end())
        if close < 0:
            raise UnsafeSQLError("unterminated dollar-quoted string")
        return close + len(delimiter)
    return None


def _escape_string_end(sql: str, i: int) -> int:
    """Return the index just past an ``E'...'`` literal whose opening ``'`` is at ``i``.

    Unlike a standard literal, a backslash escapes the next character here, so
    ``E'\\''`` is one string containing a quote — not an empty string followed by a
    stray quote. Doubled quotes still escape as well.
    """
    n = len(sql)
    j = i + 1
    while j < n:
        ch = sql[j]
        if ch == "\\":
            j += 2
            continue
        if ch == "'":
            if j + 1 < n and sql[j + 1] == "'":
                j += 2
                continue
            return j + 1
        j += 1
    raise UnsafeSQLError("unterminated quoted string or identifier")


def _scan(sql: str) -> tuple[str, str]:
    """Tokenize ``sql`` once, returning ``(cleaned, checked)``.

    A single left-to-right pass is the whole point: one tokenizer owns quote state,
    so comment stripping and guard masking can never disagree about where a quoted
    span begins or ends. Two earlier bypasses came from exactly that disagreement.

      ``cleaned`` — comments outside quoted spans removed, quoted spans verbatim.
                    This is what actually executes, so a value or identifier that
                    contains ``--`` or ``/*`` (``'A동 3--4'``) survives intact.
      ``checked`` — the same text with every quoted span collapsed to one space.
                    All structural checks run here, so SQL-looking *data*
                    (``'drop'``, ``'a;b'``, ``$$a'b$$``) cannot trip the guard, and
                    conversely a real ``;`` or keyword cannot hide inside a
                    mis-paired quote.
    """
    cleaned: list[str] = []
    checked: list[str] = []
    i, n = 0, len(sql)
    while i < n:
        word = _WORD.match(sql, i)
        if word:
            end = word.end()
            # An E prefix turns the following literal into a backslash-escape
            # string; consume both together so \' does not read as the close.
            if word.group(0) in ("E", "e") and end < n and sql[end] == "'":
                span_end = _escape_string_end(sql, end)
                cleaned.append(sql[i:span_end])
                checked.append(" ")
                i = span_end
                continue
            cleaned.append(word.group(0))
            checked.append(word.group(0))
            i = end
            continue

        span_end = _quoted_span_end(sql, i)
        if span_end is not None:
            cleaned.append(sql[i:span_end])
            checked.append(" ")
            i = span_end
            continue

        ch = sql[i]
        if ch == "-" and i + 1 < n and sql[i + 1] == "-":
            # Line comment: drop through to end of line (leave the newline).
            i += 2
            while i < n and sql[i] != "\n":
                i += 1
            cleaned.append(" ")
            checked.append(" ")
            continue
        if ch == "/" and i + 1 < n and sql[i + 1] == "*":
            # Block comment: drop through to the closing */ (or end of input).
            i += 2
            while i < n and not (sql[i] == "*" and i + 1 < n and sql[i + 1] == "/"):
                i += 1
            i += 2
            cleaned.append(" ")
            checked.append(" ")
            continue
        cleaned.append(ch)
        checked.append(ch)
        i += 1
    return "".join(cleaned).strip(), "".join(checked).strip()


def sanitize(sql: str, max_rows: int) -> str:
    """Validate ``sql`` and return an execution-ready read-only query.

    Raises ``UnsafeSQLError`` on any violation.
    """
    cleaned, masked = _scan(sql)
    if not cleaned:
        raise UnsafeSQLError("empty query")

    # A single trailing semicolon is allowed; it is a plain character in both
    # copies, so stripping it from each keeps them aligned.
    body = cleaned.rstrip(";")
    checked = masked.rstrip(";")

    # Reject stacked statements.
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
