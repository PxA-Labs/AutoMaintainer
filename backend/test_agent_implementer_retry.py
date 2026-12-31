"""Implementer output retries: a rejected reply is re-asked a few times."""

from unittest.mock import MagicMock

import pytest
from github import GithubException

import agents
from agents import LLMResponse
from automaintainer._runtime import spend
from test_agent_implementer_output import _repo_with_file, _state

BAD = "def f(:\n"
GOOD = "x = 2\n"


def _setup(monkeypatch, replies):
    """Fake the LLM: each reply is returned, or raised if it is an Exception."""
    repo = _repo_with_file(b"x = 1\n")
    target = repo.get_contents.return_value

    def get_contents(path, ref=None):
        if path != "app.py":  # no .automaintainer.yml, AGENTS.md, ...
            raise GithubException(404, {}, None)
        return target

    repo.get_contents.side_effect = get_contents
    monkeypatch.setattr(agents, "gh", MagicMock(get_repo=lambda _: repo))
    prompts = []

    async def llm(system, user, *a, **k):
        prompts.append(user)
        reply = replies[min(len(prompts), len(replies)) - 1]
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(agents, "run_llm_with_tools", llm)
    return repo, prompts


def _assert_no_writes(repo):
    repo.create_git_ref.assert_not_called()
    repo.create_file.assert_not_called()
    repo.update_file.assert_not_called()


async def _run():
    return await agents.implementer_node(_state("Fix app.py:1-1"))


@pytest.mark.asyncio
async def test_invalid_then_valid_reply_succeeds_after_one_retry(monkeypatch):
    repo, prompts = _setup(monkeypatch, [BAD, GOOD])
    events = []

    async def capture(event):
        events.append(event)

    monkeypatch.setattr(agents, "emit_event", capture)
    token = agents.current_run_id.set("run-1")
    try:
        await _run()
    finally:
        agents.current_run_id.reset(token)
    assert len(prompts) == 2
    assert prompts[1].startswith(prompts[0])
    added = prompts[1].removeprefix(prompts[0])
    assert "<untrusted-data" in added
    assert "validation error" in added
    errs = [e for e in events if e.event_type == "ErrorEvent"]
    assert len(errs) == 1 and errs[0].fatal is False
    assert errs[0].error_code == "IMPLEMENTER_OUTPUT_RETRY"
    repo.update_file.assert_called_once()


@pytest.mark.asyncio
async def test_always_invalid_fails_after_limit(monkeypatch):
    repo, prompts = _setup(monkeypatch, [f"def f{i}(:\n" for i in range(10)])
    with pytest.raises(agents.PipelineAbortError) as exc:
        await _run()
    assert exc.value.error_code == "INVALID_GENERATED_CODE"
    assert len(prompts) == 1 + agents.IMPLEMENTER_OUTPUT_RETRIES
    # Each retry carries only the latest error: the prompt does not grow.
    assert len({len(p) for p in prompts[1:]}) == 1
    assert all(p.count("validation error") == 1 for p in prompts[1:])
    _assert_no_writes(repo)


@pytest.mark.asyncio
async def test_retry_refused_by_spend_cap_fails_closed(monkeypatch):
    repo, prompts = _setup(monkeypatch, [BAD, spend.SpendCapExceeded("cap")])
    with pytest.raises(agents.PipelineAbortError) as exc:
        await _run()
    assert exc.value.error_code == "SPEND_CAP_REACHED"
    assert len(prompts) == 2
    _assert_no_writes(repo)


@pytest.mark.asyncio
async def test_paused_before_retry_aborts(monkeypatch):
    repo, prompts = _setup(monkeypatch, [BAD, GOOD])
    monkeypatch.setattr(
        agents.pause, "check_run_write", lambda: "the repository is paused"
    )
    with pytest.raises(agents.PipelineAbortError) as exc:
        await _run()
    assert exc.value.error_code == "RUN_PAUSED"
    assert len(prompts) == 1
    _assert_no_writes(repo)


@pytest.mark.asyncio
async def test_cancel_before_retry_raises_run_cancelled(monkeypatch):
    repo, prompts = _setup(monkeypatch, [BAD, GOOD])
    token = agents._run_should_stop.set(lambda: True)
    try:
        with pytest.raises(agents.RunCancelled):
            await _run()
    finally:
        agents._run_should_stop.reset(token)
    assert len(prompts) == 1
    _assert_no_writes(repo)


@pytest.mark.asyncio
async def test_truncated_reply_is_not_retried(monkeypatch):
    # Too large for the output limit: the same prompt would truncate again.
    repo, prompts = _setup(
        monkeypatch, [LLMResponse("x = 2\ndef f(", finish_reason="length"), GOOD]
    )
    with pytest.raises(agents.PipelineAbortError) as exc:
        await _run()
    assert exc.value.error_code == "INVALID_GENERATED_CODE"
    assert len(prompts) == 1
    _assert_no_writes(repo)


@pytest.mark.asyncio
async def test_valid_first_reply_makes_one_call_with_unchanged_prompt(monkeypatch):
    repo, prompts = _setup(monkeypatch, [GOOD])
    events = []

    async def capture(event):
        events.append(event)

    monkeypatch.setattr(agents, "emit_event", capture)
    token = agents.current_run_id.set("run-1")
    try:
        await _run()
    finally:
        agents.current_run_id.reset(token)
    assert len(prompts) == 1
    assert "could not be used" not in prompts[0]
    assert not [e for e in events if e.event_type == "ErrorEvent"]


@pytest.mark.asyncio
async def test_refusal_is_not_retried(monkeypatch):
    # Asking again with "reply with ONLY the file" pushes against a refusal.
    repo, prompts = _setup(monkeypatch, ["I can't help with that.", GOOD])
    with pytest.raises(agents.PipelineAbortError) as exc:
        await _run()
    assert exc.value.error_code == "INVALID_GENERATED_CODE"
    assert len(prompts) == 1
    _assert_no_writes(repo)
