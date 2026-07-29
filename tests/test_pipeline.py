"""mock 커넥터를 사용한 결정론적 ingest -> store -> query 테스트 (네트워크·LLM 없음)."""
import pytest

from pubdata_mcp.config import settings
from pubdata_mcp.ingest import AirQualityConnector, AptTradeConnector, WeatherConnector
from pubdata_mcp.server.safe_sql import sanitize
from pubdata_mcp.store import list_tables, load_rows, run_query, table_schema


@pytest.fixture()
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "duckdb_path", tmp_path / "test.duckdb")
    monkeypatch.setattr(settings, "data_go_kr_key", "")  # mock 경로 강제
    return settings.duckdb_path


def _ingest(region: str) -> None:
    conn = AptTradeConnector()
    rows = conn.fetch(region_code=region, deal_ym="202406")
    load_rows(conn.dataset, rows)


def test_multi_region_ingest_is_idempotent(temp_db):
    _ingest("11680")
    _ingest("11650")
    _ingest("11680")  # 재실행해도 중복되면 안 됨

    assert "apt_trade" in list_tables()
    q = sanitize("SELECT COUNT(*) c FROM apt_trade", 10)
    total = run_query(q, 10)["rows"][0][0]
    assert total == 4  # 지역당 2개 단지 x 지역 2곳


def test_region_prices_differ(temp_db):
    _ingest("11680")  # 강남
    _ingest("11440")  # 마포
    q = sanitize(
        "SELECT sigungu, AVG(price_manwon) a FROM apt_trade GROUP BY sigungu", 10
    )
    avby = {row[0]: row[1] for row in run_query(q, 10)["rows"]}
    assert avby["강남구"] > avby["마포구"]


def test_schema_has_documented_columns(temp_db):
    _ingest("11680")
    cols = {c["name"] for c in table_schema("apt_trade")}
    assert {"sigungu", "price_manwon", "area_m2"} <= cols


def test_run_query_cannot_read_local_files(temp_db, tmp_path):
    """2차 방어선: sanitize를 우회한 SQL이라도 디스크는 건드릴 수 없어야 한다.

    sanitize()는 read_csv/glob을 이름으로 걸러내지만, read-only 커넥션도 엔진
    레벨에서 이를 거부해야 가드 하나의 버그만으로 파일이 유출되지 않는다.
    """
    _ingest("11680")
    secret = tmp_path / "secret.csv"
    secret.write_text("col\nleaked\n", encoding="utf-8")

    with pytest.raises(Exception) as exc:
        run_query(f"SELECT * FROM read_csv_auto('{secret}')", 10)
    assert "leaked" not in str(exc.value)


def test_table_schema_does_not_execute_injected_statement(temp_db):
    """테이블명 안의 따옴표가 PRAGMA 식별자를 벗어나 튀어나오면 안 된다."""
    _ingest("11680")
    w = WeatherConnector()
    load_rows(w.dataset, w.fetch(region_code="11680", deal_ym="202406"))

    injected = 'apt_trade") ; PRAGMA table_info("weather'
    try:
        cols = {c["name"] for c in table_schema(injected)}
    except Exception:
        return  # 아예 거부하는 것도 허용 가능한 결과
    assert "avg_wind_ms" not in cols, "injected PRAGMA leaked weather's schema"


def test_weather_air_join_correlates_negatively(temp_db):
    """도메인 간 교차: 바람이 강한 날은 PM10이 낮다 (음의 상관관계)."""
    for region in ("11680", "11650"):
        w = WeatherConnector()
        a = AirQualityConnector()
        load_rows(w.dataset, w.fetch(region_code=region, deal_ym="202406"))
        load_rows(a.dataset, a.fetch(region_code=region, deal_ym="202406"))

    q = sanitize(
        'SELECT corr(w.avg_wind_ms, a.pm10) c, COUNT(*) n '
        'FROM weather w JOIN air_quality a '
        'ON w.obs_date = a.obs_date AND w.region_code = a.region_code',
        10,
    )
    row = run_query(q, 10)["rows"][0]
    corr, n = row[0], row[1]
    assert n == 56  # 28일 x 지역 2곳
    assert corr < -0.8  # 구성상 강한 음의 상관관계
