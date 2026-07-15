"""Connector for 대기질 일별 측정 — 지역/일 단위 PM10·PM2.5·O3.

Mock-only for now (deterministic daily series), aligned by (obs_date,
region_code) with the weather connector. PM10 is generated as inversely related
to wind so the correlate tool surfaces a real negative correlation: 바람이 강한
날일수록 미세먼지가 낮다. Real 에어코리아 API wiring is a documented follow-up.
"""
from __future__ import annotations

import math

from .base import Connector, Dataset

REGION_NAMES = {
    "11680": ("서울특별시", "강남구"),
    "11650": ("서울특별시", "서초구"),
    "11440": ("서울특별시", "마포구"),
}

DATASET = Dataset(
    name="air_quality",
    title="일별 대기질 측정",
    description="지역/일 단위 미세먼지(PM10)·초미세먼지(PM2.5)·오존(O3).",
    columns={
        "obs_date": "측정일 (YYYY-MM-DD)",
        "region_code": "지역 코드 (5자리)",
        "sido": "시/도",
        "sigungu": "시/군/구",
        "pm10": "미세먼지 PM10 (㎍/㎥)",
        "pm25": "초미세먼지 PM2.5 (㎍/㎥)",
        "o3": "오존 O3 (ppm)",
    },
    partition_col="region_code",
)

DAYS = 28


class AirQualityConnector(Connector):
    dataset = DATASET

    def fetch(self, region_code: str = "11680", deal_ym: str = "202406", **_) -> list[dict]:
        return _mock_series(region_code, deal_ym)


def _mock_series(region_code: str, ym: str) -> list[dict]:
    sido, sigungu = REGION_NAMES.get(region_code, ("서울특별시", "강남구"))
    year, month = ym[:4], ym[4:6]
    rows: list[dict] = []
    for d in range(1, DAYS + 1):
        # Same wind shape as the weather connector, so the join correlates.
        wind = 2.5 + 1.5 * math.sin(d / 2.0 + 1)
        pm10 = round(max(5.0, 70 - 12 * wind + 6 * math.sin(d / 5.0)), 1)
        pm25 = round(pm10 * 0.6, 1)
        o3 = round(0.02 + 0.01 * math.sin(d / 3.0 + 2), 4)
        rows.append(
            {
                "obs_date": f"{year}-{month}-{d:02d}",
                "region_code": region_code,
                "sido": sido,
                "sigungu": sigungu,
                "pm10": pm10,
                "pm25": pm25,
                "o3": o3,
            }
        )
    return rows
