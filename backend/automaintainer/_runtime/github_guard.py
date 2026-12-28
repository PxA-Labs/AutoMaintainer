"""The one gate every GitHub write in the agent pipeline passes through (#677).

Hardline actions are refused whatever the repository settings say; an unknown
action fails closed. A refusal is a ``PipelineAbortError`` so the run fails
cleanly (``run_agent_loop`` and the merge audit already handle it). Call it
before, and outside, any ``try/except Exception`` at the write site.
"""

from __future__ import annotations

from typing import NoReturn, Optional

from . import change_limits, pause

CREATE_BRANCH = "create_branch"
COMMIT_FILE = "commit_file"
CREATE_ISSUE = "create_issue"
COMMENT = "comment"
EDIT_PR = "edit_pr"
LABEL_PR = "label_pr"
CONVERT_TO_DRAFT = "convert_to_draft"
CREATE_PULL = "create_pull"
CREATE_STATUS = "create_status"
REQUEST_REVIEW = "request_review"
MERGE_PR = "merge_pr"
# Closing an issue is allowed only for an issue the agent opened.
CLOSE_ISSUE = "close_issue"

FORCE_PUSH = "force_push"
DELETE_BRANCH = "delete_branch"
EDIT_BRANCH_PROTECTION = "edit_branch_protection"
HARDLINE_ACTIONS = frozenset({FORCE_PUSH, DELETE_BRANCH, EDIT_BRANCH_PROTECTION})

_ALLOWED = frozenset(
    {
        CREATE_BRANCH,
        COMMIT_FILE,
        CREATE_ISSUE,
        COMMENT,
        EDIT_PR,
        LABEL_PR,
        CONVERT_TO_DRAFT,
        CREATE_PULL,
        CREATE_STATUS,
        REQUEST_REVIEW,
        MERGE_PR,
    }
)


def _abort(message: str, code: str = "HARDLINE_ACTION") -> NoReturn:
    # Imported here: agents imports this module, so a top-level import cycles.
    from .agents import AgentPhase, PipelineAbortError

    raise PipelineAbortError(code, message, AgentPhase.SYSTEM)


def check_write(
    action: str,
    *,
    repo: Optional[str] = None,
    path: Optional[str] = None,
    agent_opened: Optional[bool] = None,
    run_id: Optional[str] = None,
) -> None:
    """Raise unless ``action`` is an allowed GitHub write."""
    if action in HARDLINE_ACTIONS:
        _abort(f"The hardline action `{action}` is never allowed.")
    if action == CLOSE_ISSUE:
        if agent_opened is not True:
            _abort("Only an issue the agent opened may be closed.")
    elif action == COMMIT_FILE and path and change_limits.is_hardline(path):
        _abort(f"`{path}` is a hardline path and may not be committed.")
    elif action not in _ALLOWED:
        _abort(f"Unknown GitHub write action `{action}`.")
    reason = pause.check_run_write(False)
    if reason:
        _abort(f"Run paused: {reason}.", "RUN_PAUSED")
    if action == MERGE_PR:
        reason = pause.check_run_write(True)
        if reason:
            _abort(f"Merge refused: {reason}.", "MERGES_FROZEN")
