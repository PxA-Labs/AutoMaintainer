"""#742: Redis calls made by the API time out instead of hanging forever."""

import subprocess
import sys
from pathlib import Path

import redis_locks

BACKEND = Path(__file__).resolve().parents[1]


def test_lock_client_has_socket_timeouts(monkeypatch):
    monkeypatch.setattr(redis_locks, "_redis_client", None)
    kwargs = redis_locks.get_redis_client().connection_pool.connection_kwargs
    assert kwargs["socket_timeout"] == 5
    assert kwargs["socket_connect_timeout"] == 5


def _celery_timeouts(module: str) -> tuple:
    """(broker socket_timeout, result-backend socket timeout) after importing
    ``module`` in a fresh process."""
    code = (
        f"import {module}\n"
        "from celery_app import celery_app as a\n"
        "print('RESULT', a.conf.broker_transport_options.get('socket_timeout'),"
        " a.conf.redis_socket_timeout)"
    )
    out = subprocess.run(
        [sys.executable, "-c", code],
        cwd=BACKEND,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    line = next(l for l in out.splitlines() if l.startswith("RESULT "))
    return tuple(line.split()[1:])


def test_api_bounds_celery_calls_but_workers_keep_defaults():
    assert _celery_timeouts("main") == ("5", "5")
    broker, backend = _celery_timeouts("tasks")
    assert broker == "None" and backend != "5"
