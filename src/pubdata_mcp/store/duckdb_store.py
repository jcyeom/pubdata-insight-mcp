"""DuckDB data-mart access: load connector output and run read-only queries.

Implements the :class:`~pubdata_mcp.store.base.Store` contract. This module is the
only place in the app that imports ``duckdb``.
"""
from __future__ import annotations

from contextlib import contextmanager

import duckdb

from ..config import settings
from ..ingest.base import Dataset
from .base import ColumnInfo, QueryResult


@contextmanager
def connect(read_only: bool = False):
    """Open the mart. Read-only connections also lose filesystem access.

    ``read_only`` alone does not stop DuckDB's table functions (``read_csv``,
    ``glob``, ...) from reading arbitrary local files, which matters because the
    query path is driven by an LLM. ``enable_external_access`` closes that at the
    engine, behind the name check in ``safe_sql.sanitize``.
    """
    settings.ensure_dirs()
    config = {"enable_external_access": False} if read_only else {}
    conn = duckdb.connect(str(settings.duckdb_path), read_only=read_only, config=config)
    try:
        yield conn
    finally:
        conn.close()


def _quote_ident(name: str) -> str:
    """Quote a SQL identifier, doubling embedded quotes so it cannot be escaped."""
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
    """Idempotently load ``rows`` into ``dataset.name``. Returns row count written.

    The table is created if absent. When the dataset declares a ``partition_col``,
    existing rows for the incoming partition values are deleted first, so re-running
    ingest for one region replaces just that region and leaves other regions intact.
    Without a partition column the table is fully replaced.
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
    # A read-only open fails if the file was never created (e.g. web server started
    # before any ingest). Treat a missing mart as simply having no tables so the
    # catalog endpoints degrade to "nothing loaded" instead of 500-ing.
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
    """Execute a validated read-only SELECT and return columns + capped rows."""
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
