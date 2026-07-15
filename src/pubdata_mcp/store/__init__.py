"""DuckDB data-mart store."""
from .duckdb_store import list_tables, load_rows, run_query, table_schema

__all__ = ["list_tables", "load_rows", "run_query", "table_schema"]
