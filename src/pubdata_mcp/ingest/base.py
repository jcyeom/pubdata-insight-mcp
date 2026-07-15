"""Connector interface shared by every public-data source."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class Dataset:
    """Metadata describing one table in the data mart."""

    name: str  # DuckDB table name
    title: str  # human-facing title
    description: str
    columns: dict[str, str] = field(default_factory=dict)  # column -> description
    partition_col: str | None = None  # column used for idempotent incremental loads


class Connector(ABC):
    """Fetches rows from a public-data source and normalizes them to a flat schema."""

    dataset: Dataset

    @abstractmethod
    def fetch(self, **params) -> list[dict]:
        """Return a list of normalized row dicts matching ``dataset.columns``."""
        raise NotImplementedError
