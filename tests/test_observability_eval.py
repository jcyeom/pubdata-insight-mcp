"""관측성 로깅과 eval 채점에 대한 단위 테스트 (LLM·네트워크 없음)."""
import pytest

from pubdata_mcp import observability
from pubdata_mcp.config import settings
from pubdata_mcp.eval.run import _norm, _score


@pytest.fixture()
def temp_trace(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "trace_log_path", tmp_path / "traces.jsonl")
    return settings.trace_log_path


def _fake_result(answer="강남구는 166,556만원", tools=("price_stats",), error=False):
    return {
        "answer": answer,
        "model": "test",
        "steps": len(tools),
        "elapsed_ms": 12.3,
        "trace": [{"tool": t, "error": error} for t in tools],
    }


def test_record_and_read_roundtrip(temp_trace):
    observability.record_run("q1", _fake_result())
    observability.record_run("q2", _fake_result(answer="다른 답"))
    recent = observability.read_recent(10)
    assert len(recent) == 2
    assert recent[0]["question"] == "q2"  # 최신 항목이 먼저
    assert recent[1]["tools_called"] == ["price_stats"]


def test_read_recent_missing_file(temp_trace):
    assert observability.read_recent() == []


def test_read_recent_non_positive_limit_returns_nothing(temp_trace):
    """회귀 테스트: lines[-limit:]는 limit=0에서 전체 로그를 내준다 — 상한의 정반대다."""
    observability.record_run("q1", _fake_result())
    observability.record_run("q2", _fake_result())
    assert observability.read_recent(0) == []
    assert observability.read_recent(-5) == []


def test_norm_ignores_commas():
    assert _norm("166,556") == _norm("166556")


def test_score_pass():
    case = {"id": "c", "expect_values": ["166556"], "expect_tools": ["price_stats"]}
    s = _score(case, _fake_result())
    assert s["passed"] and not s["missing_values"] and not s["missing_tools"]


def test_score_fail_on_missing_value():
    case = {"id": "c", "expect_values": ["999999"], "expect_tools": []}
    s = _score(case, _fake_result())
    assert not s["passed"]
    assert s["missing_values"] == ["999999"]


def test_score_fail_on_tool_error():
    case = {"id": "c", "expect_values": [], "expect_tools": []}
    s = _score(case, _fake_result(error=True))
    assert not s["passed"] and s["had_error"]


def test_score_allows_error_when_flagged():
    case = {"id": "c", "expect_values": [], "expect_tools": [], "allow_error": True}
    s = _score(case, _fake_result(error=True))
    assert s["passed"]
