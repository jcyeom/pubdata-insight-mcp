"""MCP 서버 툴과 웹 HTTP 엔드포인트가 공유하는 카탈로그 로직.

데이터셋 discovery / schema / catalog-text 로직은 원래 ``server/app.py``의
FastMCP 데코레이터 툴 안에 있었다. 웹 API가 MCP subprocess를 거치지 않고도
재사용할 수 있도록 여기 순수 함수로 추출했다.
"""
from __future__ import annotations

from .ingest import CONNECTORS
from .store import duckdb_store


def list_datasets() -> list[dict]:
    """마트에서 사용 가능한 데이터셋을 title/description과 함께 나열한다."""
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
    """호출자가 SQL을 작성할 수 있도록 테이블의 컬럼명과 타입을 반환한다."""
    if table not in duckdb_store.list_tables():
        return {"error": f"table '{table}' not found. Call list_datasets first."}
    connector = CONNECTORS.get(table)
    col_docs = connector.dataset.columns if connector else {}
    schema = duckdb_store.table_schema(table)
    for col in schema:
        col["description"] = col_docs.get(col["name"], "")
    return {"table": table, "columns": schema}


def catalog_text() -> str:
    """사람이 읽을 수 있는 형태의 데이터셋 카탈로그."""
    lines = ["# pubdata catalog", ""]
    for connector in CONNECTORS.values():
        ds = connector.dataset
        lines.append(f"## {ds.name} — {ds.title}")
        lines.append(ds.description)
        for col, desc in ds.columns.items():
            lines.append(f"- {col}: {desc}")
        lines.append("")
    return "\n".join(lines)
