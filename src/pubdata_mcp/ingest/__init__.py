"""Public-data connectors."""
from .air_quality import AirQualityConnector
from .apt_trade import AptTradeConnector
from .base import Connector, Dataset
from .weather import WeatherConnector

# Registry of available connectors keyed by dataset name.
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
