"""Unit tests for the shared catalog logic (catalog.py).

Covers design cases C1-C5 in docs/frontend-design.md. No network / no LLM: uses
the deterministic mock connectors seeded into an isolated temp DuckDB.
"""
import pytest

from pubdata_mcp import catalog
from pubdata_mcp.config import settings
from pubdata_mcp.ingest import CONNECTORS
from pubdata_mcp.store import duckdb_store, load_rows


@pytest.fixture()
def temp_db(tmp_path, monkeypatch):
    """Isolated DuckDB. Create the empty file so read-only opens succeed even
    before any table is loaded (mirrors a freshly-seeded, still-empty mart)."""
    monkeypatch.setattr(settings, "duckdb_path", tmp_path / "test.duckdb")
    monkeypatch.setattr(settings, "data_go_kr_key", "")  # force mock path
    with duckdb_store.connect():  # write connection creates the file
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


# --- C1b: DB file never created (fresh deploy before ingest) must not raise ---
def test_list_datasets_missing_db_file_degrades_gracefully(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "duckdb_path", tmp_path / "never_created.duckdb")
    monkeypatch.setattr(settings, "data_go_kr_key", "")
    out = catalog.list_datasets()  # would 500 if it opened a missing DB read-only
    assert {d["name"] for d in out} == {"apt_trade", "weather", "air_quality"}
    assert all(d["loaded"] is False for d in out)
    # describe_schema also degrades to a structured error, not an exception.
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
    # Every column carries a (possibly empty) description string from the connector.
    price = next(c for c in res["columns"] if c["name"] == "price_manwon")
    assert price["description"]  # non-empty for documented columns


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
