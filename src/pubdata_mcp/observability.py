"""경량 observability: 각 에이전트 실행을 JSONL 트레이스 로그에 append한다.

Best-effort — 로깅 실패가 요청을 깨뜨리지 않는다. 각 줄은 question, model,
tool trajectory, timings, answer를 담아 나중에(``/api/traces`` 또는 eval
report를 통해) 실행 내역을 조사할 수 있게 한다.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from .config import settings


def record_run(question: str, result: dict) -> None:
    """에이전트 실행 1건을 트레이스 로그에 append한다. 예외를 던지지 않는다."""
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
    """가장 최근 트레이스 항목들을 반환한다 (최신순).

    ``limit``이 0 이하면 빈 리스트다. 아래의 ``lines[-limit:]``는 0에 대해 슬라이스
    전체를 내주므로("0건 요청"이 "전부"가 된다), 여기서 막지 않으면 상한이 정반대로
    동작한다.
    """
    if limit <= 0:
        return []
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
