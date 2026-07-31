"""sql_ident.quote_ident()에 대한 단위 테스트.

whitelist 검증은 이름이 *존재한다*는 것만 증명하지 그 안에 '"'가 없다는 것은 증명하지
않는다. quote_ident()는 그 간극을 메우는 마지막 방어선이므로, 이 함수 자체가 회귀하면
store/server 양쪽의 식별자 인용이 동시에 무너진다 — 독립적으로 검증한다.
"""
from pubdata_mcp.sql_ident import quote_ident


def test_ordinary_identifier_is_wrapped_unchanged():
    assert quote_ident("apt_trade") == '"apt_trade"'


def test_embedded_double_quote_is_doubled():
    """이름 안의 '"'는 인용을 닫아버릴 수 있으므로 두 배로 늘려 escape해야 한다."""
    assert quote_ident('a"b') == '"a""b"'


def test_name_made_entirely_of_quotes_survives():
    assert quote_ident('""') == '""""""'


def test_output_is_a_single_well_formed_quoted_identifier():
    """반환값은 항상 '"'로 시작·끝나고, 내부의 '"'는 전부 쌍을 이뤄야 한다."""
    out = quote_ident('x" OR "1"="1')
    assert out.startswith('"')
    assert out.endswith('"')
    assert out.count('"') % 2 == 0
