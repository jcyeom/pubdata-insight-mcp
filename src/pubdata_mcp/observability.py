"""Lightweight observability: append each agent run to a JSONL trace log.

Best-effort — logging failures never break a request. Each line captures the
question, model, tool trajectory, timings, and answer so runs can be inspected
after the fact (via ``/api/traces`` or the eval report).
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from .config import settings


def record_run(question: str, result: dict) -> None:
    """Append one agent run to the trace log. Never raises."""
    try:
        settings.trace_log_path.parent.mkdir(parents=True, exist_ok=True)
        entry = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "question": question,
            "model": result.get("model"),
            "steps": result.get("steps"),
            "elapsed_ms": result.get("elapsed_ms"),
            "tools_called": [t["tool"] for t in result.get("trace", [])],
            "had_error": any(t.get("error") for t in result.get("trace", [])),
            "answer": result.get("answer"),
        }
        with settings.trace_log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        pass


def read_recent(limit: int = 20) -> list[dict]:
    """Return the most recent trace entries (newest first)."""
    path = settings.trace_log_path
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    out = []
    for line in lines[-limit:]:
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return list(reversed(out))
