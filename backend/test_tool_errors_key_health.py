"""Regression tests for #627: a failing tool must not count against the Groq
key, and a real Groq error still must.

Offline: the GitNexus session and ChatGroq are replaced by stand-ins. The MCP
adapter that turns the session's tools into LangChain tools is the real one.
"""

import asyncio
import sys

import groq
import httpx
import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_mcp_adapters.tools import load_mcp_tools
from mcp import McpError, types

import agents
import rate_limiter as rl
from test_spend_cap import _fake_mcp

GITHUB_LIMIT = "API rate limit exceeded for installation ID 1234."


def _error_result(text):
    """A tool's own failure, as an MCP server reports it."""
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=text)], isError=True
    )


def _protocol_error(text):
    return McpError(types.ErrorData(code=types.INTERNAL_ERROR, message=text))


def _http_503():
    request = httpx.Request("GET", "https://internal.example/search")
    response = httpx.Response(503, request=request)
    return httpx.HTTPStatusError(
        f"503 for {request.url}", request=request, response=response
    )


class World:
    """What fails, and what the model and the key pool saw."""

    def __init__(self):
        self.tool_failure = None
        self.groq_error = None
        self.tool_results = []
        self.charged = []


@pytest.fixture
def world(monkeypatch):
    world = World()

    class FakeGroq(BaseChatModel):
        """Calls search_code once, then answers."""

        @property
        def _llm_type(self):
            return "fake-groq"

        def bind_tools(self, tools, **kwargs):
            return self

        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            if world.groq_error:
                raise world.groq_error
            if isinstance(messages[-1], ToolMessage):
                world.tool_results.append(messages[-1].content)
                reply = AIMessage("Found it.")
            else:
                call = {"name": "search_code", "args": {"query": "retry"}, "id": "c1"}
                reply = AIMessage("", tool_calls=[call])
            return ChatResult(generations=[ChatGeneration(message=reply)])

    class FakeSession:
        """The GitNexus server, with one search_code tool."""

        async def list_tools(self, **kwargs):
            schema = {"type": "object", "properties": {"query": {"type": "string"}}}
            tool = types.Tool(name="search_code", inputSchema=schema)
            return types.ListToolsResult(tools=[tool])

        async def call_tool(self, *args, **kwargs):
            if isinstance(world.tool_failure, Exception):
                raise world.tool_failure
            if world.tool_failure:
                return world.tool_failure
            found = types.TextContent(type="text", text="src/github_client.py")
            return types.CallToolResult(content=[found])

    async def load_from_fake_session(session, **kwargs):
        return await load_mcp_tools(FakeSession(), **kwargs)

    _fake_mcp(monkeypatch)
    monkeypatch.setattr(
        sys.modules["langchain_mcp_adapters.tools"],
        "load_mcp_tools",
        load_from_fake_session,
    )
    monkeypatch.setattr(agents, "active_engine", lambda: None)
    monkeypatch.setattr(agents, "ChatGroq", lambda **kwargs: FakeGroq())
    # The plain completion run_llm_with_tools falls back to imports its own.
    monkeypatch.setattr("langchain_groq.ChatGroq", lambda **kwargs: FakeGroq())

    for i in range(1, 20):
        monkeypatch.delenv(f"GROQ_API_KEY_{i}", raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "k0")
    # Nothing reaches Groq, so don't pace requests to its free tier.
    monkeypatch.setenv("GROQ_REQUESTS_PER_MINUTE", "100000")
    monkeypatch.setenv("GROQ_TOKENS_PER_MINUTE", "100000000")
    monkeypatch.setattr(rl, "_rate_limit_manager", None)

    # A later success resets a key's error count, so record every charge.
    record_error = rl.APIKeyState.record_error

    def spy(self, error):
        counted = record_error(self, error)
        if counted:
            world.charged.append(error)
        return counted

    monkeypatch.setattr(rl.APIKeyState, "record_error", spy)

    # Skip the backoff between retries.
    sleep = asyncio.sleep
    monkeypatch.setattr(asyncio, "sleep", lambda *a, **k: sleep(0))
    return world


@pytest.mark.parametrize(
    "failure, told",
    [
        (_error_result(GITHUB_LIMIT), f"Tool error: {GITHUB_LIMIT}"),
        (_error_result("x" * 1000), "Tool error: " + "x" * 300),
        (_protocol_error(GITHUB_LIMIT), "Tool error: McpError"),
        (_http_503(), "Tool error: HTTPStatusError"),
    ],
    ids=["error-result", "long-error-result", "protocol-error", "http-503"],
)
async def test_failing_tool_leaves_the_key_healthy(world, failure, told):
    world.tool_failure = failure
    assert await agents.run_llm_with_tools("sys", "user") == "Found it."
    assert world.tool_results == [told]
    assert world.charged == []
    (key,) = (await rl.get_rate_limit_manager()).keys
    assert key.is_healthy

    world.tool_failure = None
    assert await agents.run_llm_with_tools("sys", "user") == "Found it."


async def test_failed_tool_call_is_logged_and_not_shown_as_a_search(
    world, monkeypatch, caplog
):
    shown = []

    async def broadcast_log(entry):
        shown.append(entry["msg"])

    monkeypatch.setattr(agents, "broadcast_log", broadcast_log)
    run = agents.current_run_id.set("run-1")
    try:
        world.tool_failure = _http_503()
        assert await agents.run_llm_with_tools("sys", "user") == "Found it."
        (record,) = [r for r in caplog.records if r.getMessage() == "Tool call failed"]
        assert record.exc_info[1] is world.tool_failure
        assert shown == ["Code graph search using 'search_code' failed."]

        shown.clear()
        world.tool_failure = None
        assert await agents.run_llm_with_tools("sys", "user") == "Found it."
        assert shown == ["Searched code graph using 'search_code'..."]
    finally:
        agents.current_run_id.reset(run)


async def test_groq_rate_limit_still_counts_against_the_key(world):
    request = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    world.groq_error = groq.RateLimitError(
        "Error code: 429", response=httpx.Response(429, request=request), body=None
    )
    with pytest.raises(agents.LLMExecutionError):
        await agents.run_llm_with_tools("sys", "user")
    assert world.charged == [world.groq_error] * rl.UNHEALTHY_AFTER_CONSECUTIVE_ERRORS
    (key,) = (await rl.get_rate_limit_manager()).keys
    assert not key.is_healthy
