"""The storage contract the rest of the app codes against.

Everything above this layer — ``catalog``, the MCP tools in ``server/app.py``, the
ingest entry points — reaches the data mart through exactly these four callables
and never imports ``duckdb`` itself. This module names that seam so a second
backend (MotherDuck, Postgres, ...) can be dropped in without touching callers.

Note what is deliberately *absent*: ``duckdb_store.connect()``. It yields a live
DuckDB connection, so it is an implementation detail, not part of the contract.
Only tests use it (to create the mart file or seed rows directly); no production
caller does. A new backend therefore does not have to expose a connection object
at all.

The protocol is written to be satisfied by a *module*, matching how the store is
used today (``from ..store import duckdb_store``); a class instance satisfies it
just as well. ``tests/test_store_interface.py`` enforces the match.
"""
from __future__ import annotations

from typing import Any, Protocol, TypedDict, runtime_checkable

from ..ingest.base import Dataset


class ColumnInfo(TypedDict):
    """One column as reported by :meth:`Store.table_schema`."""

    name: str
    type: str  # backend-native type name, e.g. "BIGINT"


class QueryResult(TypedDict):
    """The shape :meth:`Store.run_query` returns.

    This is also the JSON the MCP ``query_sql`` tool hands to the agent and, via
    ``/api/ask``, what reaches the frontend — so the field names are a public
    contract, not an internal detail. ``truncated`` tells the caller the row cap
    was hit and more rows exist.
    """

    columns: list[str]
    rows: list[list[Any]]
    row_count: int
    truncated: bool


@runtime_checkable
class Store(Protocol):
    """Read/write access to the data mart."""

    def load_rows(self, dataset: Dataset, rows: list[dict]) -> int:
        """Idempotently load ``rows`` into ``dataset.name``; return rows written.

        Must be safe to re-run. When ``dataset.partition_col`` is set, only the
        partitions present in ``rows`` are replaced, so ingesting one region leaves
        the other regions intact; without it the table is replaced wholesale.
        Creates the table when absent. An empty ``rows`` is a no-op returning 0.
        """
        ...

    def list_tables(self) -> list[str]:
        """Return the mart's table names.

        Returns ``[]`` — never raises — when the mart does not exist yet, so the
        catalog endpoints degrade to "nothing loaded" instead of failing before the
        first ingest.
        """
        ...

    def table_schema(self, table: str) -> list[ColumnInfo]:
        """Return ``table``'s columns in declaration order."""
        ...

    def run_query(self, sql: str, max_rows: int) -> QueryResult:
        """Execute an already-validated read-only SELECT, capped at ``max_rows``.

        Implementations MUST enforce read-only at the backend as a second line of
        defense; ``sql`` arrives from an LLM and ``server.safe_sql.sanitize`` alone
        is not the only thing standing between it and the data. How that is
        enforced is backend-specific — a read-only connection for DuckDB, a
        SELECT-only role for a server-based DB.
        """
        ...
