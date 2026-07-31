"""웹 API(web/app.py)의 HTTP 엔드포인트 테스트.

FastAPI의 TestClient를 사용해 docs/frontend-design.md의 설계 케이스 W1-W9를
다룬다. 에이전트 엔드포인트(/api/ask)는 Ollama에 의존하므로 의도적으로 제외한다.
"""
import importlib
import json

import pytest
from fastapi.testclient import TestClient

from pubdata_mcp.config import settings
from pubdata_mcp.ingest import CONNECTORS
from pubdata_mcp.store import duckdb_store, load_rows


@pytest.fixture()
def seeded_client(tmp_path, monkeypatch):
    """격리된, 시딩된 임시 DuckDB를 백엔드로 사용하는 TestClient."""
    monkeypatch.setattr(settings, "duckdb_path", tmp_path / "test.duckdb")
    monkeypatch.setattr(settings, "data_go_kr_key", "")
    with duckdb_store.connect():
        pass
    for conn in CONNECTORS.values():
        load_rows(conn.dataset, conn.fetch(region_code="11680", deal_ym="202406"))
    from pubdata_mcp.web.app import app

    return TestClient(app)


# --- W1 ---
def test_datasets_lists_all(seeded_client):
    r = seeded_client.get("/api/datasets")
    assert r.status_code == 200
    names = {d["name"] for d in r.json()}
    assert names == {"apt_trade", "weather", "air_quality"}


# --- W2 ---
def test_dataset_schema_ok(seeded_client):
    r = seeded_client.get("/api/datasets/apt_trade/schema")
    assert r.status_code == 200
    body = r.json()
    assert body["table"] == "apt_trade"
    assert "price_manwon" in {c["name"] for c in body["columns"]}


# --- W3 ---
def test_dataset_schema_unknown_returns_error_not_404(seeded_client):
    r = seeded_client.get("/api/datasets/nope/schema")
    assert r.status_code == 200
    assert "error" in r.json()


# --- W4 ---
def test_catalog_text(seeded_client):
    r = seeded_client.get("/api/catalog")
    assert r.status_code == 200
    assert "pubdata catalog" in r.json()["text"]


# --- W5 ---
def test_eval_missing_report(seeded_client):
    # 새로 만든 임시 디렉토리: eval_report.json이 존재하지 않음.
    assert seeded_client.get("/api/eval").json() == {"available": False}


# --- W6 ---
def test_eval_valid_report_spread(seeded_client):
    report = {
        "model": "qwen2.5:7b",
        "passed": 3,
        "total": 4,
        "cases": [{"id": "c1", "passed": True}],
    }
    (settings.duckdb_path.parent / "eval_report.json").write_text(
        json.dumps(report), encoding="utf-8"
    )
    body = seeded_client.get("/api/eval").json()
    assert body["available"] is True
    assert body["passed"] == 3 and body["total"] == 4
    assert len(body["cases"]) == 1


# --- W7 ---
def test_eval_broken_json_is_unavailable(seeded_client):
    (settings.duckdb_path.parent / "eval_report.json").write_text("{not json", encoding="utf-8")
    assert seeded_client.get("/api/eval").json() == {"available": False}


def _reload_app_with_dist(monkeypatch, tmp_path, dist_path):
    """web.app을 reload해서 import 시점의 static mount가 ``dist_path``로 다시
    바인딩되게 한다.

    또한 DuckDB 경로도 격리해 /api/*가 실제 마트를 절대 건드리지 않게 한다.
    reload된 모듈을 반환하며, 호출자는 반환된 restore()를 finally에서 반드시
    호출해야 한다.
    """
    import pubdata_mcp.web.app as webapp

    monkeypatch.setattr(settings, "frontend_dist", dist_path)
    monkeypatch.setattr(settings, "duckdb_path", tmp_path / "t.duckdb")
    monkeypatch.setattr(settings, "data_go_kr_key", "")
    reloaded = importlib.reload(webapp)

    def restore():
        monkeypatch.undo()
        importlib.reload(webapp)

    return reloaded, restore


# --- W8 + W9 케이스 A: dist가 있을 때 -> SPA가 서빙되고 /api/*가 우선순위를 유지 ---
def test_spa_served_and_api_precedence_when_dist_present(tmp_path, monkeypatch):
    """미리 준비한 dist를 통해 '/'에 실제 StaticFiles mount를 강제로 걸기 때문에,
    (미리 빌드된 frontend/dist에 의존하지 않고) 우선순위를 결정론적으로 증명한다."""
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text(
        '<!doctype html><div id="root"></div>', encoding="utf-8"
    )
    reloaded, restore = _reload_app_with_dist(monkeypatch, tmp_path, dist)
    try:
        client = TestClient(reloaded.app)
        # SPA shell이 '/'에서 서빙된다.
        spa = client.get("/")
        assert spa.status_code == 200
        assert 'id="root"' in spa.text
        # '/'에 mount가 걸려 있어도 '/api/*'는 여전히 JSON 핸들러로 resolve된다.
        api = client.get("/api/datasets")
        assert api.status_code == 200
        assert api.headers["content-type"].startswith("application/json")
    finally:
        restore()


# --- W9 케이스 B: dist가 없을 때 -> 빌드 안내 ---
def test_index_serves_build_hint_when_dist_absent(tmp_path, monkeypatch):
    reloaded, restore = _reload_app_with_dist(monkeypatch, tmp_path, tmp_path / "no_dist")
    try:
        r = TestClient(reloaded.app).get("/")
        assert r.status_code == 200
        assert "npm run build" in r.text
    finally:
        restore()


# --- eval 견고성: 유효하지만 object가 아닌 JSON이 500을 내면 안 됨 (리뷰에서 나온 LOW) ---
def test_eval_non_object_json_is_unavailable(seeded_client):
    (settings.duckdb_path.parent / "eval_report.json").write_text("[1, 2, 3]", encoding="utf-8")
    assert seeded_client.get("/api/eval").json() == {"available": False}


# --- eval 계약: available:true는 렌더링 가능한 EvalReport(cases 리스트)를 함의해야 함 ---
def test_eval_dict_without_cases_is_unavailable(seeded_client):
    """``cases`` 리스트가 빠진 dict 리포트는 available로 광고되면 안 된다.

    프론트엔드는 ``cases``를 map으로 순회한다; 이를 생략한 수작업/레거시 파일에
    ``available: true``를 광고하면 Eval 탭이 크래시할 것이다. 엔드포인트가 계약의
    경계이므로, "eval을 먼저 실행하라"는 안내로 degrade한다.
    """
    (settings.duckdb_path.parent / "eval_report.json").write_text(
        json.dumps({"model": "m", "passed": 3, "total": 4}), encoding="utf-8"
    )
    assert seeded_client.get("/api/eval").json() == {"available": False}


def test_eval_dict_with_non_list_cases_is_unavailable(seeded_client):
    """`cases`가 존재해도 리스트가 아니면 여전히 잘못된 리포트 형태다."""
    (settings.duckdb_path.parent / "eval_report.json").write_text(
        json.dumps({"model": "m", "passed": 0, "total": 0, "cases": "oops"}),
        encoding="utf-8",
    )
    assert seeded_client.get("/api/eval").json() == {"available": False}


# --- traces 상한: limit은 상한이지 그 반대가 아니다 ---
@pytest.mark.parametrize("limit", [0, -5])
def test_traces_rejects_non_positive_limit(seeded_client, limit):
    """회귀 테스트: limit=0은 read_recent에서 lines[0:]이 되어 트레이스 로그 전체를
    반환했고, limit=-5는 lines[5:]로 앞부분을 건너뛰었다. 엔드포인트가 경계다."""
    assert seeded_client.get(f"/api/traces?limit={limit}").status_code == 422


def test_traces_accepts_a_normal_limit(seeded_client):
    r = seeded_client.get("/api/traces?limit=5")
    assert r.status_code == 200
    assert isinstance(r.json()["runs"], list)
