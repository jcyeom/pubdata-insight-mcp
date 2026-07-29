"""모든 공공데이터 소스가 공유하는 커넥터 인터페이스."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class Dataset:
    """데이터마트 내 테이블 하나를 기술하는 메타데이터."""

    name: str  # DuckDB 테이블명
    title: str  # 사용자에게 보여줄 제목
    description: str
    columns: dict[str, str] = field(default_factory=dict)  # 컬럼 -> 설명
    partition_col: str | None = None  # idempotent 증분 적재에 사용되는 컬럼


class Connector(ABC):
    """공공데이터 소스에서 행을 가져와 flat 스키마로 정규화한다."""

    dataset: Dataset

    @abstractmethod
    def fetch(self, **params) -> list[dict]:
        """``dataset.columns``에 맞는 정규화된 행 dict 리스트를 반환한다."""
        raise NotImplementedError
