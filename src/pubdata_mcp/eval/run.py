"""Run the golden eval cases against the live agent and score them.

Usage:
    uv run pubdata-eval

Ensures the mart is seeded (mock data if empty), runs each case through the agent
at temperature 0, scores answer-correctness / tool-trajectory / error-free, prints
a summary table, and writes a JSON report to data/eval_report.json.
Exit code is non-zero if any case fails (CI-friendly).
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
    """Strip commas/whitespace so '166,556' and '166556' compare equal."""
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
    # Preserve call order (and drop duplicates) so the eval report's tools column
    # reflects the actual trajectory rather than an arbitrary set ordering.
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
