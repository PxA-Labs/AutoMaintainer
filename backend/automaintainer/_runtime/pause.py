"""Pause and merge freeze (#676).

A paused repository, organization or deployment starts no run and makes no
GitHub write; a merge freeze stops only merges. The state is read at call time,
never cached, so a pause made mid-run is seen at the run's next write.

With no database (DATABASE_WORKER_URL unset) or no repository id only the
deployment flags apply, so engine runs without a database are unaffected.
"""

from __future__ import annotations

import functools
import logging
import os
from contextvars import ContextVar
from typing import Optional

from . import db

logger = logging.getLogger("pause")  # legacy name, kept for log filters

FROZEN = "merges are frozen"  # reason prefix: the guard maps it to MERGES_FROZEN
# One read: the repository row with its organization as a nested object.
_SELECT = """
SELECT r.paused_at, r.pause_reason, r.merges_frozen_at,
       json_build_object('paused_at', o.paused_at,
                         'pause_reason', o.pause_reason,
                         'merges_frozen_at', o.merges_frozen_at) AS organizations
FROM repositories r JOIN organizations o ON o.id = r.org_id
WHERE r.id = %s
"""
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


@functools.lru_cache(maxsize=1)
def _warn_no_database() -> None:
    logger.warning(
        "SUPABASE_URL is set but DATABASE_WORKER_URL is not: repository and"
        " organization pauses are not enforced (see backend/.env.example)"
    )


def _read(repository_id: int) -> Optional[dict]:
    """The repository's pause columns with its organization's ({} if no such
    repository), or None when no database is configured."""
    if not os.getenv("DATABASE_WORKER_URL"):
        # shortcut: transition to RDS (ADR 0001); drop this warning at cutover
        if os.getenv("SUPABASE_URL"):
            _warn_no_database()
        return None
    with db.as_service() as cur:
        cur.execute(_SELECT, (repository_id,))
        return cur.fetchone() or {}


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
    try:
        repo = _read(repository_id)
    except Exception:
        if for_merge:
            logger.exception("pause state could not be read")
            return "pause state could not be read"
        raise
    if repo is None:
        return None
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
