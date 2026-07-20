"""Catalog logic shared by the MCP server tools and the web HTTP endpoints.

The dataset discovery / schema / catalog-text logic originally lived inside the
FastMCP-decorated tools in ``server/app.py``. It is extracted here as plain
functions so the web API can reuse it without going through the MCP subprocess.
"""
from __future__ import annotations

from .ingest import CONNECTORS
from .store import duckdb_store


def list_datasets() -> list[dict]:
    """List datasets available in the mart with their title and description."""
    tables = set(duckdb_store.list_tables())
    out = []
    for name, connector in CONNECTORS.items():
        ds = connector.dataset
        out.append(
            {
                "name": ds.name,
                "title": ds.title,
                "description": ds.description,
                "loaded": ds.name in tables,
            }
        )
    return out


def describe_schema(table: str) -> dict:
    """Return column names and types for a table so callers can write SQL."""
    if table not in duckdb_store.list_tables():
        return {"error": f"table '{table}' not found. Call list_datasets first."}
    connector = CONNECTORS.get(table)
    col_docs = connector.dataset.columns if connector else {}
    schema = duckdb_store.table_schema(table)
    for col in schema:
        col["description"] = col_docs.get(col["name"], "")
    return {"table": table, "columns": schema}


def catalog_text() -> str:
    """Human-readable catalog of datasets."""
    lines = ["# pubdata catalog", ""]
    for connector in CONNECTORS.values():
        ds = connector.dataset
        lines.append(f"## {ds.name} — {ds.title}")
        lines.append(ds.description)
        for col, desc in ds.columns.items():
            lines.append(f"- {col}: {desc}")
        lines.append("")
    return "\n".join(lines)
