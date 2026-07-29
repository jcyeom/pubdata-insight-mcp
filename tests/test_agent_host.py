"""MCP 호스트의 순수 헬퍼와 툴콜 루프에 대한 테스트 (Ollama·subprocess 없음).

가짜 ClientSession과 스크립트로 짜인 AsyncClient.chat으로 루프를 돌려, 인자 강제
변환·에러 캡처·max-steps 가드 같은 제어 흐름을 실제로 돌아가는 모델이나 MCP 서버
없이 검증한다.
"""
from types import SimpleNamespace

import pytest

from pubdata_mcp.host import agent


# --- 순수 헬퍼 --------------------------------------------------------------

def test_mcp_tools_to_ollama_maps_fields():
    tools = [SimpleNamespace(name="query_sql", description="run sql",
                             inputSchema={"type": "object", "properties": {"sql": {}}})]
    out = agent._mcp_tools_to_ollama(tools)
    assert out[0]["type"] == "function"
    fn = out[0]["function"]
    assert fn["name"] == "query_sql"
    assert fn["description"] == "run sql"
    assert fn["parameters"] == {"type": "object", "properties": {"sql": {}}}


def test_mcp_tools_to_ollama_defaults_missing_fields():
    tools = [SimpleNamespace(name="t", description=None, inputSchema=None)]
    out = agent._mcp_tools_to_ollama(tools)
    fn = out[0]["function"]
    assert fn["description"] == ""
    assert fn["parameters"] == {"type": "object", "properties": {}}


def test_tool_result_text_joins_text_items():
    result = SimpleNamespace(content=[
        SimpleNamespace(text="line1"),
        SimpleNamespace(text="line2"),
    ])
    assert agent._tool_result_text(result) == "line1\nline2"


def test_tool_result_text_skips_non_text_items():
    result = SimpleNamespace(content=[
        SimpleNamespace(text="keep"),
        SimpleNamespace(data=b"x"),  # .text 속성이 없음 -> 스킵
    ])
    assert agent._tool_result_text(result) == "keep"


def test_tool_result_text_empty_content():
    assert agent._tool_result_text(SimpleNamespace(content=[])) == "(no output)"


# --- 루프 하네스 ------------------------------------------------------------

class _FakeSession:
    """툴콜을 기록하는 최소한의 ClientSession 대역. 필요하면 예외도 던질 수 있다."""

    def __init__(self, tools, tool_impl):
        self._tools = tools
        self._tool_impl = tool_impl
        self.calls = []

    async def initialize(self):
        pass

    async def list_tools(self):
        return SimpleNamespace(tools=self._tools)

    async def call_tool(self, name, args):
        self.calls.append((name, args))
        return self._tool_impl(name, args)


class _FakeClient:
    """스크립트로 짜인 chat 응답을 순서대로 반환하는 AsyncClient 대역."""

    def __init__(self, responses):
        self._responses = list(responses)

    async def chat(self, **_):
        return self._responses.pop(0)


def _install(monkeypatch, session, responses):
    """모듈의 협력 객체들을 패치해 run()이 우리의 가짜 객체를 사용하도록 한다."""
    monkeypatch.setattr(agent.ollama, "AsyncClient", lambda host: _FakeClient(responses))

    class _CM:
        def __init__(self, val):
            self._val = val

        async def __aenter__(self):
            return self._val

        async def __aexit__(self, *a):
            return False

    monkeypatch.setattr(agent, "stdio_client", lambda server: _CM(("r", "w")))
    monkeypatch.setattr(agent, "ClientSession", lambda r, w: _CM(session))
    monkeypatch.setattr(agent, "record_run", lambda *a, **k: None)


def _text_msg(content):
    return {"message": {"content": content}}


def _tool_msg(name, args):
    return {"message": {"content": "", "tool_calls": [
        {"function": {"name": name, "arguments": args}}]}}


@pytest.mark.asyncio
async def test_run_returns_final_answer_after_tool_call(monkeypatch):
    tools = [SimpleNamespace(name="list_datasets", description="", inputSchema=None)]
    session = _FakeSession(tools, lambda n, a: SimpleNamespace(
        content=[SimpleNamespace(text="apt_trade")]))
    _install(monkeypatch, session, [
        _tool_msg("list_datasets", {}),
        _text_msg("최종 답변"),
    ])
    result = await agent.run("어떤 데이터셋?", max_steps=5)
    assert result["answer"] == "최종 답변"
    assert result["steps"] == 1
    assert result["trace"][0]["tool"] == "list_datasets"
    assert result["trace"][0]["error"] is False


@pytest.mark.asyncio
async def test_run_parses_stringified_tool_arguments(monkeypatch):
    tools = [SimpleNamespace(name="query_sql", description="", inputSchema=None)]
    session = _FakeSession(tools, lambda n, a: SimpleNamespace(
        content=[SimpleNamespace(text="ok")]))
    _install(monkeypatch, session, [
        _tool_msg("query_sql", '{"sql": "SELECT 1"}'),  # arguments가 JSON 문자열인 경우
        _text_msg("done"),
    ])
    result = await agent.run("q", max_steps=5)
    assert session.calls == [("query_sql", {"sql": "SELECT 1"})]


@pytest.mark.asyncio
async def test_run_falls_back_to_empty_args_on_bad_json(monkeypatch):
    tools = [SimpleNamespace(name="query_sql", description="", inputSchema=None)]
    session = _FakeSession(tools, lambda n, a: SimpleNamespace(
        content=[SimpleNamespace(text="ok")]))
    _install(monkeypatch, session, [
        _tool_msg("query_sql", "{not valid json"),  # 형식이 깨짐 -> {} 폴백
        _text_msg("done"),
    ])
    await agent.run("q", max_steps=5)
    assert session.calls == [("query_sql", {})]


@pytest.mark.asyncio
async def test_run_records_tool_error_and_continues(monkeypatch):
    tools = [SimpleNamespace(name="boom", description="", inputSchema=None)]

    def _impl(name, args):
        raise RuntimeError("kaboom")

    session = _FakeSession(tools, _impl)
    _install(monkeypatch, session, [
        _tool_msg("boom", {}),
        _text_msg("recovered"),
    ])
    result = await agent.run("q", max_steps=5)
    assert result["answer"] == "recovered"
    assert result["trace"][0]["error"] is True
    assert "kaboom" in result["trace"][0]["result_preview"]


@pytest.mark.asyncio
async def test_run_stops_at_max_steps(monkeypatch):
    tools = [SimpleNamespace(name="loop", description="", inputSchema=None)]
    session = _FakeSession(tools, lambda n, a: SimpleNamespace(
        content=[SimpleNamespace(text="again")]))
    # 항상 툴콜만 반환하고 최종 답변은 절대 내놓지 않는다.
    _install(monkeypatch, session, [_tool_msg("loop", {}) for _ in range(10)])
    result = await agent.run("q", max_steps=3)
    assert result["answer"] == "(stopped: reached max tool-calling steps)"
    assert len(session.calls) == 3
