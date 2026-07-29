"""데이터마트 스토어.

``base``는 백엔드 독립적인 계약(:class:`Store`)을 담고 있고, ``duckdb_store``가
현재 유일한 구현체라 여기서 재노출하는 이름들은 전부 그것에 바인딩된다. 호출자는
``duckdb_store``를 직접 import하지 말고 이 패키지에서 import해야 한다. 그래야
백엔드를 교체할 때 여기 한 줄만 바꾸면 된다.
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
