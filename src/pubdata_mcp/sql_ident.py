"""SQL 식별자 quoting. 스토어 백엔드와 MCP 툴이 함께 쓰는 leaf 모듈.

식별자를 SQL에 문자열로 보간할 때 라이브 스키마 whitelist 검증만으로는 부족하다.
whitelist는 그 이름이 *존재한다*는 것만 증명하지, 이름 안에 ``"``가 없다는 것은
증명하지 않는다. 따옴표가 들어 있으면 보간된 값이 인용을 닫고 FROM 절을 하나 더
만들 수 있다.

계약(``store.base.Store``)이 아니라 표기 규칙이므로 store 패키지에 export하지
않는다 — export하면 "Store 프로토콜 = 스토어가 내보내는 callable 전부"라는
불변식이 깨진다. 반대로 ``server.safe_sql``에 두면 store가 server를 import하는
계층 역전이 생긴다. 두 계층이 같은 규칙을 쓰도록 어느 쪽에도 속하지 않는 여기
한 곳에 둔다 — 규칙이 갈라지는 것 자체가 결함이다.
"""
from __future__ import annotations


def quote_ident(name: str) -> str:
    """``name``을 SQL 식별자로 quote한다. 내장된 ``"``는 두 배로 늘려 escape한다."""
    return '"' + name.replace('"', '""') + '"'
