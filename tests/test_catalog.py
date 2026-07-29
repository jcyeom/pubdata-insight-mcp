"""공유 카탈로그 로직(catalog.py)에 대한 단위 테스트.

docs/frontend-design.md의 설계 케이스 C1-C5를 다룬다. 네트워크·LLM 없음: 격리된
임시 DuckDB에 시딩한 결정론적 mock 커넥터를 사용한다.
"""
import pytest

from pubdata_mcp import catalog
from pubdata_mcp.config import settings
from pubdata_mcp.ingest import CONNECTORS
from pubdata_mcp.store import duckdb_store, load_rows


@pytest.fixture()
def temp_db(tmp_path, monkeypatch):
    """격리된 DuckDB. 빈 파일을 미리 만들어 두어 테이블이 하나도 적재되기 전에도
    read-only open이 성공하도록 한다 (막 시딩되어 아직 비어 있는 마트를 흉내)."""
    monkeypatch.setattr(settings, "duckdb_path", tmp_path / "test.duckdb")
    monkeypatch.setattr(settings, "data_go_kr_key", "")  # mock 경로 강제
    with duckdb_store.connect():  # 쓰기 커넥션이 파일을 생성한다
        pass
    return settings.duckdb_path


def _seed(name: str) -> None:
    conn = CONNECTORS[name]
    load_rows(conn.dataset, conn.fetch(region_code="11680", deal_ym="202406"))


# --- C1 ---
def test_list_datasets_empty_mart_all_unloaded(temp_db):
    out = catalog.list_datasets()
    assert {d["name"] for d in out} == {"apt_trade", "weather", "air_quality"}
    assert all(d["loaded"] is False for d in out)


# --- C1b: DB 파일이 아예 생성된 적 없는 경우(ingest 전의 신규 배포)에도 예외가 나면 안 됨 ---
def test_list_datasets_missing_db_file_degrades_gracefully(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "duckdb_path", tmp_path / "never_created.duckdb")
    monkeypatch.setattr(settings, "data_go_kr_key", "")
    out = catalog.list_datasets()  # 존재하지 않는 DB를 read-only로 열면 500이 났을 것
    assert {d["name"] for d in out} == {"apt_trade", "weather", "air_quality"}
    assert all(d["loaded"] is False for d in out)
    # describe_schema도 예외가 아니라 구조화된 에러로 degrade한다.
    assert "error" in catalog.describe_schema("apt_trade")


# --- C2 ---
def test_list_datasets_reflects_loaded_flag(temp_db):
    _seed("apt_trade")
    by_name = {d["name"]: d for d in catalog.list_datasets()}
    assert by_name["apt_trade"]["loaded"] is True
    assert by_name["weather"]["loaded"] is False
    assert by_name["air_quality"]["loaded"] is False


# --- C3 ---
def test_describe_schema_has_columns_and_descriptions(temp_db):
    _seed("apt_trade")
    res = catalog.describe_schema("apt_trade")
    assert res["table"] == "apt_trade"
    names = {c["name"] for c in res["columns"]}
    assert "price_manwon" in names
    # 모든 컬럼은 커넥터에서 온 (비어 있을 수도 있는) description 문자열을 갖는다.
    price = next(c for c in res["columns"] if c["name"] == "price_manwon")
    assert price["description"]  # 문서화된 컬럼은 비어 있지 않아야 함


# --- C4 ---
def test_describe_schema_unknown_table_returns_error(temp_db):
    res = catalog.describe_schema("does_not_exist")
    assert "error" in res
    assert "list_datasets" in res["error"]


# --- C5 ---
def test_catalog_text_lists_all_datasets(temp_db):
    text = catalog.catalog_text()
    assert text.startswith("# pubdata catalog")
    for name in ("apt_trade", "weather", "air_quality"):
        assert f"## {name}" in text
