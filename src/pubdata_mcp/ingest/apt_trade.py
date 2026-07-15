"""Connector for 국토교통부 아파트 매매 실거래가 (data.go.kr).

Endpoint: RTMSDataSvcAptTradeDev (XML). When no service key is configured the
connector yields deterministic mock rows so the pipeline runs end-to-end offline.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET

import httpx

from ..config import settings
from .base import Connector, Dataset

API_URL = (
    "http://apis.data.go.kr/1613000/RTMSDataSvcAptTradeDev/getRTMSDataSvcAptTradeDev"
)

# A handful of real Seoul district codes (LAWD_CD, first 5 digits of the 법정동 code).
REGION_NAMES = {
    "11680": ("서울특별시", "강남구"),
    "11650": ("서울특별시", "서초구"),
    "11440": ("서울특별시", "마포구"),
}

DATASET = Dataset(
    name="apt_trade",
    title="아파트 매매 실거래가",
    description="국토교통부 아파트 매매 실거래 신고 자료 (지역/월 단위).",
    columns={
        "deal_date": "거래일 (YYYY-MM-DD)",
        "region_code": "법정동 시군구 코드 (LAWD_CD, 5자리)",
        "sido": "시/도",
        "sigungu": "시/군/구",
        "dong": "법정동",
        "apt_name": "아파트 단지명",
        "area_m2": "전용면적 (제곱미터)",
        "floor": "층",
        "price_manwon": "거래금액 (만원)",
        "build_year": "건축연도",
    },
    partition_col="region_code",
)


def _text(node: ET.Element, tag: str, default: str = "") -> str:
    child = node.find(tag)
    return child.text.strip() if child is not None and child.text else default


class AptTradeConnector(Connector):
    dataset = DATASET

    def fetch(self, region_code: str = "11680", deal_ym: str = "202406", **_) -> list[dict]:
        if not settings.data_go_kr_key:
            return _mock_rows(region_code, deal_ym)
        return self._fetch_api(region_code, deal_ym)

    def _fetch_api(self, region_code: str, deal_ym: str) -> list[dict]:
        params = {
            "serviceKey": settings.data_go_kr_key,
            "LAWD_CD": region_code,
            "DEAL_YMD": deal_ym,
            "numOfRows": "1000",
            "pageNo": "1",
        }
        resp = httpx.get(API_URL, params=params, timeout=30.0)
        resp.raise_for_status()
        root = ET.fromstring(resp.text)

        header_code = _text(root, ".//resultCode", "")
        if header_code and header_code not in ("00", "000"):
            msg = _text(root, ".//resultMsg", "unknown error")
            raise RuntimeError(f"data.go.kr error {header_code}: {msg}")

        sido, sigungu = REGION_NAMES.get(region_code, ("", ""))
        rows: list[dict] = []
        for item in root.findall(".//item"):
            amount = _text(item, "dealAmount").replace(",", "")
            year = _text(item, "dealYear")
            month = _text(item, "dealMonth").zfill(2)
            day = _text(item, "dealDay").zfill(2)
            if not (amount and year):
                continue
            rows.append(
                {
                    "deal_date": f"{year}-{month}-{day}",
                    "region_code": region_code,
                    "sido": sido,
                    "sigungu": sigungu,
                    "dong": _text(item, "umdNm"),
                    "apt_name": _text(item, "aptNm"),
                    "area_m2": float(_text(item, "excluUseAr", "0") or 0),
                    "floor": int(_text(item, "floor", "0") or 0),
                    "price_manwon": int(amount),
                    "build_year": int(_text(item, "buildYear", "0") or 0),
                }
            )
        return rows


def _mock_rows(region_code: str, deal_ym: str) -> list[dict]:
    """Deterministic sample data so the demo works without an API key."""
    sido, sigungu = REGION_NAMES.get(region_code, ("서울특별시", "강남구"))
    year, month = deal_ym[:4], deal_ym[4:6]
    # Per-region price multiplier so cross-region comparisons are meaningful in demos.
    region_factor = {"11680": 1.35, "11650": 1.25, "11440": 0.85}.get(region_code, 1.0)
    # Complexes vary by region so each district shows distinct 단지.
    complexes_by_region = {
        "11680": [("래미안대치팰리스", "대치동", 84.9, 12, 2015),
                  ("은마아파트", "대치동", 76.8, 5, 1979)],
        "11650": [("아크로리버파크", "반포동", 59.9, 20, 2016),
                  ("반포자이", "반포동", 84.9, 15, 2009)],
        "11440": [("마포래미안푸르지오", "아현동", 114.7, 8, 2014),
                  ("공덕자이", "공덕동", 59.9, 10, 2015)],
    }
    complexes = complexes_by_region.get(region_code, complexes_by_region["11680"])
    rows: list[dict] = []
    for i, (apt, dong, area, floor, built) in enumerate(complexes):
        # Deterministic price: area * per-m2 base * region factor + small variation.
        price = int((area * 1500 + i * 3000 + int(month) * 100) * region_factor)
        day = 3 + i * 5
        rows.append(
            {
                "deal_date": f"{year}-{month}-{day:02d}",
                "region_code": region_code,
                "sido": sido,
                "sigungu": sigungu,
                "dong": dong,
                "apt_name": apt,
                "area_m2": area,
                "floor": floor,
                "price_manwon": price,
                "build_year": built,
            }
        )
    return rows
