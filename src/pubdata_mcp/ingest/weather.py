"""Connector for 기상청 일별 관측(ASOS) — 지역/일 단위 기온·강수·풍속.

Mock-only for now (deterministic daily series) to power the cross-domain
correlation demo without an API key. Real KMA ASOS wiring is a documented
follow-up; the connector shares join keys (obs_date, region_code) with the
air_quality connector so the two can be correlated.
"""
from __future__ import annotations

import math

from .base import Connector, Dataset

# Reuse the same region codes as apt_trade so datasets align by region.
REGION_NAMES = {
    "11680": ("서울특별시", "강남구"),
    "11650": ("서울특별시", "서초구"),
    "11440": ("서울특별시", "마포구"),
}

DATASET = Dataset(
    name="weather",
    title="일별 기상 관측",
    description="지역/일 단위 평균기온·강수량·평균풍속 (기상청 ASOS 기반).",
    columns={
        "obs_date": "관측일 (YYYY-MM-DD)",
        "region_code": "지역 코드 (5자리)",
        "sido": "시/도",
        "sigungu": "시/군/구",
        "avg_temp_c": "일 평균기온 (섭씨)",
        "precip_mm": "일 강수량 (mm)",
        "avg_wind_ms": "일 평균풍속 (m/s)",
    },
    partition_col="region_code",
)

DAYS = 28  # fixed window so weather/air series align for joins


class WeatherConnector(Connector):
    dataset = DATASET

    def fetch(self, region_code: str = "11680", deal_ym: str = "202406", **_) -> list[dict]:
        return _mock_series(region_code, deal_ym)


def _mock_series(region_code: str, ym: str) -> list[dict]:
    sido, sigungu = REGION_NAMES.get(region_code, ("서울특별시", "강남구"))
    year, month = ym[:4], ym[4:6]
    rows: list[dict] = []
    for d in range(1, DAYS + 1):
        temp = round(26 + 5 * math.sin(d / 3.0), 1)
        # Wind varies day to day; air_quality references this same shape.
        wind = round(2.5 + 1.5 * math.sin(d / 2.0 + 1), 2)
        # Deterministic light rain on some days.
        precip = round(max(0.0, 8 * math.sin(d / 4.0) - 3), 1)
        rows.append(
            {
                "obs_date": f"{year}-{month}-{d:02d}",
                "region_code": region_code,
                "sido": sido,
                "sigungu": sigungu,
                "avg_temp_c": temp,
                "precip_mm": precip,
                "avg_wind_ms": wind,
            }
        )
    return rows
