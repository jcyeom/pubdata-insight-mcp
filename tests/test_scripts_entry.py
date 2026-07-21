"""Tests for the ingest console-script entrypoint (mock data, no network)."""
import pytest

from pubdata_mcp import scripts_entry
from pubdata_mcp.config import settings
from pubdata_mcp.store import list_tables, run_query
from pubdata_mcp.server.safe_sql import sanitize


@pytest.fixture()
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "duckdb_path", tmp_path / "test.duckdb")
    monkeypatch.setattr(settings, "data_go_kr_key", "")  # force mock path
    return settings.duckdb_path


def test_ingest_main_loads_table(temp_db, monkeypatch):
    monkeypatch.setattr(
        "sys.argv", ["pubdata-ingest", "apt_trade", "--region", "11680", "--ym", "202406"]
    )
    scripts_entry.ingest_main()

    assert "apt_trade" in list_tables()
    q = sanitize("SELECT COUNT(*) c FROM apt_trade", 10)
    assert run_query(q, 10)["rows"][0][0] == 2  # two mock complexes for 강남


def test_ingest_main_uses_defaults(temp_db, monkeypatch):
    monkeypatch.setattr("sys.argv", ["pubdata-ingest", "weather"])
    scripts_entry.ingest_main()
    assert "weather" in list_tables()


def test_ingest_main_rejects_unknown_dataset(temp_db, monkeypatch):
    monkeypatch.setattr("sys.argv", ["pubdata-ingest", "not_a_dataset"])
    with pytest.raises(SystemExit):  # argparse exits on an invalid choice
        scripts_entry.ingest_main()
