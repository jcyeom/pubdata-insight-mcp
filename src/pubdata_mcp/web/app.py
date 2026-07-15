"""FastAPI web UI + JSON API for the pubdata MCP agent.

Endpoints:
  GET  /            single-page UI (question box + answer + tool trace)
  POST /api/ask     {question} -> agent result (answer, trace, timings)
  GET  /api/health  liveness + configured model
"""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from ..config import settings
from ..host.agent import run as run_agent
from ..observability import read_recent

app = FastAPI(title="pubdata-mcp", version="0.1.0")


class AskRequest(BaseModel):
    question: str


@app.get("/api/health")
async def health() -> dict:
    return {"status": "ok", "model": settings.ollama_model, "ollama": settings.ollama_host}


@app.post("/api/ask")
async def ask(req: AskRequest) -> dict:
    return await run_agent(req.question)


@app.get("/api/traces")
async def traces(limit: int = 20) -> dict:
    """Recent agent runs from the observability log (newest first)."""
    return {"runs": read_recent(limit)}


@app.get("/", response_class=HTMLResponse)
async def index() -> str:
    return INDEX_HTML


INDEX_HTML = """<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>pubdata-mcp</title>
<style>
  :root { color-scheme: light dark; }
  body { font-family: system-ui, sans-serif; max-width: 820px; margin: 2rem auto; padding: 0 1rem;
         line-height: 1.5; }
  h1 { font-size: 1.3rem; }
  .sub { color: #888; font-size: .85rem; margin-top: -.4rem; }
  form { display: flex; gap: .5rem; margin: 1rem 0; }
  input { flex: 1; padding: .6rem .8rem; font-size: 1rem; border: 1px solid #999; border-radius: 8px; }
  button { padding: .6rem 1rem; font-size: 1rem; border: 0; border-radius: 8px; cursor: pointer;
           background: #2563eb; color: #fff; }
  button:disabled { opacity: .5; cursor: default; }
  .examples { font-size: .85rem; }
  .examples a { cursor: pointer; color: #2563eb; margin-right: .8rem; }
  .answer { padding: 1rem; border-radius: 8px; background: rgba(37,99,235,.08); white-space: pre-wrap;
            margin: 1rem 0; }
  .meta { font-size: .8rem; color: #888; margin: .3rem 0 1rem; }
  .trace { border: 1px solid #ccc4; border-radius: 8px; overflow: hidden; }
  .call { border-top: 1px solid #ccc4; padding: .6rem .8rem; font-size: .85rem; }
  .call:first-child { border-top: 0; }
  .call .name { font-weight: 600; }
  .call.err .name { color: #dc2626; }
  .call pre { margin: .3rem 0 0; white-space: pre-wrap; word-break: break-word; color: #666; }
  .badge { float: right; color: #888; font-weight: 400; }
</style>
</head>
<body>
  <h1>pubdata-mcp</h1>
  <p class="sub">공공데이터 인사이트 에이전트 — DuckDB 데이터마트를 MCP 툴로 질의합니다.</p>
  <form id="f">
    <input id="q" placeholder="예: 강남구와 마포구 아파트 평균 거래가를 비교해줘" autocomplete="off"/>
    <button id="go" type="submit">질문</button>
  </form>
  <div class="examples">
    <a onclick="ex(this)">강남구와 마포구 아파트 평균 거래가를 비교해줘</a>
    <a onclick="ex(this)">풍속과 미세먼지(PM10) 사이에 상관관계가 있어?</a>
  </div>
  <div id="out"></div>
<script>
const $ = s => document.querySelector(s);
function ex(a){ $("#q").value = a.textContent; $("#q").focus(); }
function esc(s){ return String(s).replace(/[&<>]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;'}[c])); }

$("#f").addEventListener("submit", async e => {
  e.preventDefault();
  const q = $("#q").value.trim();
  if (!q) return;
  $("#go").disabled = true;
  $("#out").innerHTML = '<div class="meta">에이전트 실행 중… (로컬 LLM이라 몇 초 걸릴 수 있어요)</div>';
  try {
    const r = await fetch("/api/ask", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({question: q})
    });
    const d = await r.json();
    const calls = (d.trace || []).map(t => `
      <div class="call ${t.error ? 'err' : ''}">
        <span class="name">${esc(t.tool)}</span>
        <span class="badge">${t.elapsed_ms}ms</span>
        <pre>args: ${esc(JSON.stringify(t.args))}\n${esc(t.result_preview)}</pre>
      </div>`).join("");
    $("#out").innerHTML = `
      <div class="answer">${esc(d.answer || "(빈 응답)")}</div>
      <div class="meta">model: ${esc(d.model)} · ${d.steps} tool calls · ${d.elapsed_ms}ms</div>
      <div class="trace">${calls || '<div class="call">no tool calls</div>'}</div>`;
  } catch (err) {
    $("#out").innerHTML = `<div class="answer">오류: ${esc(err)}</div>`;
  } finally {
    $("#go").disabled = false;
  }
});
</script>
</body>
</html>"""


def main() -> None:
    import uvicorn

    uvicorn.run("pubdata_mcp.web.app:app", host="0.0.0.0", port=8000)


if __name__ == "__main__":
    main()
