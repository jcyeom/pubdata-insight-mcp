"""Data-mart store.

``base`` holds the backend-agnostic contract (:class:`Store`); ``duckdb_store`` is
the only implementation today and the names re-exported here bind to it. Callers
should import from this package, not from ``duckdb_store`` directly, so swapping
the backend stays a one-line change here.
"""
from .base import ColumnInfo, QueryResult, Store
from .duckdb_store import list_tables, load_rows, run_query, table_schema

__all__ = [
    "ColumnInfo",
    "QueryResult",
    "Store",
    "list_tables",
    "load_rows",
    "run_query",
    "table_schema",
]
