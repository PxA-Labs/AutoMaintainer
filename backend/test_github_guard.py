"""The GitHub write guard (#677): hardline actions are refused, unknown
actions fail closed, and a guard refusal is not swallowed by a call site."""

from unittest.mock import MagicMock

import pytest

import agents
from automaintainer._runtime import github_guard as guard
from automaintainer._runtime.agents import PipelineAbortError
from test_agent_decisions import REJECT_JSON, _pm_state, _scripted_llm

ALLOWED = [
    guard.CREATE_BRANCH,
    guard.COMMIT_FILE,
    guard.CREATE_ISSUE,
    guard.COMMENT,
    guard.EDIT_PR,
    guard.LABEL_PR,
    guard.CONVERT_TO_DRAFT,
    guard.CREATE_PULL,
    guard.CREATE_STATUS,
    guard.REQUEST_REVIEW,
    guard.MERGE_PR,
]


@pytest.mark.parametrize(
    "action",
    [guard.FORCE_PUSH, guard.DELETE_BRANCH, guard.EDIT_BRANCH_PROTECTION],
)
def test_hardline_action_is_refused(action):
    assert action in guard.HARDLINE_ACTIONS
    with pytest.raises(PipelineAbortError) as caught:
        guard.check_write(action, repo="o/r")
    assert caught.value.error_code == "HARDLINE_ACTION"


@pytest.mark.parametrize("agent_opened", [False, None])
def test_closing_a_human_opened_issue_is_refused(agent_opened):
    with pytest.raises(PipelineAbortError) as caught:
        guard.check_write(guard.CLOSE_ISSUE, agent_opened=agent_opened)
    assert caught.value.error_code == "HARDLINE_ACTION"


def test_closing_an_agent_opened_issue_is_allowed():
    guard.check_write(guard.CLOSE_ISSUE, agent_opened=True)


@pytest.mark.parametrize("action", ALLOWED)
def test_allowed_write_actions_pass(action):
    guard.check_write(action, repo="o/r", path="app.py")


def test_unknown_action_fails_closed():
    with pytest.raises(PipelineAbortError):
        guard.check_write("commit_fle")


def test_committing_a_hardline_path_is_refused():
    with pytest.raises(PipelineAbortError) as caught:
        guard.check_write(guard.COMMIT_FILE, path=".github/workflows/ci.yml")
    assert caught.value.error_code == "HARDLINE_ACTION"


async def test_pm_close_guard_is_not_swallowed(monkeypatch):
    monkeypatch.setattr(agents, "supabase", None)
    gh_repo = MagicMock()
    monkeypatch.setattr(
        agents, "gh", MagicMock(get_repo=MagicMock(return_value=gh_repo))
    )
    monkeypatch.setattr(agents, "run_llm_with_tools", _scripted_llm([REJECT_JSON], []))
    events = []

    async def capture(event):
        events.append(event)

    monkeypatch.setattr(agents, "emit_event", capture)

    def refuse_close(action, **kwargs):
        if action == guard.CLOSE_ISSUE:
            raise PipelineAbortError("HARDLINE_ACTION", "refused")

    monkeypatch.setattr(guard, "check_write", refuse_close)
    token = agents.current_run_id.set("run-1")
    try:
        with pytest.raises(PipelineAbortError):
            await agents.pm_node(_pm_state())
    finally:
        agents.current_run_id.reset(token)

    gh_repo.get_issue.return_value.edit.assert_not_called()
    assert not any(
        getattr(e, "error_code", None) == "COMMENT_ISSUE_FAILED" for e in events
    )


def test_merge_pr_checks_the_guard_first(monkeypatch):
    def refuse(action, **kwargs):
        raise PipelineAbortError("HARDLINE_ACTION", "frozen")

    monkeypatch.setattr(guard, "check_write", refuse)
    pr = MagicMock()
    with pytest.raises(PipelineAbortError) as caught:
        agents._merge_pr(pr, 5, "a" * 40)
    pr.merge.assert_not_called()
    assert caught.value.error_code != "MERGE_FAILED"
