"""MCP 쿼리 툴을 위한 read-only SQL 검증.

DuckDB를 read-only로 여는 것은 2차 방어선이고, 안전하지 않은 SQL은 실행 *전에* 거부한다.
그래야 에이전트가 명확한 에러를 받고, 커넥션 플래그 하나에만 의존하지 않게 된다. 규칙:
  - 정확히 한 개의 문장 (stacked query 금지)
  - SELECT 또는 WITH로 시작해야 함
  - DDL/DML 등 부수효과를 내는 키워드는 어디에도 없어야 함
  - LIMIT 강제 (쿼리에 없으면 덧붙인다)
"""
from __future__ import annotations

import re

# 부수효과를 내거나 샌드박스를 벗어나는 키워드. 독립 토큰으로 등장하면 거부한다.
FORBIDDEN = {
    "insert", "update", "delete", "drop", "create", "alter", "truncate",
    "attach", "detach", "copy", "export", "import", "install", "load",
    "pragma", "set", "call", "vacuum", "analyze", "grant", "revoke",
    "replace", "merge", "reindex",
}

_WORD = re.compile(r"[a-zA-Z_][a-zA-Z0-9_]*")
_LIMIT = re.compile(r"\blimit\b", re.IGNORECASE)
# DuckDB dollar-quoted 문자열의 여는 구분자: $$ 또는 $tag$.
_DOLLAR_OPEN = re.compile(r"\$([a-zA-Z_][a-zA-Z0-9_]*)?\$")

# DuckDB는 키워드가 아니라 테이블 함수로 로컬 파일시스템에 접근하므로, 위의 FORBIDDEN
# 집합으로는 잡을 수 없다. *호출* 형태만 매치해, 이름만 read_count 같은 컬럼은 계속
# 허용되도록 한다. parquet_scan 외의 parquet_* 메타데이터 함수(parquet_metadata,
# parquet_schema, parquet_file_metadata, parquet_full_metadata, parquet_kv_metadata,
# parquet_bloom_probe)도 duckdb_functions()로 확인하면 전부 로컬 경로를 VARCHAR로 받아
# 읽으므로 parquet_[a-z_]*로 함께 잡는다 (parquet_scan과 겹치는 것은 무해하다). query()는
# 파일 함수가 아니라 인용 문자열 하나를 SQL로 실행하는 테이블 함수인데, 그 문자열이
# checked/idents 두 사본 모두에서 인용 구간으로 마스킹되므로 안에 read_csv(...)나
# 금칙 키워드를 숨기면 FORBIDDEN·_FILE_FUNC 검사를 통째로 우회한다 — 실행 전 이름으로
# 거부해야 하는 이유가 같으므로 이 목록에 함께 넣는다 (query_table은 테이블명만 받아
# 카탈로그를 조회할 뿐 SQL을 실행하지 않으므로 대상이 아니다).
_FILE_FUNC = re.compile(
    r"\b(read_[a-z_]*|[a-z_]*_scan|glob|sniff_csv|parquet_[a-z_]*|query)\s*\(",
    re.IGNORECASE,
)

# 검사 사본에서 인용 구간을 대신하는 자리표시자. 공백이면 안 된다: _scan 말미의
# strip()과 sanitize의 rstrip(";")이 인용 구간만 남은 꼬리를 지워, 그 앞의 ';'를
# trailing으로 만들고 stacked-statement 검사를 통과시켜 버린다. 단어 문자가 아니므로
# 토큰 경계 역할은 공백과 똑같이 한다.
_MASK = "?"


class UnsafeSQLError(ValueError):
    """쿼리가 read-only 정책을 위반할 때 발생한다."""


def _quoted_span_end(sql: str, i: int) -> int | None:
    """``i``에서 시작하는 인용 구간의 바로 다음 인덱스를 반환한다. 아니면 ``None``.

    DuckDB가 이해하는 모든 구간 종류를 처리한다. 각 종류가 단독 인용 문자를 품을 수
    있고, 그러면 호출자의 인용 짝 맞추기가 어긋나기 때문이다:
      - ``'text'``      표준 리터럴. ``''``가 내부 인용부호를 escape 한다
      - ``"ident"``     인용된 식별자. ``""``가 내부 인용부호를 escape 한다
      - ``$$text$$`` / ``$tag$text$tag$``   dollar-quoted 리터럴. escape 없음

    ``E'...'`` escape 문자열은 :func:`_scan`이 인식하고(단어 문자로 시작한다)
    :func:`_escape_string_end`가 닫는다.

    구간이 끝내 닫히지 않으면 ``UnsafeSQLError``를 던진다. 그런 SQL은 실행될 수 없고,
    미종료된 나머지를 인용된 데이터로 취급하면 그 뒤에 stacked statement를 숨길 수
    있기 때문이다.
    """
    n = len(sql)
    ch = sql[i]
    if ch in ("'", '"'):
        j = i + 1
        while j < n:
            if sql[j] == ch:
                if j + 1 < n and sql[j + 1] == ch:
                    j += 2  # 인용부호 두 개: escape된 것이므로 구간이 이어진다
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
    """여는 ``'``가 ``i``에 있는 ``E'...'`` 리터럴의 바로 다음 인덱스를 반환한다.

    표준 리터럴과 달리 여기서는 backslash가 다음 문자를 escape 한다. 따라서
    ``E'\\''``는 인용부호 하나를 담은 문자열 하나이지, 빈 문자열 뒤에 인용부호가
    떨어져 붙은 것이 아니다. 인용부호 두 개로 escape 하는 방식도 그대로 유효하다.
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


def sanitize(sql: str, max_rows: int) -> str:
    """``sql``을 검증하고 실행 가능한 read-only 쿼리를 반환한다.

    위반 사항이 하나라도 있으면 ``UnsafeSQLError``를 던진다.
    """
    cleaned, masked, idents = _scan(sql)
    if not cleaned:
        raise UnsafeSQLError("empty query")

    # 끝에 붙은 세미콜론 하나는 허용한다. 두 사본은 길이가 다르므로 인덱스가
    # 정렬되지는 않지만, 필요한 불변식은 더 약하다: 인용 구간이 검사 사본에서
    # 공백이 아닌 자리표시자로 남기 때문에, checked에서 trailing인 ';'는 cleaned
    # 에서도 반드시 trailing이다. 즉 두 사본의 "끝에 붙은 세미콜론" 판정이 일치한다.
    body = cleaned.rstrip(";")
    checked = masked.rstrip(";")

    # stacked statement를 거부한다.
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

    # 인용된 식별자를 벗겨낸 사본에서 찾는다. DuckDB는 "read_csv"(...)도 함수로
    # resolve하므로, 마스킹된 사본에서 찾으면 따옴표 한 쌍으로 가드를 지나갈 수 있다.
    file_func = _FILE_FUNC.search(idents)
    if file_func:
        raise UnsafeSQLError(
            f"file-access function is not allowed: {file_func.group(1)}"
        )

    # 행 수 상한을 강제한다. 호출자가 이미 LIMIT을 걸었다면 감싸서 더 낮은 값이
    # 적용되게 하고, 아니라면 우리 LIMIT을 덧붙인다.
    if _LIMIT.search(checked):
        return f"SELECT * FROM ({body}) AS _capped LIMIT {max_rows}"
    return f"{body} LIMIT {max_rows}"
