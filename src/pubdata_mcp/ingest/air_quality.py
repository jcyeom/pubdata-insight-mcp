"""대기질 일별 측정 — 지역/일 단위 PM10·PM2.5·O3 커넥터.

현재는 mock 전용(결정론적 일별 시계열)이며, weather 커넥터와 (obs_date,
region_code) 기준으로 정렬된다. PM10은 풍속과 반비례하도록 생성하여 correlate
툴이 실제 음의 상관관계를 보여주게 한다: 바람이 강한 날일수록 미세먼지가 낮다.
실제 에어코리아 API 연동은 문서화된 후속 과제이다.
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
        # weather 커넥터와 동일한 풍속 형태이므로 조인 시 상관관계가 나타난다.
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
