"""Direct PostgreSQL access, replacing supabase-py (ADR 0001, phase 2).

The database is prepared by scripts/db-migrate/postgres_bootstrap.sql, which
creates two login roles that own nothing:

- ``as_user(user_id)``: the API acting for a signed-in user. Logs in with
  DATABASE_API_URL as role ``authenticated`` and sets app.user_id for the
  transaction, so row level security limits it to that user's orgs.
- ``as_service()``: work that spans orgs or that no client may do (workers,
  webhooks, the API's privileged writes). Logs in with DATABASE_WORKER_URL as
  ``service_role``, which bypasses row level security: filter by org_id.

Both yield a cursor whose rows are dicts, in one transaction that commits when
the block ends and rolls back if it raises. The calls are blocking; from async
code run them in asyncio.to_thread, as the supabase-py calls are today.
"""

import os
import threading
from contextlib import contextmanager

_pools = {}
_lock = threading.Lock()


def _pool(env: str, role: str):
    with _lock:
        if env not in _pools:
            url = os.environ.get(env)
            if not url:
                raise RuntimeError(f"{env} is not set")
            from psycopg2.pool import ThreadedConnectionPool

            # The role is set here, not left to the URL, so a connection can
            # never run as the login role's own (empty) privileges by mistake.
            _pools[env] = ThreadedConnectionPool(
                1,
                10,  # shortcut: fixed size; make it configurable if a load test needs more
                url,
                options=f"-c role={role}",
            )
        return _pools[env]


@contextmanager
def _transaction(env: str, role: str, user_id=None):
    from psycopg2.extras import RealDictCursor

    pool = _pool(env, role)
    conn = pool.getconn()
    broken = False
    try:
        with conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
            if user_id is not None:
                cur.execute(
                    "SELECT set_config('app.user_id', %s, true)", (str(user_id),)
                )
            yield cur
    except Exception:
        broken = bool(conn.closed)
        raise
    finally:
        pool.putconn(conn, close=broken)


def as_user(user_id):
    """A transaction acting for ``user_id``, under row level security."""
    if not user_id:
        raise ValueError("as_user needs the signed-in user's id")
    return _transaction("DATABASE_API_URL", "authenticated", user_id)


def as_service():
    """A transaction as service_role, which bypasses row level security."""
    return _transaction("DATABASE_WORKER_URL", "service_role")
