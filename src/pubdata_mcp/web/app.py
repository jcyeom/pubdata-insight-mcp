"""FastAPI web UI + JSON API for the pubdata MCP agent.

Serves the built React SPA (frontend/dist) and a JSON API:
  POST /api/ask                     {question} -> agent result (answer, trace, timings)
  GET  /api/health                  liveness + configured model
  GET  /api/traces?limit            recent agent runs (observability log)
  GET  /api/datasets                dataset catalog (name/title/description/loaded)
  GET  /api/datasets/{table}/schema column names/types/descriptions for a table
  GET  /api/catalog                 human-readable catalog text
  GET  /api/eval                    latest eval report (data/eval_report.json)
  GET  /                            SPA index (or a build hint when dist is absent)
"""
from __future__ import annotations

import json

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .. import catalog
from ..config import settings
from ..host.agent import run as run_agent
from ..observability import read_recent

app = FastAPI(title="pubdata-mcp", version="0.1.0")


class AskRequest(BaseModel):
    question: str


# NOTE: the read-only endpoints below are declared as plain ``def`` (not
# ``async def``) on purpose. Their bodies do synchronous, blocking DuckDB / file
# I/O; Starlette runs sync handlers in a threadpool, so this work never blocks the
# event loop (and thus never stalls a concurrent /api/ask). Only ``ask`` is async
# because it awaits the agent coroutine.
@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "model": settings.ollama_model, "ollama": settings.ollama_host}


@app.post("/api/ask")
async def ask(req: AskRequest) -> dict:
    return await run_agent(req.question)


@app.get("/api/traces")
def traces(limit: int = 20) -> dict:
    """Recent agent runs from the observability log (newest first)."""
    return {"runs": read_recent(limit)}


@app.get("/api/datasets")
def datasets() -> list[dict]:
    """Dataset catalog: name, title, description, and whether it is loaded."""
    return catalog.list_datasets()


@app.get("/api/datasets/{table}/schema")
def dataset_schema(table: str) -> dict:
    """Column names, types, and descriptions for a table."""
    return catalog.describe_schema(table)


@app.get("/api/catalog")
def catalog_text() -> dict:
    """Human-readable catalog of all datasets."""
    return {"text": catalog.catalog_text()}


@app.get("/api/eval")
def eval_report() -> dict:
    """Latest eval report written by `pubdata-eval` (data/eval_report.json).

    Returns ``{"available": false}`` when the report is missing or unreadable so
    the UI can prompt the user to run the eval first.
    """
    path = settings.duckdb_path.parent / "eval_report.json"
    if not path.exists():
        return {"available": False}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {"available": False}
    # Only advertise ``available: true`` for a report that actually matches the
    # EvalReport shape the UI renders. Guarding at this boundary keeps the
    # contract "available ⟹ cases is a list" so the frontend can map over it
    # without a runtime crash. A bare list/number or a dict missing ``cases``
    # (hand-written or legacy file) degrades to the "run eval first" prompt.
    if not isinstance(data, dict) or not isinstance(data.get("cases"), list):
        return {"available": False}
    data.pop("available", None)
    return {"available": True, **data}


# --- Static SPA serving ---------------------------------------------------
# Mount the built Vite bundle LAST so /api/* routes take precedence. When the
# bundle hasn't been built yet (dev: backend running alone), serve a hint page.
_dist = settings.frontend_dist
if (_dist / "index.html").exists():
    app.mount("/", StaticFiles(directory=str(_dist), html=True), name="spa")
else:
    _HINT_HTML = """<!doctype html>
<html lang="ko"><head><meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>pubdata-mcp</title>
<style>body{font-family:system-ui,sans-serif;max-width:640px;margin:3rem auto;padding:0 1rem;
line-height:1.6;color-scheme:light dark}code{background:#8883;padding:.1rem .35rem;border-radius:4px}</style>
</head><body>
<h1>pubdata-mcp</h1>
<p>프론트엔드 번들이 아직 빌드되지 않았습니다. API는 <code>/api/*</code>에서 동작합니다.</p>
<p>UI를 보려면 둘 중 하나:</p>
<ul>
<li>개발: <code>cd frontend &amp;&amp; npm install &amp;&amp; npm run dev</code> → <a href="http://localhost:5173">http://localhost:5173</a></li>
<li>빌드: <code>cd frontend &amp;&amp; npm run build</code> 후 이 서버를 재시작</li>
</ul>
</body></html>"""

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        return _HINT_HTML


def main() -> None:
    import uvicorn

    uvicorn.run("pubdata_mcp.web.app:app", host="0.0.0.0", port=8000)


if __name__ == "__main__":
    main()
