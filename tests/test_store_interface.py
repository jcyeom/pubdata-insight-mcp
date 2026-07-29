"""store 계약은 문서화만 되어 있는 게 아니라 실제로 강제된다.

``base.Store``는 계약에서 벗어난 백엔드가 테스트에서 실패할 때만 제 값을 한다.
runtime-checkable Protocol에 대한 ``isinstance``는 속성의 *존재 여부*만 확인하므로,
아래의 시그니처 비교가 실제로 불일치를 잡아내는 부분이다.
"""
import inspect

import pytest

from pubdata_mcp.store import Store, duckdb_store

PROTOCOL_METHODS = ("load_rows", "list_tables", "table_schema", "run_query")


def _protocol_params(name: str) -> list[str]:
    """프로토콜 메서드의 파라미터 이름들, bound ``self``는 제외."""
    return list(inspect.signature(getattr(Store, name)).parameters)[1:]


def test_duckdb_store_satisfies_the_protocol():
    assert isinstance(duckdb_store, Store)


@pytest.mark.parametrize("name", PROTOCOL_METHODS)
def test_signatures_match_the_protocol(name):
    """위치 인자 이름은 정확히 맞아야 한다: 호출자가 이 중 일부를 키워드로 넘기기 때문."""
    impl = list(inspect.signature(getattr(duckdb_store, name)).parameters)
    assert impl == _protocol_params(name)


def test_protocol_covers_every_exported_store_function():
    """패키지에서 export됐지만 Store에는 없는 함수는 구멍이다.

    이 테스트가 없으면, 호출자가 의존하는 다섯 번째 store 함수를 추가해도 계약이
    조용히 뒤처진 채로 남고, 두 번째 백엔드는 그 함수가 빠진 채로도 완전해 보일
    것이다.
    """
    from pubdata_mcp import store

    exported = {
        name
        for name in store.__all__
        if callable(getattr(store, name)) and not isinstance(getattr(store, name), type)
    }
    assert exported == set(PROTOCOL_METHODS)


def test_connect_is_deliberately_outside_the_contract():
    """``connect``는 살아있는 DuckDB 커넥션을 내주므로 백엔드 전용으로 남는다.

    실수가 아니라 설계 결정이라는 것을 못박아 두는 테스트다: 프로덕션 호출자는
    아무도 이를 쓰지 않으므로(마트를 만들거나 시딩하는 테스트만 사용), 새 백엔드가
    커넥션 객체를 아예 노출하지 않아도 된다.
    """
    assert hasattr(duckdb_store, "connect")
    assert not hasattr(Store, "connect")
