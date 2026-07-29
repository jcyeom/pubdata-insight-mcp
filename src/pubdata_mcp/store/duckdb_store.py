"""DuckDB 데이터마트 접근: 커넥터 출력을 적재하고 read-only 쿼리를 실행한다.

:class:`~pubdata_mcp.store.base.Store` 계약을 구현한다. 앱에서 ``duckdb``를
import하는 곳은 이 모듈뿐이다.
"""
from __future__ import annotations

from contextlib import contextmanager

import duckdb

from ..config import settings
from ..ingest.base import Dataset
from .base import ColumnInfo, QueryResult


@contextmanager
def connect(read_only: bool = False):
    """마트를 연다. read-only 커넥션은 파일시스템 접근 권한도 함께 잃는다.

    ``read_only``만으로는 DuckDB의 테이블 함수(``read_csv``, ``glob`` 등)가
    임의의 로컬 파일을 읽는 것을 막지 못하는데, 쿼리 경로가 LLM에 의해
    구동되므로 이는 중요한 문제다. ``enable_external_access``가 엔진
    수준에서 이를 차단하며, ``safe_sql.sanitize``의 이름 검사 뒤에 놓인
    두 번째 방어선이다.
    """
    settings.ensure_dirs()
    config = {"enable_external_access": False} if read_only else {}
    conn = duckdb.connect(str(settings.duckdb_path), read_only=read_only, config=config)
    try:
        yield conn
    finally:
        conn.close()


def _quote_ident(name: str) -> str:
    """SQL 식별자를 quote한다. 내장된 quote는 두 배로 늘려 이스케이프를 막는다."""
    return '"' + name.replace('"', '""') + '"'


def _duck_type(sample_value) -> str:
    if isinstance(sample_value, bool):
        return "BOOLEAN"
    if isinstance(sample_value, int):
        return "BIGINT"
    if isinstance(sample_value, float):
        return "DOUBLE"
    return "VARCHAR"


def load_rows(dataset: Dataset, rows: list[dict]) -> int:
    """``rows``를 ``dataset.name``에 idempotent하게 적재한다. 기록된 행 수를 반환한다.

    테이블이 없으면 새로 만든다. 데이터셋이 ``partition_col``을 선언한
    경우, 들어오는 파티션 값에 해당하는 기존 행을 먼저 삭제하므로 한
    지역에 대해 ingest를 재실행해도 그 지역만 교체되고 다른 지역은
    그대로 남는다. 파티션 컬럼이 없으면 테이블 전체가 교체된다.
    """
    if not rows:
        return 0

    columns = list(dataset.columns.keys())
    types = {col: _duck_type(rows[0].get(col)) for col in columns}
    col_defs = ", ".join(f'"{col}" {types[col]}' for col in columns)
    part = dataset.partition_col

    with connect() as conn:
        if part is None:
            conn.execute(f'DROP TABLE IF EXISTS "{dataset.name}"')
        conn.execute(f'CREATE TABLE IF NOT EXISTS "{dataset.name}" ({col_defs})')

        if part is not None:
            part_values = sorted({row.get(part) for row in rows})
            placeholders = ", ".join("?" for _ in part_values)
            conn.execute(
                f'DELETE FROM "{dataset.name}" WHERE "{part}" IN ({placeholders})',
                part_values,
            )

        placeholders = ", ".join("?" for _ in columns)
        conn.executemany(
            f'INSERT INTO "{dataset.name}" VALUES ({placeholders})',
            [[row.get(col) for col in columns] for row in rows],
        )
    return len(rows)


def list_tables() -> list[str]:
    # 파일이 한 번도 생성된 적 없으면(예: 어떤 ingest도 없이 웹 서버가 먼저 뜬 경우)
    # read-only open이 실패한다. 마트가 없는 상태를 그냥 테이블이 없는 것으로 취급해,
    # 카탈로그 엔드포인트가 500을 내는 대신 "아무것도 적재되지 않음"으로 degrade되게 한다.
    if not settings.duckdb_path.exists():
        return []
    with connect(read_only=True) as conn:
        rows = conn.execute("SHOW TABLES").fetchall()
    return [r[0] for r in rows]


def table_schema(table: str) -> list[ColumnInfo]:
    with connect(read_only=True) as conn:
        rows = conn.execute(f"PRAGMA table_info({_quote_ident(table)})").fetchall()
    return [{"name": r[1], "type": r[2]} for r in rows]


def run_query(sql: str, max_rows: int) -> QueryResult:
    """검증된 read-only SELECT를 실행하고 컬럼 + 상한이 적용된 행을 반환한다."""
    with connect(read_only=True) as conn:
        cur = conn.execute(sql)
        columns = [d[0] for d in cur.description]
        rows = cur.fetchmany(max_rows)
    return {
        "columns": columns,
        "rows": [list(r) for r in rows],
        "row_count": len(rows),
        "truncated": len(rows) >= max_rows,
    }
