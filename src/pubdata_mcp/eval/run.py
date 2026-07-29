"""골든 eval 케이스들을 실제 에이전트로 돌려 채점한다.

사용법:
    uv run pubdata-eval

마트에 데이터가 시드되어 있는지 확인하고(비어 있으면 mock 데이터로),
각 케이스를 temperature 0에서 에이전트로 돌려 answer-correctness /
tool-trajectory / error-free를 채점한 뒤, 요약 표를 출력하고
data/eval_report.json에 JSON 리포트를 기록한다. 케이스가 하나라도
실패하면 exit code가 0이 아니다(CI 친화적).
"""
from __future__ import annotations

import asyncio
import json
import re
import sys

from rich.console import Console
from rich.table import Table

from ..config import settings
from ..host.agent import run as run_agent
from ..ingest import CONNECTORS
from ..store import list_tables, load_rows
from .cases import CASES

console = Console()
_DIGITS = re.compile(r"[,\s]")


def _norm(s: str) -> str:
    """콤마/공백을 제거해 '166,556'과 '166556'이 동일하게 비교되도록 한다."""
    return _DIGITS.sub("", s)


def _seed_if_empty() -> None:
    tables = set(list_tables())
    if {"apt_trade", "weather", "air_quality"} <= tables:
        return
    console.print("[dim]seeding mock data for eval...[/dim]")
    for conn in CONNECTORS.values():
        for region in ("11680", "11650", "11440"):
            load_rows(conn.dataset, conn.fetch(region_code=region, deal_ym="202406"))


def _score(case: dict, result: dict) -> dict:
    answer_norm = _norm(result.get("answer", ""))
    # 호출 순서를 보존하고(중복은 제거) eval 리포트의 tools 컬럼이 임의의 set
    # 순서가 아니라 실제 trajectory를 반영하도록 한다.
    called = list(dict.fromkeys(t["tool"] for t in result.get("trace", [])))

    missing_values = [v for v in case.get("expect_values", []) if _norm(v) not in answer_norm]
    missing_tools = [t for t in case.get("expect_tools", []) if t not in called]
    had_error = any(t.get("error") for t in result.get("trace", []))
    error_ok = case.get("allow_error", False) or not had_error

    passed = not missing_values and not missing_tools and error_ok
    return {
        "id": case["id"],
        "passed": passed,
        "missing_values": missing_values,
        "missing_tools": missing_tools,
        "had_error": had_error,
        "tools_called": called,
        "elapsed_ms": result.get("elapsed_ms"),
        "answer": result.get("answer", ""),
    }


async def _run_all() -> list[dict]:
    _seed_if_empty()
    scored = []
    for case in CASES:
        console.print(f"[dim]running {case['id']}...[/dim]")
        result = await run_agent(case["question"])
        scored.append(_score(case, result))
    return scored


def main() -> None:
    scored = asyncio.run(_run_all())

    table = Table(title=f"eval — model={settings.ollama_model}")
    table.add_column("case")
    table.add_column("result")
    table.add_column("tools")
    table.add_column("ms", justify="right")
    table.add_column("notes")
    for s in scored:
        notes = []
        if s["missing_values"]:
            notes.append(f"missing values: {s['missing_values']}")
        if s["missing_tools"]:
            notes.append(f"missing tools: {s['missing_tools']}")
        if s["had_error"]:
            notes.append("tool error")
        table.add_row(
            s["id"],
            "[green]PASS[/green]" if s["passed"] else "[red]FAIL[/red]",
            ",".join(s["tools_called"]),
            str(s["elapsed_ms"]),
            "; ".join(notes),
        )
    console.print(table)

    passed = sum(1 for s in scored if s["passed"])
    total = len(scored)
    report = {"model": settings.ollama_model, "passed": passed, "total": total, "cases": scored}
    settings.ensure_dirs()
    report_path = settings.duckdb_path.parent / "eval_report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    console.print(f"\n[bold]{passed}/{total} passed[/bold] — report: {report_path}")

    sys.exit(0 if passed == total else 1)


if __name__ == "__main__":
    main()
