"""MCP server exposing the public-data mart over stdio.

Tools:
  - list_datasets      : discover available tables + descriptions
  - describe_schema    : column names/types for a table
  - query_sql          : run a validated read-only SELECT
  - price_stats        : pre-built analytics over apt_trade (avg/min/max by group)
  - correlate          : cross-dataset Pearson correlation on shared keys
"""
from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from ..config import settings
from ..ingest import CONNECTORS
from ..store import duckdb_store
from .safe_sql import UnsafeSQLError, sanitize

mcp = FastMCP("pubdata-mcp")


@mcp.tool()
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


@mcp.tool()
def describe_schema(table: str) -> dict:
    """Return column names and types for a table so the agent can write SQL."""
    if table not in duckdb_store.list_tables():
        return {"error": f"table '{table}' not found. Call list_datasets first."}
    connector = CONNECTORS.get(table)
    col_docs = connector.dataset.columns if connector else {}
    schema = duckdb_store.table_schema(table)
    for col in schema:
        col["description"] = col_docs.get(col["name"], "")
    return {"table": table, "columns": schema}


@mcp.tool()
def query_sql(sql: str) -> dict:
    """Run a read-only SELECT against the mart.

    Only single SELECT / WITH statements are allowed; results are row-capped.
    Use describe_schema to learn column names before querying.
    """
    try:
        safe = sanitize(sql, settings.max_rows)
    except UnsafeSQLError as exc:
        return {"error": f"rejected: {exc}"}
    try:
        return duckdb_store.run_query(safe, settings.max_rows)
    except Exception as exc:  # surface DuckDB errors to the agent
        return {"error": f"query failed: {exc}"}


@mcp.tool()
def price_stats(table: str = "apt_trade", group_by: str = "sigungu") -> dict:
    """Average / min / max / count of price_manwon grouped by a column.

    A convenience analytics tool so the agent needn't hand-write aggregation SQL.
    """
    allowed_groups = {"sigungu", "dong", "apt_name", "build_year"}
    if group_by not in allowed_groups:
        return {"error": f"group_by must be one of {sorted(allowed_groups)}"}
    sql = (
        f'SELECT "{group_by}" AS grp, COUNT(*) AS trades, '
        f"ROUND(AVG(price_manwon)) AS avg_manwon, "
        f"MIN(price_manwon) AS min_manwon, MAX(price_manwon) AS max_manwon "
        f'FROM "{table}" GROUP BY "{group_by}" ORDER BY avg_manwon DESC'
    )
    try:
        safe = sanitize(sql, settings.max_rows)
        return duckdb_store.run_query(safe, settings.max_rows)
    except Exception as exc:
        return {"error": f"stats failed: {exc}"}


@mcp.tool()
def correlate(table_a: str, col_a: str, table_b: str, col_b: str) -> dict:
    """Pearson correlation between two numeric columns across two datasets.

    Joins the tables on their shared keys (obs_date and/or region_code) and returns
    corr(col_a, col_b) plus the joined sample size. Example: correlate weather.avg_wind_ms
    with air_quality.pm10 to see whether windy days have cleaner air.
    Table and column names are validated against the live schema before use.
    """
    tables = set(duckdb_store.list_tables())
    for tbl in (table_a, table_b):
        if tbl not in tables:
            return {"error": f"table '{tbl}' not found. Call list_datasets first."}

    cols_a = {c["name"] for c in duckdb_store.table_schema(table_a)}
    cols_b = {c["name"] for c in duckdb_store.table_schema(table_b)}
    if col_a not in cols_a:
        return {"error": f"column '{col_a}' not in {table_a}. Use describe_schema."}
    if col_b not in cols_b:
        return {"error": f"column '{col_b}' not in {table_b}. Use describe_schema."}

    join_keys = [k for k in ("obs_date", "region_code") if k in cols_a and k in cols_b]
    if not join_keys:
        return {"error": f"{table_a} and {table_b} share no join key (obs_date/region_code)."}

    # Identifiers are whitelisted against the schema above, so interpolation is safe.
    on = " AND ".join(f'a."{k}" = b."{k}"' for k in join_keys)
    sql = (
        f'SELECT ROUND(corr(a."{col_a}", b."{col_b}"), 4) AS correlation, COUNT(*) AS n '
        f'FROM "{table_a}" a JOIN "{table_b}" b ON {on}'
    )
    try:
        res = duckdb_store.run_query(sanitize(sql, settings.max_rows), settings.max_rows)
        row = res["rows"][0] if res["rows"] else [None, 0]
        return {
            "correlation": row[0],
            "n": row[1],
            "a": f"{table_a}.{col_a}",
            "b": f"{table_b}.{col_b}",
            "joined_on": join_keys,
        }
    except Exception as exc:
        return {"error": f"correlate failed: {exc}"}


@mcp.resource("pubdata://catalog")
def catalog() -> str:
    """Human-readable catalog of datasets, exposed as an MCP resource."""
    lines = ["# pubdata catalog", ""]
    for connector in CONNECTORS.values():
        ds = connector.dataset
        lines.append(f"## {ds.name} — {ds.title}")
        lines.append(ds.description)
        for col, desc in ds.columns.items():
            lines.append(f"- {col}: {desc}")
        lines.append("")
    return "\n".join(lines)


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
