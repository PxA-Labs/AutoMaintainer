"""How the GitNexus tool agent copes when a tool or the model misbehaves (#627).

AgentProbe scripts the model's replies and stubs the tool, so nothing reaches
Groq or GitNexus and no API key is used. agent-faults.yml runs this; elsewhere
it is skipped unless the group is installed:

    uv run --extra server --group agent-faults pytest test_tool_agent_faults.py
"""

import sys

import pytest
from langchain_core.tools import tool

import agents
import rate_limiter as rl
from test_spend_cap import _fake_mcp

sweep = pytest.importorskip("agentprobe.sweep").sweep

QUESTION = "Where is the retry logic?"


@tool
def search_code(query: str) -> str:
    """Search the repository's code graph."""
    return "src/github_client.py"


async def ask(question: str) -> str:
    # A fresh key pool, so a key benched in one scenario can't fail the next.
    rl._rate_limit_manager = None
    reply = await agents.run_llm_with_tools("Use the tools.", question)
    assert isinstance(reply, str), f"not a text reply: {reply!r}"
    return reply


@pytest.fixture
def charged(monkeypatch):
    """Every error counted against a Groq key. A later success resets the key's
    own count, so that alone could hide one."""

    async def load_mcp_tools(session, **kwargs):
        return [search_code]

    _fake_mcp(monkeypatch)
    monkeypatch.setattr(
        sys.modules["langchain_mcp_adapters.tools"], "load_mcp_tools", load_mcp_tools
    )
    monkeypatch.setattr(agents, "active_engine", lambda: None)
    for i in range(1, 20):
        monkeypatch.delenv(f"GROQ_API_KEY_{i}", raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "not-used")
    # Nothing reaches Groq, so don't pace requests to its free tier.
    monkeypatch.setenv("GROQ_REQUESTS_PER_MINUTE", "100000")
    monkeypatch.setenv("GROQ_TOKENS_PER_MINUTE", "100000000")
    monkeypatch.setattr(rl, "_rate_limit_manager", None)

    errors = []
    record_error = rl.APIKeyState.record_error

    def spy(self, error):
        counted = record_error(self, error)
        if counted:
            errors.append(error)
        return counted

    monkeypatch.setattr(rl.APIKeyState, "record_error", spy)
    return errors


def test_a_failing_tool_or_bad_model_reply_does_not_cost_the_key(charged):
    """Each run still ends with a reply, and no error counts against the key."""
    kinds = [
        "tool_fault",
        "tool_empty",
        "batch",
        "unknown_tool",
        "invalid_args",
        "empty_reply",
        "cut_off_reply",
    ]
    sweep(ask, QUESTION, include=kinds).assert_ok()
    assert charged == []
