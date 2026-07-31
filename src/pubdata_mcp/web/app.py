"""pubdata MCP 에이전트를 위한 FastAPI 웹 UI + JSON API.

빌드된 React SPA(frontend/dist)와 JSON API를 서빙한다:
  POST /api/ask                     {question} -> 에이전트 결과 (answer, trace, timings)
  GET  /api/health                  liveness + 설정된 모델
  GET  /api/traces?limit            최근 에이전트 실행 기록 (관측성 로그); limit은 [1, 200], 기본 20
  GET  /api/datasets                데이터셋 카탈로그 (name/title/description/loaded)
  GET  /api/datasets/{table}/schema 테이블의 컬럼 이름/타입/설명
  GET  /api/catalog                 사람이 읽을 수 있는 카탈로그 텍스트
  GET  /api/eval                    최신 eval 리포트 (data/eval_report.json)
  GET  /                            SPA index (dist가 없으면 빌드 안내)
"""
from __future__ import annotations

import json

from fastapi import FastAPI, Query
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


# NOTE: 아래 read-only 엔드포인트들은 의도적으로 (``async def``가 아닌) 평범한
# ``def``로 선언되어 있다. 이 함수들의 본문은 동기적이고 블로킹되는 DuckDB/파일
# I/O를 수행하는데, Starlette가 동기 핸들러를 threadpool에서 실행해주므로 이
# 작업이 event loop를 블로킹하는 일이 없다(따라서 동시에 들어온 /api/ask를
# 지연시키지도 않는다). ``ask``만 async인 이유는 에이전트 코루틴을 await하기
# 때문이다.
@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "model": settings.ollama_model, "ollama": settings.ollama_host}


@app.post("/api/ask")
async def ask(req: AskRequest) -> dict:
    return await run_agent(req.question)


@app.get("/api/traces")
def traces(limit: int = Query(default=20, ge=1, le=200)) -> dict:
    """관측성 로그에서 가져온 최근 에이전트 실행 기록 (최신순).

    ``limit``은 클라이언트가 주는 값이므로 경계를 강제한다. 상한이 없으면 트레이스
    로그가 커질수록 응답이 무한정 커지고, 0 이하는 슬라이스 의미상 상한이 아니라
    "전부"로 뒤집힌다.
    """
    return {"runs": read_recent(limit)}


@app.get("/api/datasets")
def datasets() -> list[dict]:
    """데이터셋 카탈로그: 이름, 제목, 설명, 적재 여부."""
    return catalog.list_datasets()


@app.get("/api/datasets/{table}/schema")
def dataset_schema(table: str) -> dict:
    """테이블의 컬럼 이름, 타입, 설명."""
    return catalog.describe_schema(table)


@app.get("/api/catalog")
def catalog_text() -> dict:
    """모든 데이터셋의 사람이 읽을 수 있는 카탈로그."""
    return {"text": catalog.catalog_text()}


@app.get("/api/eval")
def eval_report() -> dict:
    """`pubdata-eval`이 기록한 최신 eval 리포트 (data/eval_report.json).

    리포트가 없거나 읽을 수 없으면 ``{"available": false}``를 반환해 UI가
    사용자에게 먼저 eval을 실행하라고 안내할 수 있게 한다.
    """
    path = settings.duckdb_path.parent / "eval_report.json"
    if not path.exists():
        return {"available": False}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {"available": False}
    # UI가 렌더링하는 EvalReport 형태와 실제로 일치하는 리포트에 대해서만
    # ``available: true``를 알린다. 이 경계에서 가드함으로써 "available이면
    # cases는 반드시 list다"라는 계약을 지켜, 프론트엔드가 런타임 크래시 없이
    # map을 돌릴 수 있게 한다. 단순 list/숫자이거나 ``cases``가 없는 dict
    # (수기 작성 또는 레거시 파일)는 "먼저 eval을 실행하라" 안내로 degrade된다.
    if not isinstance(data, dict) or not isinstance(data.get("cases"), list):
        return {"available": False}
    data.pop("available", None)
    return {"available": True, **data}


# --- 정적 SPA 서빙 ---------------------------------------------------
# /api/* 라우트가 우선하도록 빌드된 Vite 번들을 맨 마지막에 mount한다. 번들이
# 아직 빌드되지 않은 경우(개발: 백엔드만 단독 실행 중) 안내 페이지를 서빙한다.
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
