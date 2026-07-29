"""HTTP endpoint tests for the web API (web/app.py).

Covers design cases W1-W9 in docs/frontend-design.md using FastAPI's TestClient.
The agent endpoint (/api/ask) is Ollama-dependent and intentionally excluded.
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
    """TestClient backed by an isolated, seeded temp DuckDB."""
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
    # Fresh temp dir: no eval_report.json present.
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
    """Reload web.app so its import-time static mount rebinds to ``dist_path``.

    Also isolates the DuckDB path so /api/* never touches the real mart. Returns
    the reloaded module; the caller must invoke the returned restore() in finally.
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


# --- W8 + W9 case A: dist present -> SPA served AND /api/* keeps precedence ---
def test_spa_served_and_api_precedence_when_dist_present(tmp_path, monkeypatch):
    """A real StaticFiles mount at '/' is forced via a staged dist, so this proves
    precedence deterministically (not dependent on a prebuilt frontend/dist)."""
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text(
        '<!doctype html><div id="root"></div>', encoding="utf-8"
    )
    reloaded, restore = _reload_app_with_dist(monkeypatch, tmp_path, dist)
    try:
        client = TestClient(reloaded.app)
        # SPA shell is served at '/'.
        spa = client.get("/")
        assert spa.status_code == 200
        assert 'id="root"' in spa.text
        # Despite the mount at '/', '/api/*' still resolves to the JSON handler.
        api = client.get("/api/datasets")
        assert api.status_code == 200
        assert api.headers["content-type"].startswith("application/json")
    finally:
        restore()


# --- W9 case B: dist absent -> build hint ---
def test_index_serves_build_hint_when_dist_absent(tmp_path, monkeypatch):
    reloaded, restore = _reload_app_with_dist(monkeypatch, tmp_path, tmp_path / "no_dist")
    try:
        r = TestClient(reloaded.app).get("/")
        assert r.status_code == 200
        assert "npm run build" in r.text
    finally:
        restore()


# --- eval robustness: valid-but-non-object JSON must not 500 (LOW from review) ---
def test_eval_non_object_json_is_unavailable(seeded_client):
    (settings.duckdb_path.parent / "eval_report.json").write_text("[1, 2, 3]", encoding="utf-8")
    assert seeded_client.get("/api/eval").json() == {"available": False}


# --- eval contract: available:true must imply a renderable EvalReport (cases list) ---
def test_eval_dict_without_cases_is_unavailable(seeded_client):
    """A dict report missing the ``cases`` list must not be advertised available.

    The frontend maps over ``cases``; advertising ``available: true`` for a
    hand-written/legacy file that omits it would crash the Eval tab. The endpoint
    is the contract boundary, so it degrades to the "run eval first" prompt.
    """
    (settings.duckdb_path.parent / "eval_report.json").write_text(
        json.dumps({"model": "m", "passed": 3, "total": 4}), encoding="utf-8"
    )
    assert seeded_client.get("/api/eval").json() == {"available": False}


def test_eval_dict_with_non_list_cases_is_unavailable(seeded_client):
    """`cases` present but not a list is still an invalid report shape."""
    (settings.duckdb_path.parent / "eval_report.json").write_text(
        json.dumps({"model": "m", "passed": 0, "total": 0, "cases": "oops"}),
        encoding="utf-8",
    )
    assert seeded_client.get("/api/eval").json() == {"available": False}
