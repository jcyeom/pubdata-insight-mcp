"""Tests for the MCP server tools' input validation (no LLM, no subprocess)."""
import pytest

from pubdata_mcp.config import settings
from pubdata_mcp.ingest import AptTradeConnector
from pubdata_mcp.server.app import correlate, price_stats, query_sql
from pubdata_mcp.store import load_rows


@pytest.fixture()
def seeded_db(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "duckdb_path", tmp_path / "test.duckdb")
    monkeypatch.setattr(settings, "data_go_kr_key", "")
    conn = AptTradeConnector()
    load_rows(conn.dataset, conn.fetch(region_code="11680", deal_ym="202406"))
    return settings.duckdb_path


def test_price_stats_returns_stats_for_seeded_table(seeded_db):
    res = price_stats(table="apt_trade", group_by="sigungu")
    assert "error" not in res
    assert res["rows"][0][0] == "강남구"


def test_price_stats_rejects_unknown_table(seeded_db):
    res = price_stats(table="no_such_table", group_by="sigungu")
    assert "error" in res
    assert "no_such_table" in res["error"]


def test_price_stats_rejects_injected_table(seeded_db):
    """A quoted payload must be refused by the whitelist, not reach the SQL binder."""
    res = price_stats(table='apt_trade" WHERE 1=0--', group_by="sigungu")
    assert "error" in res
    # A binder/parser error means the payload was executed rather than rejected.
    assert "not found" in res["error"], f"payload reached DuckDB: {res['error']}"


def test_price_stats_rejects_unknown_group_by(seeded_db):
    res = price_stats(table="apt_trade", group_by="district")
    assert "error" in res


def test_query_sql_rejects_file_access(seeded_db):
    res = query_sql("SELECT * FROM read_csv_auto('/etc/passwd')")
    assert "error" in res
    assert "rejected" in res["error"]


def test_correlate_reports_missing_table(seeded_db):
    res = correlate("no_such", "x", "apt_trade", "price_manwon")
    assert "error" in res
    assert "no_such" in res["error"]


def test_correlate_reports_missing_column(seeded_db):
    res = correlate("apt_trade", "not_a_col", "apt_trade", "price_manwon")
    assert "error" in res
    assert "not_a_col" in res["error"]


def test_correlate_reports_no_shared_join_key(seeded_db, monkeypatch):
    """apt_trade shares region_code but not obs_date; a table with neither can't join."""
    from pubdata_mcp.store import duckdb_store

    with duckdb_store.connect() as conn:
        conn.execute('CREATE TABLE loner ("v" DOUBLE)')
        conn.execute('INSERT INTO loner VALUES (1.0)')
    res = correlate("apt_trade", "price_manwon", "loner", "v")
    assert "error" in res
    assert "join key" in res["error"]
