"""Per-run and per-organization LLM spend caps that fail closed (#675).

A call first reserves its estimated cost (reserve) and settles to the
estimated actual cost afterwards (settle). Both caps live in Redis counters
shared by all workers; one Lua script checks and increments them atomically.
Costs are ESTIMATES in micro-USD, not a bill. With no cap set nothing here
touches Redis.
"""

import json
import logging
import math
import os
import threading
from contextvars import ContextVar
from datetime import datetime, timezone
from functools import lru_cache
from typing import Optional

import redis

from automaintainer.context import active_config

from .redis_locks import REDIS_URL

logger = logging.getLogger(__name__)

# USD per million tokens (= micro-USD per token). Copied from
# evals/e2e/pricing.py:18-21 and observability.py:301: Groq's earlier public
# list prices, UNCONFIRMED (not verifiable on 2026-11-18). The runtime must
# not import evals/. LLM_PRICES_JSON (same shape) adds or replaces models.
DEFAULT_PRICES_PER_MTOK = {
    "llama-3.3-70b-versatile": {"input_per_mtok": 0.59, "output_per_mtok": 0.79},
    "llama-3.1-8b-instant": {"input_per_mtok": 0.05, "output_per_mtok": 0.08},
}
_PRICE_KEYS = ("input_per_mtok", "output_per_mtok")
_TTL_SECONDS = 2 * 24 * 3600
_REDIS_TIMEOUT_SECONDS = 5

_redis_client = None


def get_redis_client():
    """A client with timeouts, so a stalled Redis fails closed instead of
    hanging the run (redis_locks' client has none)."""
    global _redis_client
    if _redis_client is None:
        _redis_client = redis.Redis.from_url(
            REDIS_URL,
            decode_responses=True,
            socket_timeout=_REDIS_TIMEOUT_SECONDS,
            socket_connect_timeout=_REDIS_TIMEOUT_SECONDS,
        )
    return _redis_client


# The organization of the current run (set by _run_pipeline when an org cap
# is configured; the engine itself has no org concept).
org_id: ContextVar[Optional[str]] = ContextVar("spend_org_id", default=None)


class SpendCapExceeded(Exception):
    """A spend cap was reached, or could not be checked (fail closed)."""


@lru_cache(maxsize=4)
def _prices(raw: str) -> dict:
    prices = dict(DEFAULT_PRICES_PER_MTOK)
    if not raw.strip():
        return prices
    try:
        table = json.loads(raw)
        if not isinstance(table, dict):
            raise ValueError("must be a JSON object")
        for model, entry in table.items():
            ok = isinstance(entry, dict) and all(
                isinstance(entry.get(k), (int, float))
                and not isinstance(entry.get(k), bool)
                and entry[k] >= 0
                for k in _PRICE_KEYS
            )
            if not ok:
                raise ValueError(f"{model}: needs {' and '.join(_PRICE_KEYS)} >= 0")
    except ValueError as e:  # json.JSONDecodeError is a ValueError
        logger.warning("Ignoring LLM_PRICES_JSON: %s", e)
        return prices
    prices.update(table)
    return prices


def estimate_cost_microusd(
    model: str, prompt_tokens: int, completion_tokens: int
) -> int:
    """Estimated cost in micro-USD. An unpriced model is charged at the
    highest rate in the table, so an unknown model cannot pass the cap free."""
    table = _prices(os.getenv("LLM_PRICES_JSON", ""))
    entry = table.get(model) or {
        k: max(p[k] for p in table.values()) for k in _PRICE_KEYS
    }
    return round(
        prompt_tokens * entry["input_per_mtok"]
        + completion_tokens * entry["output_per_mtok"]
    )


def _micro(value) -> Optional[int]:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    usd = float(value)
    if not 0 < usd < math.inf:
        raise ValueError(f"a spend cap must be a positive number, got {value!r}")
    return round(usd * 1_000_000)


def caps() -> tuple[Optional[int], Optional[int]]:
    """(per-run cap, per-org daily cap) in micro-USD; None means no cap. Read
    from the active engine's config, else from the environment."""
    config = active_config()
    if config is not None:
        return (
            _micro(config.per_run_cost_cap_usd),
            _micro(config.per_org_daily_cost_cap_usd),
        )
    return (
        _micro(os.getenv("PER_RUN_COST_CAP_USD")),
        _micro(os.getenv("PER_ORG_DAILY_COST_CAP_USD")),
    )


# KEYS: run key, org key ("" when that scope has no cap). ARGV: amount, run
# cap, org cap (-1 when none), ttl. Increments nothing when any cap would be
# exceeded; returns {0, which} (1 run, 2 org) or {1, run_total, org_total}.
_RESERVE = """
local amount = tonumber(ARGV[1])
for i = 1, 2 do
  local cap = tonumber(ARGV[i + 1])
  if KEYS[i] ~= "" and cap >= 0 then
    if tonumber(redis.call("GET", KEYS[i]) or "0") + amount > cap then
      return {0, i}
    end
  end
end
local totals = {1}
for i = 1, 2 do
  if KEYS[i] ~= "" then
    totals[i + 1] = redis.call("INCRBY", KEYS[i], amount)
    redis.call("EXPIRE", KEYS[i], tonumber(ARGV[4]))
  else
    totals[i + 1] = 0
  end
end
return totals
"""

_lock = threading.Lock()
_cap_hit: set[str] = set()
_run_cost: dict[str, int] = {}


def _keys(run_id: str, org: Optional[str], run_cap, org_cap) -> tuple[str, str]:
    """The counter keys; the org key is per UTC day, so reserve() hands them
    to settle() instead of letting it recompute the day."""
    day = datetime.now(timezone.utc).strftime("%Y%m%d")
    return (
        f"spend:run:{run_id}" if run_cap is not None else "",
        f"spend:org:{org}:{day}" if org_cap is not None and org else "",
    )


def reserve(run_id: str, org: Optional[str], estimate_micro: int) -> tuple[str, str]:
    """Reserve ``estimate_micro`` against the caps or raise SpendCapExceeded.

    Raises too when Redis fails or an org cap is set but the org is unknown.
    Returns the counter keys used, to pass to settle(). A no-op without caps."""
    run_cap, org_cap = caps()
    if run_cap is None and org_cap is None:
        return "", ""
    if org_cap is not None and not org:
        with _lock:
            _cap_hit.add(run_id)
        raise SpendCapExceeded("the organization spend cap cannot be checked")
    run_key, org_key = _keys(run_id, org, run_cap, org_cap)
    try:
        result = get_redis_client().eval(
            _RESERVE,
            2,
            run_key,
            org_key,
            estimate_micro,
            -1 if run_cap is None else run_cap,
            -1 if org_cap is None else org_cap,
            _TTL_SECONDS,
        )
    except Exception as e:  # fail closed on any Redis or config error
        with _lock:
            _cap_hit.add(run_id)
        raise SpendCapExceeded(f"spend cannot be checked: {e}") from e
    if not result[0]:
        with _lock:
            _cap_hit.add(run_id)
        scope = "per-run" if result[1] == 1 else "per-organization daily"
        raise SpendCapExceeded(f"the {scope} spend cap was reached")
    return run_key, org_key


def settle(
    run_id: str,
    org: Optional[str],
    reserved: int,
    actual: int,
    keys: Optional[tuple[str, str]] = None,
) -> None:
    """Replace a reservation with the actual cost. Marks the run cap_hit when
    that puts it over a cap, or when Redis cannot be reached to tell. ``keys``
    are the ones reserve() returned, so a call that crosses UTC midnight
    settles the counters it reserved on."""
    with _lock:
        _run_cost[run_id] = _run_cost.get(run_id, 0) + actual
    run_cap, org_cap = caps()
    if run_cap is None and org_cap is None:
        return
    delta = actual - reserved
    over = False
    try:
        client = get_redis_client()
        for key, cap in zip(
            keys or _keys(run_id, org, run_cap, org_cap), (run_cap, org_cap)
        ):
            if key and client.incrby(key, delta) > cap:
                over = True
    except Exception:
        over = True
    if over:
        with _lock:
            _cap_hit.add(run_id)


def cap_hit(run_id: str) -> bool:
    return run_id in _cap_hit


def take_run_cost_microusd(run_id: str) -> int:
    """The run's estimated cost so far; forgets the run."""
    with _lock:
        _cap_hit.discard(run_id)
        return _run_cost.pop(run_id, 0)
