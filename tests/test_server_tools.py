"""MCP 서버 툴의 입력 검증에 대한 테스트 (LLM 없음, subprocess 없음)."""
import pytest

from pubdata_mcp.config import settings
from pubdata_mcp.ingest import AptTradeConnector
from pubdata_mcp.server.app import correlate, price_stats, query_sql
from pubdata_mcp.sql_ident import quote_ident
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


def test_price_stats_quotes_a_table_name_containing_a_quote(seeded_db):
    """보안 회귀 테스트: whitelist는 이름의 존재만 증명한다 — quote 부재는 아니다.

    이름을 f-string으로 감싸기만 하면 이름 안의 '"'가 인용을 닫아버린다.
    아래 payload의 ', (SELECT 42) AS "b' 부분이 두 번째 FROM 항목으로 파싱돼
    'Table with name a does not exist'로 터졌다 — 식별자 밖으로 탈출한 것이다.
    """
    from pubdata_mcp.store import duckdb_store

    evil = 'a" , (SELECT 42) AS "b'
    with duckdb_store.connect() as conn:
        conn.execute(
            f"CREATE TABLE {quote_ident(evil)} (sigungu VARCHAR, price_manwon BIGINT)"
        )
        conn.execute(f"INSERT INTO {quote_ident(evil)} VALUES ('강남구', 100)")

    res = price_stats(table=evil, group_by="sigungu")
    assert "error" not in res, res
    assert res["rows"][0][0] == "강남구"


def test_correlate_quotes_a_column_name_containing_a_quote(seeded_db):
    """컬럼명도 같은 경로다: table_schema()가 준 이름이 그대로 SQL에 보간된다."""
    from pubdata_mcp.store import duckdb_store

    evil_col = 'v" , 1 AS "z'
    with duckdb_store.connect() as conn:
        conn.execute(
            f'CREATE TABLE q1 ("region_code" VARCHAR, {quote_ident(evil_col)} DOUBLE)'
        )
        conn.execute("INSERT INTO q1 VALUES ('11680', 1.0)")

    res = correlate("q1", evil_col, "apt_trade", "price_manwon")
    assert "error" not in res, res
