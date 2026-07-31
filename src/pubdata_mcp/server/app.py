"""공공데이터 마트를 stdio로 노출하는 MCP 서버.

툴:
  - list_datasets      : 사용 가능한 테이블 + 설명 조회
  - describe_schema    : 테이블의 컬럼명/타입
  - query_sql          : 검증을 거친 read-only SELECT 실행
  - price_stats        : apt_trade 사전 정의 분석 (그룹별 avg/min/max)
  - correlate          : 공유 키 기반 데이터셋 간 Pearson 상관
"""
from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from .. import catalog
from ..config import settings
from ..sql_ident import quote_ident
from ..store import duckdb_store
from .safe_sql import UnsafeSQLError, sanitize

mcp = FastMCP("pubdata-mcp")


@mcp.tool()
def list_datasets() -> list[dict]:
    """마트에서 사용 가능한 데이터셋을 제목·설명과 함께 나열한다."""
    return catalog.list_datasets()


@mcp.tool()
def describe_schema(table: str) -> dict:
    """에이전트가 SQL을 작성할 수 있도록 테이블의 컬럼명과 타입을 반환한다."""
    return catalog.describe_schema(table)


@mcp.tool()
def query_sql(sql: str) -> dict:
    """마트에 read-only SELECT를 실행한다.

    단일 SELECT / WITH 문만 허용되며 결과 행 수에 상한이 걸린다.
    쿼리 전에 describe_schema로 컬럼명을 먼저 확인하라.
    """
    try:
        safe = sanitize(sql, settings.max_rows)
    except UnsafeSQLError as exc:
        return {"error": f"rejected: {exc}"}
    try:
        return duckdb_store.run_query(safe, settings.max_rows)
    except Exception as exc:  # DuckDB 에러를 에이전트에게 그대로 노출한다
        return {"error": f"query failed: {exc}"}


@mcp.tool()
def price_stats(table: str = "apt_trade", group_by: str = "sigungu") -> dict:
    """price_manwon을 한 컬럼으로 그룹핑해 평균 / 최소 / 최대 / 건수를 낸다.

    에이전트가 집계 SQL을 직접 작성하지 않아도 되게 하는 편의 분석 툴이다.
    """
    allowed_groups = {"sigungu", "dong", "apt_name", "build_year"}
    if group_by not in allowed_groups:
        return {"error": f"group_by must be one of {sorted(allowed_groups)}"}
    # correlate와 마찬가지로 테이블명을 라이브 스키마로 검증해, 이름이 SQL에
    # 그대로 보간되는 일이 없게 한다.
    if table not in set(duckdb_store.list_tables()):
        return {"error": f"table '{table}' not found. Call list_datasets first."}
    sql = (
        f"SELECT {quote_ident(group_by)} AS grp, COUNT(*) AS trades, "
        f"ROUND(AVG(price_manwon)) AS avg_manwon, "
        f"MIN(price_manwon) AS min_manwon, MAX(price_manwon) AS max_manwon "
        f"FROM {quote_ident(table)} "
        f"GROUP BY {quote_ident(group_by)} ORDER BY avg_manwon DESC"
    )
    try:
        safe = sanitize(sql, settings.max_rows)
        return duckdb_store.run_query(safe, settings.max_rows)
    except Exception as exc:
        return {"error": f"stats failed: {exc}"}


@mcp.tool()
def correlate(table_a: str, col_a: str, table_b: str, col_b: str) -> dict:
    """두 데이터셋에 걸친 두 숫자 컬럼 간 Pearson 상관을 구한다.

    두 테이블을 공유 키(obs_date 및/또는 region_code)로 조인해 corr(col_a, col_b)와
    조인된 표본 크기를 반환한다. 예: weather.avg_wind_ms와 air_quality.pm10을 correlate하면
    바람이 센 날에 공기가 더 깨끗한지 볼 수 있다.
    테이블명과 컬럼명은 사용 전에 라이브 스키마로 검증한다.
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

    # whitelist는 이 이름들이 존재한다는 것만 증명한다. 안에 '"'가 없다는 것은
    # 증명하지 않으므로, 보간 전에 반드시 quote_ident로 escape한다.
    on = " AND ".join(f"a.{quote_ident(k)} = b.{quote_ident(k)}" for k in join_keys)
    sql = (
        f"SELECT ROUND(corr(a.{quote_ident(col_a)}, b.{quote_ident(col_b)}), 4) "
        f"AS correlation, COUNT(*) AS n "
        f"FROM {quote_ident(table_a)} a JOIN {quote_ident(table_b)} b ON {on}"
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
def catalog_resource() -> str:
    """사람이 읽을 수 있는 데이터셋 카탈로그. MCP 리소스로 노출된다."""
    return catalog.catalog_text()


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
