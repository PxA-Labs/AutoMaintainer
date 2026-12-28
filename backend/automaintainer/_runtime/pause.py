"""Pause and merge freeze (#676).

A paused repository, organization or deployment starts no run and makes no
GitHub write; a merge freeze stops only merges. The state is read at call time,
never cached, so a pause made mid-run is seen at the run's next write.

With no database or no repository id only the deployment flags apply, so
engine runs without a database are unaffected.
"""

from __future__ import annotations

import logging
import os
from contextvars import ContextVar
from typing import Optional

logger = logging.getLogger("pause")  # legacy name, kept for log filters

FROZEN = "merges are frozen"  # reason prefix: the guard maps it to MERGES_FROZEN
_COLUMNS = "paused_at, pause_reason, merges_frozen_at"
# One read: the repository row with its organization embedded (org_id is a
# NOT NULL foreign key, so PostgREST returns the organization as an object).
_SELECT = f"{_COLUMNS}, organizations({_COLUMNS})"
# The repository id of the run on this task; set by _run_pipeline.
_run_scope: ContextVar[Optional[int]] = ContextVar("pause_run_scope", default=None)


def bind_run(repository_id: Optional[int]):
    return _run_scope.set(repository_id)


def reset(token) -> None:
    _run_scope.reset(token)


def _flag(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in ("1", "true", "yes", "on")


def _reason(row: dict, what: str, for_merge: bool) -> Optional[str]:
    if row.get("paused_at"):
        return f"{what} is paused" + (
            f": {row['pause_reason']}" if row.get("pause_reason") else ""
        )
    if for_merge and row.get("merges_frozen_at"):
        return f"{FROZEN} for the {what}"
    return None


def _read(client, table: str, columns: str, key):
    data = client.table(table).select(columns).eq("id", key).limit(1).execute().data
    row = data[0] if isinstance(data, list) and data else None
    return row if isinstance(row, dict) else {}


def pause_state(
    repository_id: Optional[int], *, for_merge: bool = False
) -> Optional[str]:
    """A reason the run must not proceed, or None.

    Freeze state counts only when ``for_merge``. A failed database read is a
    reason for a merge (fail closed) and re-raises otherwise, so an entry
    point can answer 503 or retry.
    """
    if _flag("AUTOMAINTAINER_PAUSED"):
        return "the deployment is paused"
    if for_merge and _flag("AUTOMAINTAINER_MERGES_FROZEN"):
        return f"{FROZEN} for the deployment"
    if repository_id is None:
        return None
    from . import agents  # imported here: agents imports the guard, which imports this

    client = agents.get_supabase()
    if client is None:
        return None
    try:
        repo = _read(client, "repositories", _SELECT, repository_id)
    except Exception:
        if for_merge:
            logger.exception("pause state could not be read")
            return "pause state could not be read"
        raise
    if not repo:
        # A missing row says nothing about the organization's state: a merge
        # fails closed, anything else proceeds as before.
        return "pause state could not be read" if for_merge else None
    org = repo.get("organizations")
    org = org if isinstance(org, dict) else {}
    return _reason(repo, "repository", for_merge) or _reason(
        org, "organization", for_merge
    )


def check_run_write(for_merge: bool = False) -> Optional[str]:
    """``pause_state`` for the bound run. A read error blocks a merge but only
    logs for other writes: a database blip must not strand a run mid-write."""
    try:
        return pause_state(_run_scope.get(), for_merge=for_merge)
    except Exception:
        logger.warning("pause state could not be read; continuing", exc_info=True)
        return None
