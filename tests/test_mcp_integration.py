"""End-to-end MCP server tests over real stdio (spawns the server subprocess).

Guards the thin FastMCP surface in server/app.py — tool registration, the renamed
catalog resource, and that the tools delegate to catalog.py rather than drifting from
it. The server runs in its own process, so the seeded mart is shared via the
PUBDATA_DUCKDB_PATH env var instead of monkeypatch.

Marked `integration` (slow): deselect with `-m 'not integration'`.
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
    """Seed a temp mart and return the env that points the server subprocess at it."""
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
    """The resource fn was renamed catalog -> catalog_resource; it must still register."""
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
    """The tool is a thin wrapper; its payload must match catalog.list_datasets()."""
    import json

    async with await _session(seeded_server_env) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            content = (await s.call_tool("list_datasets", {})).content
    # FastMCP serializes a list return as one content item per element.
    tool_names = {json.loads(item.text)["name"] for item in content}
    assert tool_names == {d["name"] for d in catalog.list_datasets()}


@pytest.mark.asyncio
async def test_query_sql_tool_rejects_file_access(seeded_server_env):
    """The P0-1 guard holds over the real MCP boundary, not just in-process."""
    async with await _session(seeded_server_env) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            out = (await s.call_tool(
                "query_sql",
                {"sql": "SELECT * FROM read_csv_auto('/etc/passwd')"},
            )).content[0].text
    assert "rejected" in out
