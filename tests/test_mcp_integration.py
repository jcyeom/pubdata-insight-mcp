"""실제 stdio를 통한 MCP 서버 end-to-end 테스트 (서버 subprocess를 직접 띄운다).

server/app.py의 얇은 FastMCP 표면 — 툴 등록, 이름이 바뀐 catalog 리소스, 그리고
툴들이 catalog.py에서 벗어나지 않고 위임하는지 — 을 지킨다. 서버가 별도 프로세스로
돌기 때문에, 시딩된 마트는 monkeypatch 대신 PUBDATA_DUCKDB_PATH 환경변수로 공유한다.

`integration`(느림)으로 마킹되어 있음: `-m 'not integration'`으로 제외 가능.
"""
import os
import sys

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from pubdata_mcp import catalog
from pubdata_mcp.config import settings
from pubdata_mcp.ingest import AptTradeConnector
from pubdata_mcp.store import load_rows

pytestmark = pytest.mark.integration


@pytest.fixture()
def seeded_server_env(tmp_path, monkeypatch):
    """임시 마트를 시딩하고, 서버 subprocess가 그것을 가리키도록 하는 env를 반환한다."""
    db = tmp_path / "mart.duckdb"
    monkeypatch.setattr(settings, "duckdb_path", db)
    monkeypatch.setattr(settings, "data_go_kr_key", "")
    conn = AptTradeConnector()
    load_rows(conn.dataset, conn.fetch(region_code="11680", deal_ym="202406"))

    env = os.environ.copy()
    env["PUBDATA_DUCKDB_PATH"] = str(db)
    env["PYTHONPATH"] = "src"
    return env


async def _session(env):
    server = StdioServerParameters(
        command=sys.executable, args=["-m", "pubdata_mcp.server.app"], env=env
    )
    return stdio_client(server)


@pytest.mark.asyncio
async def test_server_exposes_expected_tools(seeded_server_env):
    async with await _session(seeded_server_env) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            names = {t.name for t in (await s.list_tools()).tools}
    assert names == {"list_datasets", "describe_schema", "query_sql",
                     "price_stats", "correlate"}


@pytest.mark.asyncio
async def test_server_registers_catalog_resource(seeded_server_env):
    """리소스 함수 이름이 catalog -> catalog_resource로 바뀌었어도 등록은 그대로 되어야 한다."""
    async with await _session(seeded_server_env) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            resources = (await s.list_resources()).resources
            uris = {str(x.uri) for x in resources}
            assert "pubdata://catalog" in uris
            body = (await s.read_resource("pubdata://catalog")).contents[0].text
    assert "apt_trade" in body


@pytest.mark.asyncio
async def test_list_datasets_tool_delegates_to_catalog_module(seeded_server_env):
    """이 툴은 얇은 래퍼일 뿐이므로, 반환 payload가 catalog.list_datasets()와 일치해야 한다."""
    import json

    async with await _session(seeded_server_env) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            content = (await s.call_tool("list_datasets", {})).content
    # FastMCP는 list 반환값을 원소별로 하나씩의 content item으로 직렬화한다.
    tool_names = {json.loads(item.text)["name"] for item in content}
    assert tool_names == {d["name"] for d in catalog.list_datasets()}


@pytest.mark.asyncio
async def test_query_sql_tool_rejects_file_access(seeded_server_env):
    """P0-1 가드는 in-process뿐 아니라 실제 MCP 경계를 넘어서도 유지되어야 한다."""
    async with await _session(seeded_server_env) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            out = (await s.call_tool(
                "query_sql",
                {"sql": "SELECT * FROM read_csv_auto('/etc/passwd')"},
            )).content[0].text
    assert "rejected" in out
