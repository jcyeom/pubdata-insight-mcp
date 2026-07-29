"""MCP 서버 툴의 입력 검증에 대한 테스트 (LLM 없음, subprocess 없음)."""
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
    """따옴표가 섞인 payload는 화이트리스트에서 거부되어야 하며, SQL 바인더까지 가면 안 된다."""
    res = price_stats(table='apt_trade" WHERE 1=0--', group_by="sigungu")
    assert "error" in res
    # 바인더/파서 에러가 났다는 것은 payload가 거부되지 않고 실행되었다는 뜻이다.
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
    """apt_trade는 region_code는 공유하지만 obs_date는 아니다; 둘 다 없는 테이블은 조인할 수 없다."""
    from pubdata_mcp.store import duckdb_store

    with duckdb_store.connect() as conn:
        conn.execute('CREATE TABLE loner ("v" DOUBLE)')
        conn.execute('INSERT INTO loner VALUES (1.0)')
    res = correlate("apt_trade", "price_manwon", "loner", "v")
    assert "error" in res
    assert "join key" in res["error"]
