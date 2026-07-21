"""Tests for apt_trade's real data.go.kr path (_fetch_api), which the mock fallback hides.

httpx.get is monkeypatched to return canned XML, so XML parsing, the resultCode error
gate, field normalization, and row skipping are verified without a network or API key.
"""
from types import SimpleNamespace

import pytest

from pubdata_mcp.config import settings
from pubdata_mcp.ingest.apt_trade import AptTradeConnector


def _xml(items: str, result_code: str = "000") -> str:
    return (
        '<response><header>'
        f'<resultCode>{result_code}</resultCode><resultMsg>OK</resultMsg>'
        f'</header><body><items>{items}</items></body></response>'
    )


@pytest.fixture()
def api_key(monkeypatch):
    """Force the API path instead of the mock fallback."""
    monkeypatch.setattr(settings, "data_go_kr_key", "test-key")


def _patch_get(monkeypatch, xml: str):
    def fake_get(url, params=None, timeout=None):
        return SimpleNamespace(text=xml, raise_for_status=lambda: None)
    monkeypatch.setattr("pubdata_mcp.ingest.apt_trade.httpx.get", fake_get)


def test_fetch_api_parses_and_normalizes_row(api_key, monkeypatch):
    item = (
        "<item>"
        "<dealAmount>166,556</dealAmount><dealYear>2024</dealYear>"
        "<dealMonth>6</dealMonth><dealDay>3</dealDay>"
        "<umdNm>대치동</umdNm><aptNm>래미안대치팰리스</aptNm>"
        "<excluUseAr>84.9</excluUseAr><floor>12</floor><buildYear>2015</buildYear>"
        "</item>"
    )
    _patch_get(monkeypatch, _xml(item))
    rows = AptTradeConnector().fetch(region_code="11680", deal_ym="202406")
    assert len(rows) == 1
    r = rows[0]
    assert r["price_manwon"] == 166556          # comma stripped, int
    assert r["deal_date"] == "2024-06-03"       # month/day zero-padded
    assert r["sigungu"] == "강남구"              # resolved from REGION_NAMES
    assert r["area_m2"] == 84.9                  # float
    assert r["floor"] == 12 and r["build_year"] == 2015


def test_fetch_api_raises_on_error_result_code(api_key, monkeypatch):
    _patch_get(monkeypatch, _xml("", result_code="22"))
    with pytest.raises(RuntimeError) as exc:
        AptTradeConnector().fetch(region_code="11680", deal_ym="202406")
    assert "22" in str(exc.value)


def test_fetch_api_skips_rows_missing_amount_or_year(api_key, monkeypatch):
    items = (
        "<item><dealAmount></dealAmount><dealYear>2024</dealYear></item>"
        "<item><dealAmount>90,000</dealAmount><dealYear></dealYear></item>"
        "<item><dealAmount>50,000</dealAmount><dealYear>2024</dealYear>"
        "<dealMonth>6</dealMonth><dealDay>1</dealDay></item>"
    )
    _patch_get(monkeypatch, _xml(items))
    rows = AptTradeConnector().fetch(region_code="11680", deal_ym="202406")
    assert len(rows) == 1
    assert rows[0]["price_manwon"] == 50000


def test_fetch_api_unknown_region_gets_blank_names(api_key, monkeypatch):
    item = (
        "<item><dealAmount>10,000</dealAmount><dealYear>2024</dealYear>"
        "<dealMonth>6</dealMonth><dealDay>1</dealDay></item>"
    )
    _patch_get(monkeypatch, _xml(item))
    rows = AptTradeConnector().fetch(region_code="99999", deal_ym="202406")
    assert rows[0]["sido"] == "" and rows[0]["sigungu"] == ""
