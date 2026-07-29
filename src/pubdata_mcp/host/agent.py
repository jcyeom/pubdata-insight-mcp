"""Ollama 기반 MCP 호스트.

pubdata MCP 서버를 subprocess(stdio)로 띄우고 그 툴들을 Ollama 모델에
노출한 뒤, 모델이 최종 답을 낼 때까지 tool-calling 루프를 돈다.
"""
from __future__ import annotations

import asyncio
import json
import sys
from time import perf_counter

import ollama
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from rich.console import Console

from ..config import settings
from ..observability import record_run

console = Console()

SYSTEM_PROMPT = (
    "You are a data analyst for Korean public data (아파트 실거래가, 기상, 대기질). "
    "Answer using ONLY the provided tools and their returned rows.\n"
    "Rules:\n"
    "1. First call list_datasets, then describe_schema to learn the EXACT table and "
    "column names. Never invent table or column names (e.g. use 'sigungu', not 'district').\n"
    "2. For per-group averages, prefer the price_stats tool. For relationships BETWEEN "
    "two datasets (e.g. 풍속과 미세먼지), use the correlate tool.\n"
    "3. Every number in your answer MUST come verbatim from a tool result. If a query "
    "returns an error, fix it and retry — never estimate or fabricate numbers.\n"
    "4. Prices are in 만원 (10k KRW). Answer concisely in Korean with the exact figures. "
    "When reporting a correlation, state the coefficient and what it means."
)


def _mcp_tools_to_ollama(tools) -> list[dict]:
    """MCP 툴 정의를 Ollama function-tool 스키마로 변환한다."""
    out = []
    for t in tools:
        out.append(
            {
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": t.description or "",
                    "parameters": t.inputSchema or {"type": "object", "properties": {}},
                },
            }
        )
    return out


def _tool_result_text(result) -> str:
    """MCP CallToolResult를 모델에 전달할 문자열로 평탄화한다."""
    parts = []
    for item in result.content:
        text = getattr(item, "text", None)
        if text is not None:
            parts.append(text)
    return "\n".join(parts) if parts else "(no output)"


async def run(question: str, max_steps: int = 8) -> dict:
    """``question``에 답하고 구조화된 trace를 반환한다.

    ``{answer, model, tools, steps, elapsed_ms, trace}``를 반환하며, 각
    trace 항목은 툴 호출 하나(이름, 인자, 결과 미리보기, 소요 시간)를
    기록한다. 이 trace가 웹 UI와 관측성/eval 도구 양쪽의 입력이 된다.
    """
    server = StdioServerParameters(command=sys.executable, args=["-m", "pubdata_mcp.server.app"])
    client = ollama.AsyncClient(host=settings.ollama_host)
    t_start = perf_counter()
    trace: list[dict] = []

    async with stdio_client(server) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = (await session.list_tools()).tools
            ollama_tools = _mcp_tools_to_ollama(tools)
            tool_names = [t.name for t in tools]

            messages = [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": question},
            ]

            answer = "(stopped: reached max tool-calling steps)"
            for step in range(max_steps):
                resp = await client.chat(
                    model=settings.ollama_model,
                    messages=messages,
                    tools=ollama_tools,
                    # temperature=0으로 두면 소형 모델의 툴 선택이 훨씬 안정적이 되고
                    # 데모 답변의 재현성도 유지된다.
                    options={"temperature": 0},
                )
                msg = resp["message"]
                messages.append(msg)

                calls = msg.get("tool_calls") or []
                if not calls:
                    answer = (msg.get("content") or "").strip()
                    break

                for call in calls:
                    fn = call["function"]
                    name = fn["name"]
                    args = fn.get("arguments") or {}
                    if isinstance(args, str):
                        try:
                            args = json.loads(args)
                        except json.JSONDecodeError:
                            args = {}
                    t0 = perf_counter()
                    try:
                        result = await session.call_tool(name, args)
                        content = _tool_result_text(result)
                        error = False
                    except Exception as exc:
                        content = f"tool error: {exc}"
                        error = True
                    entry = {
                        "step": step,
                        "tool": name,
                        "args": args,
                        "error": error,
                        "result_preview": content[:800],
                        "elapsed_ms": round((perf_counter() - t0) * 1000, 1),
                    }
                    trace.append(entry)
                    console.print(f"[cyan]-> {name}({args})[/cyan] [dim]{entry['elapsed_ms']}ms[/dim]")
                    messages.append({"role": "tool", "name": name, "content": content})

    result = {
        "answer": answer,
        "model": settings.ollama_model,
        "tools": tool_names,
        "steps": len(trace),
        "elapsed_ms": round((perf_counter() - t_start) * 1000, 1),
        "trace": trace,
    }
    record_run(question, result)
    return result


def main() -> None:
    question = " ".join(sys.argv[1:]).strip() or "강남구와 서초구 아파트 평균 거래가를 비교해줘."
    console.print(f"[bold]Q:[/bold] {question}")
    result = asyncio.run(run(question))
    console.print(f"[dim]tools: {result['tools']} | {result['steps']} calls | {result['elapsed_ms']}ms[/dim]")
    console.print(f"\n[bold green]A:[/bold green] {result['answer']}")


if __name__ == "__main__":
    main()
