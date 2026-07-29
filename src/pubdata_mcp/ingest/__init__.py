"""공공데이터 커넥터 모음."""
from .air_quality import AirQualityConnector
from .apt_trade import AptTradeConnector
from .base import Connector, Dataset
from .weather import WeatherConnector

# 사용 가능한 커넥터 레지스트리 (데이터셋 이름 → 커넥터).
CONNECTORS: dict[str, Connector] = {
    AptTradeConnector.dataset.name: AptTradeConnector(),
    WeatherConnector.dataset.name: WeatherConnector(),
    AirQualityConnector.dataset.name: AirQualityConnector(),
}

__all__ = [
    "Connector",
    "Dataset",
    "CONNECTORS",
    "AptTradeConnector",
    "WeatherConnector",
    "AirQualityConnector",
]
