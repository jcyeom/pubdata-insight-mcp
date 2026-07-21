"""Tests for the MCP host's pure helpers and tool-calling loop (no Ollama, no subprocess).

The loop is exercised with a fake ClientSession and a scripted AsyncClient.chat so the
control flow — argument coercion, error capture, and the max-steps guard — is verified
without a running model or MCP server.
"""
from types import SimpleNamespace

import pytest

from pubdata_mcp.host import agent


# --- pure helpers ---------------------------------------------------------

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
        SimpleNamespace(data=b"x"),  # no .text attribute -> skipped
    ])
    assert agent._tool_result_text(result) == "keep"


def test_tool_result_text_empty_content():
    assert agent._tool_result_text(SimpleNamespace(content=[])) == "(no output)"


# --- loop harness ---------------------------------------------------------

class _FakeSession:
    """Minimal ClientSession stand-in recording tool calls; can raise on demand."""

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
    """AsyncClient stand-in returning scripted chat responses in order."""

    def __init__(self, responses):
        self._responses = list(responses)

    async def chat(self, **_):
        return self._responses.pop(0)


def _install(monkeypatch, session, responses):
    """Patch the module's collaborators so run() drives our fakes."""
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
        _tool_msg("query_sql", '{"sql": "SELECT 1"}'),  # arguments as a JSON string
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
        _tool_msg("query_sql", "{not valid json"),  # malformed -> {} fallback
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
    # Always returns a tool call, never a final answer.
    _install(monkeypatch, session, [_tool_msg("loop", {}) for _ in range(10)])
    result = await agent.run("q", max_steps=3)
    assert result["answer"] == "(stopped: reached max tool-calling steps)"
    assert len(session.calls) == 3
