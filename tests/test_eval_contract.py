"""Contract tests binding the eval golden values to the mock data (no LLM).

`eval/cases.py` hard-codes expected numbers (e.g. 강남 평균 166556, 풍속·PM10 상관 -0.95)
that are actually derived from the deterministic mock connectors. The eval itself needs
Ollama, so a change to a mock price formula or a shared seed would break eval silently and
only surface in a full agent run. These tests recompute the values the same way the agent's
tools do and assert they still satisfy each case's `expect_values`, so drift fails fast and
offline. They read the expectations straight from CASES to avoid a second source of truth.
"""
import pytest

from pubdata_mcp import catalog
from pubdata_mcp.config import settings
from pubdata_mcp.eval.cases import CASES
from pubdata_mcp.eval.run import _norm
from pubdata_mcp.ingest import CONNECTORS
from pubdata_mcp.server.app import correlate, price_stats
from pubdata_mcp.store import load_rows

CASE_BY_ID = {c["id"]: c for c in CASES}


@pytest.fixture()
def seeded_db(tmp_path, monkeypatch):
    """Seed every connector across the three demo regions, exactly like eval's _seed."""
    monkeypatch.setattr(settings, "duckdb_path", tmp_path / "test.duckdb")
    monkeypatch.setattr(settings, "data_go_kr_key", "")
    for conn in CONNECTORS.values():
        for region in ("11680", "11650", "11440"):
            load_rows(conn.dataset, conn.fetch(region_code=region, deal_ym="202406"))
    return settings.duckdb_path


def _avg_manwon(rows: list, sigungu: str) -> int:
    for grp, _trades, avg, *_ in rows:
        if grp == sigungu:
            return int(avg)
    raise AssertionError(f"{sigungu} not in price_stats result")


def test_gangnam_average_satisfies_eval_case(seeded_db):
    """강남 평균이 avg_gangnam 케이스의 기대값과 일치."""
    expected = CASE_BY_ID["avg_gangnam"]["expect_values"]
    stats = price_stats(table="apt_trade", group_by="sigungu")
    gangnam = str(_avg_manwon(stats["rows"], "강남구"))
    assert all(_norm(v) in _norm(gangnam) for v in expected)


def test_mapo_average_satisfies_compare_case(seeded_db):
    """강남/마포 비교 케이스의 두 기대값이 각각 실제 평균으로 재현된다."""
    expected = CASE_BY_ID["compare_gangnam_mapo"]["expect_values"]
    stats = price_stats(table="apt_trade", group_by="sigungu")
    produced = {str(_avg_manwon(stats["rows"], s)) for s in ("강남구", "마포구")}
    for v in expected:
        assert any(_norm(v) in _norm(p) for p in produced), f"{v} not reproduced"


def test_wind_pm10_correlation_satisfies_eval_case(seeded_db):
    """풍속·PM10 상관계수가 wind_pm10_correlation 케이스의 기대값을 만족."""
    expected = CASE_BY_ID["wind_pm10_correlation"]["expect_values"]
    res = correlate("weather", "avg_wind_ms", "air_quality", "pm10")
    produced = str(res["correlation"])
    assert all(_norm(v) in _norm(produced) for v in expected), f"got {produced}"


def test_list_datasets_case_value_present_in_catalog(seeded_db):
    """list_datasets 케이스의 기대 문자열이 실제 데이터셋 타이틀에 존재."""
    expected = CASE_BY_ID["list_datasets"]["expect_values"]
    titles = " ".join(d["title"] for d in catalog.list_datasets())
    assert all(v in titles for v in expected)
