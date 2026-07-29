"""나머지 앱 코드가 코딩 대상으로 삼는 스토리지 계약.

이 계층 위의 모든 것 — ``catalog``, ``server/app.py``의 MCP 툴, ingest
진입점 — 은 정확히 이 네 개의 callable을 통해서만 데이터마트에 접근하며
``duckdb``를 직접 import하지 않는다. 이 모듈은 그 접합부에 이름을 붙여,
두 번째 백엔드(MotherDuck, Postgres 등)를 호출자를 건드리지 않고 갈아
끼울 수 있게 한다.

의도적으로 *빠진* 것에 주목하라: ``duckdb_store.connect()``. 이것은
살아있는 DuckDB 커넥션을 반환하므로 계약의 일부가 아니라 구현 세부사항이다.
테스트만 이를 사용하며(마트 파일을 만들거나 행을 직접 시드하기 위해),
프로덕션 호출자는 쓰지 않는다. 따라서 새 백엔드는 커넥션 객체를 전혀
노출하지 않아도 된다.

이 Protocol은 *모듈*로도 충족되도록 작성되었으며, 이는 스토어가 오늘날
실제로 사용되는 방식(``from ..store import duckdb_store``)과 일치한다.
클래스 인스턴스도 마찬가지로 이를 충족한다. ``tests/test_store_interface.py``
가 이 일치를 강제한다.
"""
from __future__ import annotations

from typing import Any, Protocol, TypedDict, runtime_checkable

from ..ingest.base import Dataset


class ColumnInfo(TypedDict):
    """:meth:`Store.table_schema`가 보고하는 컬럼 하나."""

    name: str
    type: str  # 백엔드 고유 타입 이름, 예: "BIGINT"


class QueryResult(TypedDict):
    """:meth:`Store.run_query`가 반환하는 형태.

    이는 MCP ``query_sql`` 툴이 에이전트에 건네는 JSON이자, ``/api/ask``를
    거쳐 프론트엔드까지 도달하는 값이기도 하다 — 따라서 필드 이름은 내부
    세부사항이 아니라 공개 계약이다. ``truncated``는 호출자에게 행 개수
    상한에 걸려 더 많은 행이 존재함을 알려준다.
    """

    columns: list[str]
    rows: list[list[Any]]
    row_count: int
    truncated: bool


@runtime_checkable
class Store(Protocol):
    """데이터마트에 대한 읽기/쓰기 접근."""

    def load_rows(self, dataset: Dataset, rows: list[dict]) -> int:
        """``rows``를 ``dataset.name``에 idempotent하게 적재하고 기록된 행 수를 반환한다.

        재실행해도 안전해야 한다. ``dataset.partition_col``이 설정된 경우
        ``rows``에 존재하는 파티션만 교체되므로, 한 지역을 ingest해도 다른
        지역은 그대로 남는다. 설정하지 않으면 테이블 전체가 교체된다. 테이블이
        없으면 새로 만든다. 빈 ``rows``는 아무 일도 하지 않고 0을 반환한다.
        """
        ...

    def list_tables(self) -> list[str]:
        """마트의 테이블 이름 목록을 반환한다.

        마트가 아직 존재하지 않으면 예외를 던지지 않고 ``[]``를 반환한다.
        첫 ingest 이전에도 카탈로그 엔드포인트가 실패하는 대신 "아무것도
        적재되지 않음" 상태로 degrade되도록 하기 위함이다.
        """
        ...

    def table_schema(self, table: str) -> list[ColumnInfo]:
        """``table``의 컬럼들을 선언 순서대로 반환한다."""
        ...

    def run_query(self, sql: str, max_rows: int) -> QueryResult:
        """이미 검증된 read-only SELECT를 ``max_rows``로 상한을 두고 실행한다.

        구현체는 반드시 백엔드 수준에서 read-only를 두 번째 방어선으로
        강제해야 한다. ``sql``은 LLM으로부터 오는 것이라 ``server.safe_sql.sanitize``
        만으로는 데이터를 지키는 유일한 장치가 아니다. 어떻게 강제하는지는
        백엔드마다 다르다 — DuckDB라면 read-only 커넥션, 서버 기반 DB라면
        SELECT 전용 role 같은 식이다.
        """
        ...
