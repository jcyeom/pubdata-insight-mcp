"""기상청 일별 관측(ASOS) — 지역/일 단위 기온·강수·풍속 커넥터.

현재는 API 키 없이 크로스 도메인 상관분석 데모를 지원하기 위한 mock 전용
(결정론적 일별 시계열)이다. 실제 기상청 ASOS 연동은 문서화된 후속 과제이며,
커넥터는 air_quality 커넥터와 조인 키(obs_date, region_code)를 공유하여
두 데이터셋을 상관분석할 수 있게 한다.
"""
from __future__ import annotations

import math

from .base import Connector, Dataset

# apt_trade와 동일한 지역 코드를 재사용하여 데이터셋이 지역 기준으로 정렬되게 한다.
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

DAYS = 28  # weather/air 시계열이 조인 시 정렬되도록 고정한 윈도우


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
        # 풍속은 날마다 달라지며, air_quality가 동일한 형태를 참조한다.
        wind = round(2.5 + 1.5 * math.sin(d / 2.0 + 1), 2)
        # 특정 날에 결정론적으로 약한 비가 내리도록 함.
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
