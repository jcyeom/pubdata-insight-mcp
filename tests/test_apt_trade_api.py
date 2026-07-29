"""apt_trade가 실제 data.go.kr을 호출하는 경로(_fetch_api)에 대한 테스트. mock 폴백에
가려져 평소엔 돌지 않는 코드다.

httpx.get을 monkeypatch로 미리 준비한 XML을 반환하도록 만들어, XML 파싱·resultCode
에러 게이트·필드 정규화·행 스킵을 네트워크나 API 키 없이 검증한다.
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
    """mock 폴백 대신 API 경로를 강제로 타게 한다."""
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
    assert r["price_manwon"] == 166556          # 콤마 제거, int로 변환
    assert r["deal_date"] == "2024-06-03"       # 월/일 zero-padding
    assert r["sigungu"] == "강남구"              # REGION_NAMES에서 해석
    assert r["area_m2"] == 84.9                  # float로 변환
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
