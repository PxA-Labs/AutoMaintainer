"""
Celery Tasks for AutoMaintainer
Durable, scalable task execution for agent runs and maintenance.

Schema dependency: cancel_agent_task() revokes the exact running Celery
task and release_repo_lock() frees the distributed lock, both of which
need the `runs` table to have a `celery_task_id` column (text, nullable)
in addition to the existing `repository_id`. If that column doesn't
exist yet, add it in a migration before deploying this.
"""

import os
import asyncio
import inspect
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional
import logging

import redis

from redis_locks import (
    acquire_repo_lock,
    release_repo_lock,
    is_heartbeat_alive,
    is_redis_available,
    write_heartbeat,
)

try:
    from celery import shared_task
    from celery.exceptions import SoftTimeLimitExceeded
    from celery.signals import task_prerun, task_postrun, task_failure, task_retry

    CELERY_AVAILABLE = True
except ImportError:
    CELERY_AVAILABLE = False

    def shared_task(*args, **kwargs):
        def decorator(fn):
            fn.delay = fn
            fn.apply_async = fn
            return fn

        if len(args) == 1 and callable(args[0]):
            return decorator(args[0])
        return decorator

    class SoftTimeLimitExceeded(Exception):
        pass

    class _MockSignal:
        def connect(self, fn):
            return fn

    task_prerun = _MockSignal()
    task_postrun = _MockSignal()
    task_failure = _MockSignal()
    task_retry = _MockSignal()

from supabase import create_client, Client

from agents import run_agent_loop, broadcast_log
from github_app import sync_installation_repositories
from observability import record_agent_run_complete
from telemetry_metrics import MetricsEmitter

logger = logging.getLogger(__name__)


def _record_run_metrics(mode: str, outcome: str, started: float) -> None:
    """agent_runs_total and agent_run_duration_seconds for a finished run.

    Never raises: a metrics problem must not change how the run ends.
    """
    try:
        record_agent_run_complete(mode, outcome, time.monotonic() - started)
    except Exception as e:
        logger.warning(f"Could not record run metrics: {e!r}")


# Supabase client for tasks (service role)
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_SERVICE_KEY = os.getenv("SUPABASE_SERVICE_KEY")

task_supabase: Client | None = None
if SUPABASE_URL and SUPABASE_SERVICE_KEY:
    task_supabase = create_client(SUPABASE_URL, SUPABASE_SERVICE_KEY)


def get_supabase() -> Client:
    """Get Supabase client, initializing if needed."""
    global task_supabase
    if task_supabase:
        return task_supabase
    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_SERVICE_KEY")
    if not url:
        raise RuntimeError("SUPABASE_URL is required for worker persistence")
    if not key:
        raise RuntimeError(
            "SUPABASE_SERVICE_KEY is required for worker persistence; "
            "anonymous keys are not supported"
        )
    task_supabase = create_client(url, key)
    return task_supabase


async def update_run_status(run_id: str, status: str, **kwargs) -> None:
    """Update run status in database."""
    sb = get_supabase()
    update_data = {
        "status": status,
        "updated_at": datetime.utcnow().isoformat(),
        **kwargs,
    }
    if status == "running" and "started_at" not in kwargs:
        update_data["started_at"] = datetime.utcnow().isoformat()
    if status in ("completed", "failed", "cancelled"):
        update_data["completed_at"] = datetime.utcnow().isoformat()

    try:
        await asyncio.to_thread(
            lambda: sb.table("runs").update(update_data).eq("id", run_id).execute()
        )
    except Exception as e:
        logger.error(f"Failed to update run {run_id} status: {e}")


async def log_run_event(
    run_id: str,
    org_id: str,
    agent_name: str,
    message: str,
    log_type: str = "message",
    color: str = "text-zinc-400",
    metadata: dict = None,
) -> None:
    """Log an event for a run."""
    sb = get_supabase()
    try:
        await asyncio.to_thread(
            lambda: sb.table("logs")
            .insert(
                {
                    "run_id": run_id,
                    "org_id": org_id,
                    "agent_name": agent_name,
                    "log_type": log_type,
                    "message": message,
                    "color": color,
                    "metadata": metadata or {},
                }
            )
            .execute()
        )
    except Exception as e:
        logger.error(f"Failed to log event for run {run_id}: {e}")


async def record_usage_event(
    org_id: str,
    event_type: str,
    user_id: str = None,
    run_id: str = None,
    quantity: int = 1,
    unit: str = "count",
    estimated_cost_cents: int = 0,
    metadata: dict = None,
    model_used: str = None,
) -> None:
    """Record a usage event for billing."""
    sb = get_supabase()
    try:
        await asyncio.to_thread(
            lambda: sb.table("usage_events")
            .insert(
                {
                    "org_id": org_id,
                    "user_id": user_id,
                    "run_id": run_id,
                    "event_type": event_type,
                    "quantity": quantity,
                    "unit": unit,
                    "estimated_cost_cents": estimated_cost_cents,
                    "metadata": metadata or {},
                    "model_used": model_used,
                    "provider": "groq",
                }
            )
            .execute()
        )
    except Exception as e:
        logger.error(f"Failed to record usage event: {e}")


# Errors meaning "infrastructure was briefly unreachable", not "this run is
# broken". Only these are retried, and only before the run has produced
# any side effect (see _execute_agent_run).
TRANSIENT_INFRA_ERRORS: tuple = (
    redis.exceptions.ConnectionError,
    redis.exceptions.TimeoutError,
    ConnectionError,
)
try:  # Supabase talks HTTP through httpx; its transport errors are transient too.
    import httpx

    TRANSIENT_INFRA_ERRORS += (httpx.TransportError,)
except ImportError:  # pragma: no cover - httpx ships with supabase
    pass

# Run states after which a (re)delivered task must do nothing.
TERMINAL_RUN_STATUSES = frozenset({"completed", "failed", "cancelled"})

TRANSIENT_MAX_RETRIES = 3

# Waiting for a busy repository lock: retry every LOCK_WAIT_COUNTDOWN s,
# at most LOCK_WAIT_MAX_RETRIES times (~30 min, the lock's own TTL).
LOCK_WAIT_COUNTDOWN = 30
LOCK_WAIT_MAX_RETRIES = 60
# Heartbeat TTL written while waiting for the lock, so cleanup_stale_runs
# doesn't reap a run that is merely queued behind another one. Generous
# to absorb broker/ETA delays between retries.
LOCK_WAIT_HEARTBEAT_TTL = 300


def _fetch_run_status(run_id: str) -> Optional[str]:
    """Return the run's current DB status, or None if the row doesn't exist."""
    result = get_supabase().table("runs").select("status").eq("id", run_id).execute()
    rows = result.data or []
    if isinstance(rows, dict):
        rows = [rows]
    return rows[0].get("status") if rows else None


def _agent_loop_kwargs(**kwargs) -> dict:
    """
    Drop keyword arguments run_agent_loop doesn't accept (yet).

    github_installation_id is passed through so runs can act with the
    installation's credentials, and repository_id so the run's clone is keyed
    like the IDE routes key it; older run_agent_loop signatures don't take
    them, so filter by signature rather than risk a TypeError mid-task.
    """
    try:
        params = inspect.signature(run_agent_loop).parameters
    except (TypeError, ValueError):
        return kwargs
    if any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return kwargs
    return {k: v for k, v in kwargs.items() if k in params}


@shared_task(
    bind=True,
    name="tasks.run_agent_loop_task",
    queue="agent_runs",
    soft_time_limit=1800,  # 30 minutes soft limit
    time_limit=1920,  # 32 minutes hard limit
    # Deliberately no autoretry_for: a blanket retry re-ran the whole agent
    # graph (duplicate issues, branches and PRs) and even retried 30-minute
    # timeouts. _execute_agent_run retries explicitly, and only for
    # transient infrastructure errors raised before any side effect.
    max_retries=TRANSIENT_MAX_RETRIES,
    default_retry_delay=30,
)
def run_agent_loop_task(
    self,
    run_id: str,
    repo_name: str,
    org_id: str,
    user_id: str,
    repository_id: int,
    github_installation_id: int,
    target_issue_number: Optional[int] = None,
    mode: str = "autonomous",
    trigger_login: Optional[str] = None,
    trigger_source: Optional[str] = None,
    trigger_github_id: Optional[int] = None,
    transient_retries: int = 0,
):
    """
    Celery task to run the agent loop.
    This replaces the in-memory asyncio.Task approach.

    ``trigger_github_id`` / ``trigger_login`` / ``trigger_source``: the
    numeric GitHub user id of whoever started the run, the login stored with
    it and how (``api``), for the trusted-trigger merge gate (trust.py),
    which decides by the id. A message without an id (queued by an older
    API) still runs, but is never merged automatically.
    """
    return _execute_agent_run(
        self,
        run_id=run_id,
        repo_name=repo_name,
        org_id=org_id,
        user_id=user_id,
        repository_id=repository_id,
        github_installation_id=github_installation_id,
        target_issue_number=target_issue_number,
        mode=mode,
        trigger_login=trigger_login,
        trigger_source=trigger_source,
        trigger_github_id=trigger_github_id,
        transient_retries=transient_retries,
    )


def _execute_agent_run(
    task,
    run_id: str,
    repo_name: str,
    org_id: str,
    user_id: str,
    repository_id: int,
    github_installation_id: int,
    target_issue_number: Optional[int] = None,
    mode: str = "autonomous",
    trigger_login: Optional[str] = None,
    trigger_source: Optional[str] = None,
    trigger_github_id: Optional[int] = None,
    transient_retries: int = 0,
):
    """
    Body of run_agent_loop_task. Takes the bound Celery task explicitly so
    it can be unit-tested with or without Celery installed.

    Delivery is at-least-once (task_acks_late + task_reject_on_worker_lost),
    so this must be safe to execute more than once for the same run_id:
    - a run already in a terminal state is skipped;
    - the repo lock is re-entrant for the same run_id;
    - nothing after the first side effect is ever retried.
    """
    # --- Phase 1: preconditions. No side effects yet, so transient
    # infrastructure errors here can be retried safely.
    try:
        status = _fetch_run_status(run_id)
        if status is None or status in TERMINAL_RUN_STATUSES:
            logger.info(f"Run {run_id} is {status or 'missing'}; skipping delivery")
            return {"status": status or "missing", "skipped": True}

        # Distributed lock: refuse to run if another run already owns this
        # repository. Retrying (instead of failing) means a queued run waits
        # its turn rather than erroring out.
        lock_acquired = acquire_repo_lock(repository_id, run_id)
    except TRANSIENT_INFRA_ERRORS as e:
        logger.warning(f"Transient error before run {run_id} started: {e!r}")
        if transient_retries >= TRANSIENT_MAX_RETRIES:
            asyncio.run(
                update_run_status(
                    run_id, "failed", error_message=f"Infrastructure error: {e!r}"
                )
            )
            raise
        # Counted apart from lock waits, which share Celery's request.retries.
        raise task.retry(
            exc=e,
            countdown=min(30 * 2**transient_retries, 300),
            max_retries=LOCK_WAIT_MAX_RETRIES + TRANSIENT_MAX_RETRIES,
            args=(),  # every argument goes in kwargs; callers enqueue some positionally
            kwargs=dict(
                run_id=run_id,
                repo_name=repo_name,
                org_id=org_id,
                user_id=user_id,
                repository_id=repository_id,
                github_installation_id=github_installation_id,
                target_issue_number=target_issue_number,
                mode=mode,
                trigger_login=trigger_login,
                trigger_source=trigger_source,
                trigger_github_id=trigger_github_id,
                transient_retries=transient_retries + 1,
            ),
        )

    if not lock_acquired:
        if task.request.retries >= LOCK_WAIT_MAX_RETRIES:
            # Out of patience: record a terminal state instead of leaving
            # the row 'queued' forever.
            msg = "Repository is busy with another run; gave up waiting"
            asyncio.run(update_run_status(run_id, "failed", error_message=msg))
            return {"status": "failed", "error": msg}
        logger.info(
            f"Repo {repo_name} (id={repository_id}) is locked by another run; "
            f"retrying run {run_id} later"
        )
        # Keep the waiting run visibly alive for cleanup_stale_runs.
        write_heartbeat(run_id, ttl_seconds=LOCK_WAIT_HEARTBEAT_TTL)
        raise task.retry(
            countdown=LOCK_WAIT_COUNTDOWN, max_retries=LOCK_WAIT_MAX_RETRIES
        )

    # --- Phase 2: from here on the run has side effects (DB rows, GitHub
    # issues/branches/PRs). Every failure is terminal; never retry.

    # Heartbeat thread: proves this specific task is alive in near-real-time,
    # independent of how often the agent loop itself writes to the DB.
    # cleanup_stale_runs checks this Redis key before reaping a run.
    heartbeat_stop = threading.Event()

    def _heartbeat_loop():
        while not heartbeat_stop.wait(20):
            write_heartbeat(run_id)

    write_heartbeat(run_id)
    heartbeat_thread = threading.Thread(target=_heartbeat_loop, daemon=True)
    heartbeat_thread.start()

    # Create new event loop for this task
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    # Run metrics (agent_runs_total, agent_run_duration_seconds): counted
    # once per run that got past the lock, with the outcome set below. A run
    # that ends without reaching one of them (an exception that is not an
    # Exception) counts as failed. Its duration starts here, so time spent
    # queued or waiting for the lock is not included.
    started = time.monotonic()
    outcome = "failed"

    try:
        logger.info(f"Starting agent run {run_id} for repo {repo_name}")

        # Update status to running, and record the Celery task id so
        # cancel_agent_task() can later call control.revoke() on the
        # exact task, not just flip a DB flag.
        loop.run_until_complete(
            update_run_status(run_id, "running", celery_task_id=task.request.id)
        )

        # Record usage event
        loop.run_until_complete(
            record_usage_event(
                org_id=org_id,
                user_id=user_id,
                run_id=run_id,
                event_type="agent_run_started",
                metadata={"repo_name": repo_name, "mode": mode},
            )
        )

        # Log start
        loop.run_until_complete(
            log_run_event(
                run_id=run_id,
                org_id=org_id,
                agent_name="System",
                message=f"Agent loop started for {repo_name} (mode: {mode})",
                color="text-emerald-500",
            )
        )

        # Run the actual agent loop
        # The run_agent_loop function from agents.py handles the LangGraph execution
        result = loop.run_until_complete(
            run_agent_loop(
                **_agent_loop_kwargs(
                    repo_name=repo_name,
                    target_issue=target_issue_number,
                    run_id=run_id,
                    github_installation_id=github_installation_id,
                    repository_id=repository_id,
                    trigger_login=trigger_login,
                    trigger_source=trigger_source,
                    trigger_github_id=trigger_github_id,
                    # Records each TelemetryEvent's tokens and estimated
                    # cost, then forwards it to the Supabase emitter the
                    # engine would use without one.
                    emitter=MetricsEmitter(),
                )
            )
        )

        # Guard against legacy/None returns so status handling never crashes
        if not isinstance(result, dict):
            result = {
                "status": "failed",
                "error": f"Agent loop returned invalid result: {result!r}",
            }

        cost_micro = result.get("estimated_cost_microusd", 0)
        cost_cents, cost_usd = -(-cost_micro // 10_000), cost_micro / 1_000_000

        # Update status based on result
        outcome = result.get("status")
        if outcome not in ("completed", "cancelled"):
            outcome = "failed"
        if result.get("status") == "completed":
            loop.run_until_complete(
                update_run_status(
                    run_id,
                    "completed",
                    result_summary=result.get("summary"),
                    github_issue_number=result.get("issue_number"),
                    github_pr_number=result.get("pr_number"),
                    github_branch_name=result.get("branch_name"),
                    github_commit_sha=result.get("commit_sha"),
                )
            )

            loop.run_until_complete(
                record_usage_event(
                    org_id=org_id,
                    user_id=user_id,
                    run_id=run_id,
                    event_type="agent_run_completed",
                    estimated_cost_cents=cost_cents,
                    metadata={"repo_name": repo_name, "estimated_cost_usd": cost_usd},
                )
            )

            loop.run_until_complete(
                log_run_event(
                    run_id=run_id,
                    org_id=org_id,
                    agent_name="System",
                    message="Agent loop completed successfully",
                    color="text-emerald-500",
                )
            )
        elif result.get("status") == "cancelled":
            # Stopped by its engine (cancel_run_task, #186): keep the
            # ``cancelled`` status rather than overwrite it with ``failed``.
            loop.run_until_complete(
                update_run_status(
                    run_id, "cancelled", error_message="Cancelled by user"
                )
            )
        else:
            error_msg = result.get("error", "Unknown error")
            loop.run_until_complete(
                update_run_status(run_id, "failed", error_message=error_msg)
            )

            loop.run_until_complete(
                record_usage_event(
                    org_id=org_id,
                    user_id=user_id,
                    run_id=run_id,
                    event_type="agent_run_failed",
                    estimated_cost_cents=cost_cents,
                    metadata={
                        "repo_name": repo_name,
                        "error": error_msg,
                        "estimated_cost_usd": cost_usd,
                    },
                )
            )

            loop.run_until_complete(
                log_run_event(
                    run_id=run_id,
                    org_id=org_id,
                    agent_name="System",
                    message=f"Agent loop failed: {error_msg}",
                    color="text-red-500",
                )
            )

        return result

    except SoftTimeLimitExceeded:
        # Stored as "failed" (runs.status has no timeout value), measured
        # as "timeout".
        outcome = "timeout"
        logger.warning(f"Run {run_id} exceeded soft time limit")
        loop.run_until_complete(
            update_run_status(
                run_id, "failed", error_message="Execution timeout (30 minutes)"
            )
        )
        loop.run_until_complete(
            log_run_event(
                run_id=run_id,
                org_id=org_id,
                agent_name="System",
                message="Agent loop timed out after 30 minutes",
                color="text-red-500",
            )
        )
        # Terminal: re-raised for visibility only; nothing retries it.
        raise

    except Exception as e:
        logger.exception(f"Run {run_id} failed with exception: {e}")
        loop.run_until_complete(
            update_run_status(run_id, "failed", error_message=str(e))
        )
        loop.run_until_complete(
            log_run_event(
                run_id=run_id,
                org_id=org_id,
                agent_name="System",
                message=f"Agent loop crashed: {str(e)}",
                color="text-red-500",
            )
        )
        raise

    finally:
        _record_run_metrics(mode, outcome, started)
        heartbeat_stop.set()
        heartbeat_thread.join(timeout=2)
        release_repo_lock(repository_id, run_id)
        loop.close()


# A queued run has no heartbeat until a worker starts it, and with every
# worker slot busy on 30-minute runs it can wait well past the 10-minute rule.
# shortcut: a fixed 2 hours fits a short queue; tie it to queue length if runs
# ever wait longer.
QUEUED_RUN_MAX_WAIT = timedelta(hours=2)


def _waiting_in_queue(run: dict) -> bool:
    """True for a queued run younger than QUEUED_RUN_MAX_WAIT."""
    if run.get("status") != "queued" or not run.get("queued_at"):
        return False
    queued_at = datetime.fromisoformat(run["queued_at"].replace("Z", "+00:00"))
    if queued_at.tzinfo is None:
        queued_at = queued_at.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) - queued_at < QUEUED_RUN_MAX_WAIT


@shared_task(
    bind=True,
    name="tasks.cleanup_stale_runs",
    queue="maintenance",
    soft_time_limit=300,
)
def cleanup_stale_runs(self):
    """
    Periodic task to clean up runs stuck in 'running' or 'queued' state.

    A run is stale only if BOTH its DB row hasn't been updated in 10+
    minutes AND its Redis heartbeat has expired. The agent loop doesn't
    touch updated_at mid-run, so the timestamp alone would kill healthy
    long runs; the heartbeat is the real liveness signal. Reaped runs are
    marked failed, their Celery task is revoked and their repo lock freed.
    """
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    try:
        sb = get_supabase()
        cutoff = (datetime.utcnow() - timedelta(minutes=10)).isoformat()

        # Candidates: old by DB timestamp...
        result = loop.run_until_complete(
            asyncio.to_thread(
                lambda: sb.table("runs")
                .select(
                    "id, org_id, repo_name, repository_id, celery_task_id, status, queued_at"
                )
                .in_("status", ["running", "queued"])
                .lt("updated_at", cutoff)
                .execute()
            )
        )

        # ...and with no live heartbeat. is_heartbeat_alive() returns True
        # when Redis is unreachable, so an outage never reaps runs.
        stale_runs = [
            r
            for r in (result.data or [])
            if not _waiting_in_queue(r) and not is_heartbeat_alive(r["id"])
        ]
        cleaned = 0

        for run in stale_runs:
            run_id = run["id"]
            org_id = run["org_id"]
            repo_name = run.get("repo_name", "unknown")

            logger.info(f"Cleaning up stale run {run_id} for {repo_name}")

            # Stop the task if a worker is somehow still executing it, so a
            # zombie can't keep producing side effects for a 'failed' run.
            celery_task_id = run.get("celery_task_id")
            if celery_task_id:
                try:
                    from celery_app import celery_app  # avoid circular import

                    celery_app.control.revoke(
                        celery_task_id, terminate=True, signal="SIGTERM"
                    )
                except Exception as e:
                    logger.warning(f"Failed to revoke task for run {run_id}: {e}")

            loop.run_until_complete(
                update_run_status(
                    run_id,
                    "failed",
                    error_message="Stale run cleaned up (no heartbeat for 10+ minutes)",
                )
            )

            loop.run_until_complete(
                log_run_event(
                    run_id=run_id,
                    org_id=org_id,
                    agent_name="System",
                    message="Run marked as failed: stale (no updates for 10+ minutes)",
                    color="text-amber-500",
                )
            )

            # Free the repo lock so queued runs for this repo can proceed.
            # Owner-checked: a no-op unless this run still holds it.
            if run.get("repository_id") is not None:
                try:
                    release_repo_lock(run["repository_id"], run_id)
                except Exception as e:
                    logger.warning(f"Failed to release lock for run {run_id}: {e}")

            cleaned += 1

        logger.info(f"Cleaned up {cleaned} stale runs")
        return {"cleaned": cleaned, "run_ids": [r["id"] for r in stale_runs]}

    except Exception as e:
        logger.exception(f"Cleanup stale runs failed: {e}")
        raise
    finally:
        loop.close()


@shared_task(
    bind=True,
    name="tasks.sync_repositories",
    queue="github_sync",
    soft_time_limit=600,
)
def sync_repositories(self):
    """
    Periodic task to sync repositories from GitHub for all active installations.
    """
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    try:
        sb = get_supabase()

        # Get all active installations
        result = loop.run_until_complete(
            asyncio.to_thread(
                lambda: sb.table("github_installations")
                .select("id, org_id, account_login")
                .is_("suspended_at", "null")
                .execute()
            )
        )

        installations = result.data or []
        repositories_synced = 0
        errors = []

        for install in installations:
            installation_id = install["id"]
            account_login = install["account_login"]
            try:
                synced = loop.run_until_complete(
                    sync_installation_repositories(
                        sb, installation_id, install["org_id"]
                    )
                )
                repositories_synced += synced
                logger.info(
                    "Synced %s repositories for installation %s (%s)",
                    synced,
                    installation_id,
                    account_login,
                )
            except Exception as exc:
                logger.exception(
                    "Failed to sync installation %s (%s)",
                    installation_id,
                    account_login,
                )
                errors.append(
                    {
                        "installation_id": installation_id,
                        "account_login": account_login,
                        "error": str(exc),
                    }
                )

        return {
            "installations_processed": len(installations),
            "repositories_synced": repositories_synced,
            "errors": errors,
        }

    except Exception as e:
        logger.exception(f"Sync repositories failed: {e}")
        raise
    finally:
        loop.close()


@shared_task(
    bind=True,
    name="tasks.cancel_run_task",
    queue="agent_runs",
)
def cancel_run_task(self, run_id: str):
    """
    Cancel a running agent run by updating its status.
    The agent loop should check status periodically and exit gracefully.
    """
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    try:
        sb = get_supabase()

        # Get run details, including the fields needed to actually stop
        # the worker (celery_task_id) and free the repo lock (repository_id)
        result = loop.run_until_complete(
            asyncio.to_thread(
                lambda: sb.table("runs")
                .select("org_id, status, repository_id, celery_task_id")
                .eq("id", run_id)
                .single()
                .execute()
            )
        )

        if not result.data:
            return {"success": False, "error": "Run not found"}

        run = result.data
        if run["status"] not in ("queued", "running"):
            return {
                "success": False,
                "error": f"Run not cancellable (status: {run['status']})",
            }

        # Actually stop the Celery worker task, not just flag the DB.
        # SIGTERM lets the task's `finally` block run (lock release,
        # heartbeat thread stop) before the process is recycled.
        # A run executing in this very process (eager mode, or a worker that
        # also serves cancel requests) is stopped by its engine at the next
        # node boundary, ending it ``cancelled`` with RUN_CANCELLED (#186).
        # Other processes are reached by the revoke below.
        from automaintainer.engine import cancel_active_run

        cancel_active_run(run_id)

        celery_task_id = run.get("celery_task_id")
        if celery_task_id:
            from celery_app import celery_app  # local import avoids circular import

            celery_app.control.revoke(celery_task_id, terminate=True, signal="SIGTERM")

        # Update status
        loop.run_until_complete(
            update_run_status(run_id, "cancelled", error_message="Cancelled by user")
        )

        loop.run_until_complete(
            log_run_event(
                run_id=run_id,
                org_id=run["org_id"],
                agent_name="System",
                message="Run cancelled by user",
                color="text-amber-500",
            )
        )

        # Free the repo lock immediately rather than waiting for the
        # terminated task's own `finally` block, which may not run
        # reliably under a hard SIGTERM.
        if run.get("repository_id"):
            release_repo_lock(run["repository_id"], run_id)

        return {"success": True}

    except Exception as e:
        logger.exception(f"Cancel run failed: {e}")
        return {"success": False, "error": str(e)}
    finally:
        loop.close()


def start_agent_task(run_id: str, config_payload: dict) -> dict:
    """
    Entry point matching the Epic #158 spec: start_agent_task(run_id, config_payload).

    config_payload is expected to contain: repo_name, org_id, user_id,
    repository_id, github_installation_id, and optionally
    target_issue_number, mode, trigger_github_id (the caller's GitHub user
    id), trigger_login (the login stored with it) and trigger_source.

    Decoupling from the FastAPI handler: when Redis is configured and
    reachable, this enqueues onto the agent_runs queue and returns
    immediately with a task_id -- the actual agent loop executes in a
    separate Celery worker process. When Redis is NOT configured (local
    single-process dev), it falls back to calling the same task function
    directly, which Celery executes eagerly in-process with zero queue
    overhead, so `/start` still works without standing up Redis.
    """
    kwargs = dict(
        run_id=run_id,
        repo_name=config_payload["repo_name"],
        org_id=config_payload["org_id"],
        user_id=config_payload["user_id"],
        repository_id=config_payload["repository_id"],
        github_installation_id=config_payload["github_installation_id"],
        target_issue_number=config_payload.get("target_issue_number"),
        mode=config_payload.get("mode", "autonomous"),
        trigger_login=config_payload.get("trigger_login"),
        trigger_source=config_payload.get("trigger_source"),
        trigger_github_id=config_payload.get("trigger_github_id"),
    )

    if CELERY_AVAILABLE and is_redis_available():
        async_result = run_agent_loop_task.delay(**kwargs)
        return {"success": True, "queued": True, "task_id": async_result.id}

    # Zero-overhead fallback: calling the task object directly (instead of
    # .delay()) runs it synchronously in this process -- no broker needed.
    result = run_agent_loop_task(**kwargs)
    return {"success": True, "queued": False, "result": result}


def cancel_agent_task(run_id: str) -> dict:
    """
    Entry point matching the Epic #158 spec: cancel_agent_task(run_id).
    Thin wrapper -- cancel_run_task already does the real work (revoke
    the Celery task, update DB status to 'cancelled', release the lock).
    Kept as a separate name so callers can depend on the spec's exact
    function name without caring whether cancellation is itself a task.
    """
    return cancel_run_task(run_id)


# Celery signal handlers for monitoring


@task_prerun.connect
def task_prerun_handler(
    sender=None, task_id=None, task=None, args=None, kwargs=None, **kwds
):
    logger.info(f"Task started: {task.name}[{task_id}]")


@task_postrun.connect
def task_postrun_handler(
    sender=None,
    task_id=None,
    task=None,
    args=None,
    kwargs=None,
    retval=None,
    state=None,
    **kwds,
):
    logger.info(f"Task finished: {task.name}[{task_id}] state={state}")


@task_failure.connect
def task_failure_handler(
    sender=None, task_id=None, exception=None, traceback=None, einfo=None, **kwds
):
    logger.error(f"Task failed: {sender.name}[{task_id}] - {exception}")


@task_retry.connect
def task_retry_handler(sender=None, task_id=None, reason=None, einfo=None, **kwds):
    logger.warning(f"Task retry: {sender.name}[{task_id}] - {reason}")
