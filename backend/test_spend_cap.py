"""#675: per-run and per-organization LLM spend caps that fail closed.

Covers automaintainer/_runtime/spend.py (price table, estimate, atomic
reservation, settlement), its wiring into the LLM paths of agents.py, the hold
of an open PR when the cap is reached, the Maintainer gate, the two config
fields and the cost recorded by tasks.py.

Redis is a fake client patched over ``spend.get_redis_client``. There is no
fakeredis or Lua interpreter in this repo, so the fake emulates the RESERVE
script in Python: it pins the contract between spend.py and its script (keys,
arguments, return value) but does not prove the Lua itself is atomic.

RESERVE contract the fake implements:
  KEYS = [run_key, org_key] (an uncapped scope may pass "" for its key)
  ARGV = [amount, run_cap, org_cap, ttl_seconds] (an uncapped scope: "-1" or "")
  A scope with a cap passes when current + amount <= cap. If every scope
  passes, both keys are incremented and the script returns
  [1, run_total, org_total]; otherwise nothing is incremented and it returns
  [0, which] with which = 1 (run cap) or 2 (org cap).
"""

import asyncio
import importlib
import inspect
import math
import sys
import types
from datetime import datetime, timezone
from contextvars import ContextVar
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
import redis

import agents
import tasks
from automaintainer import AutoMaintainerConfig

try:
    from automaintainer._runtime import spend
except ImportError:  # before spend.py exists: every test fails with this message

    class _Missing:
        def __getattr__(self, name):
            if name.startswith("__"):
                raise AttributeError(name)
            pytest.fail(
                "automaintainer/_runtime/spend.py does not exist yet "
                f"(wanted spend.{name})",
                pytrace=False,
            )

    spend = _Missing()

from test_agent_merge_policy import APPROVE, VERIFIED, _setup, _state

RUN = "run-675"
CLONE = "/workspaces/_by_id/675"
ORG = "org-675"
LARGE = "llama-3.3-70b-versatile"
SMALL = "llama-3.1-8b-instant"


async def _call(fn, *args, **kwargs):
    """Call a sync or async spend function (the plan leaves that open)."""
    result = fn(*args, **kwargs)
    if inspect.isawaitable(result):
        result = await result
    return result


class FakeSpendRedis:
    """In-memory Redis for spend.py, with a down switch and a call counter.
    Keep in step with evals/e2e/fakes.FakeSpendRedis (the offline eval's copy);
    test_eval_and_unit_fake_spend_redis_agree checks they agree."""

    def __init__(self):
        self.store = {}
        self.down = False
        self.calls = 0

    def _guard(self):
        self.calls += 1
        if self.down:
            raise redis.exceptions.ConnectionError("redis is down")

    def _int(self, value, default=-1):
        try:
            return int(value)
        except (TypeError, ValueError):
            return default

    def eval(self, script, numkeys, *args):
        self._guard()
        keys, argv = list(args[:numkeys]), list(args[numkeys:])
        amount = int(argv[0])
        scopes = [(keys[0], self._int(argv[1])), (keys[1], self._int(argv[2]))]
        for which, (key, cap) in enumerate(scopes, start=1):
            if key and cap >= 0 and self.store.get(key, 0) + amount > cap:
                return [0, which]
        totals = []
        for key, _cap in scopes:
            if key:
                self.store[key] = self.store.get(key, 0) + amount
            totals.append(self.store.get(key, 0) if key else 0)
        return [1, *totals]

    def register_script(self, script):
        def run(keys=(), args=(), client=None):
            return self.eval(script, len(keys), *keys, *args)

        return run

    def get(self, key):
        self._guard()
        return self.store.get(key)

    def incrby(self, key, amount):
        self._guard()
        self.store[key] = self.store.get(key, 0) + int(amount)
        return self.store[key]

    def expire(self, key, seconds):
        self._guard()
        return True


def _today():
    return datetime.now(timezone.utc).strftime("%Y%m%d")


RUN_KEY = f"spend:run:{RUN}"


@pytest.fixture
def fake_redis(monkeypatch):
    client = FakeSpendRedis()
    monkeypatch.setattr(spend, "get_redis_client", lambda: client)
    return client


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    for name in ("PER_RUN_COST_CAP_USD", "PER_ORG_DAILY_COST_CAP_USD"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.delenv("LLM_PRICES_JSON", raising=False)
    spend.take_run_cost_microusd(RUN)
    spend._cap_hit.discard(RUN)
    yield
    spend.take_run_cost_microusd(RUN)
    spend._cap_hit.discard(RUN)


# --- cost estimate ----------------------------------------------------------


def test_estimate_cost_microusd_known_model():
    assert spend.estimate_cost_microusd(LARGE, 1_000_000, 1_000_000) == 1_380_000
    assert spend.estimate_cost_microusd(SMALL, 1_000_000, 1_000_000) == 130_000


def test_estimate_cost_unpriced_model_charged_at_highest_rate():
    cost = spend.estimate_cost_microusd("mystery-model", 1_000_000, 1_000_000)
    assert cost > 0
    assert cost >= spend.estimate_cost_microusd(LARGE, 1_000_000, 1_000_000)


def test_llm_prices_json_override_applies_and_invalid_is_ignored(monkeypatch):
    try:
        monkeypatch.setenv(
            "LLM_PRICES_JSON",
            '{"custom-model": {"input_per_mtok": 2.0, "output_per_mtok": 4.0}}',
        )
        importlib.reload(spend)
        assert spend.estimate_cost_microusd("custom-model", 1_000_000, 1_000_000) == (
            6_000_000
        )
        monkeypatch.setenv("LLM_PRICES_JSON", "not json")
        importlib.reload(spend)
        assert spend.estimate_cost_microusd(LARGE, 1_000_000, 1_000_000) == 1_380_000
    finally:
        monkeypatch.delenv("LLM_PRICES_JSON", raising=False)
        importlib.reload(spend)


# --- reserve / settle -------------------------------------------------------


@pytest.mark.asyncio
async def test_reserve_within_run_cap_increments_counter(monkeypatch, fake_redis):
    monkeypatch.setenv("PER_RUN_COST_CAP_USD", "1.0")
    await _call(spend.reserve, RUN, None, 400_000)
    await _call(spend.reserve, RUN, None, 600_000)  # exactly the cap
    assert fake_redis.store[RUN_KEY] == 1_000_000


@pytest.mark.asyncio
async def test_reserve_over_run_cap_raises_and_does_not_increment(
    monkeypatch, fake_redis
):
    monkeypatch.setenv("PER_RUN_COST_CAP_USD", "1.0")
    await _call(spend.reserve, RUN, None, 900_000)
    with pytest.raises(spend.SpendCapExceeded):
        await _call(spend.reserve, RUN, None, 100_001)
    assert fake_redis.store[RUN_KEY] == 900_000


@pytest.mark.asyncio
async def test_org_daily_cap_shared_across_runs(monkeypatch, fake_redis):
    monkeypatch.setenv("PER_ORG_DAILY_COST_CAP_USD", "1.0")
    await _call(spend.reserve, "run-a", ORG, 700_000)
    with pytest.raises(spend.SpendCapExceeded):
        await _call(spend.reserve, "run-b", ORG, 400_000)
    assert fake_redis.store[f"spend:org:{ORG}:{_today()}"] == 700_000
    # Another organization has its own counter.
    await _call(spend.reserve, "run-c", "org-other", 400_000)


@pytest.mark.asyncio
async def test_redis_down_fails_closed_when_cap_set(monkeypatch, fake_redis):
    monkeypatch.setenv("PER_RUN_COST_CAP_USD", "1.0")
    fake_redis.down = True
    with pytest.raises(spend.SpendCapExceeded):
        await _call(spend.reserve, RUN, None, 1)


@pytest.mark.asyncio
async def test_no_caps_never_touches_redis(monkeypatch):
    def boom():
        raise AssertionError("Redis must not be used without a cap")

    monkeypatch.setattr(spend, "get_redis_client", boom)
    await _call(spend.reserve, RUN, ORG, 5_000_000)
    assert spend.caps() == (None, None)


@pytest.mark.asyncio
async def test_settle_overrun_marks_cap_hit(monkeypatch, fake_redis):
    monkeypatch.setenv("PER_RUN_COST_CAP_USD", "1.0")
    await _call(spend.reserve, RUN, None, 500_000)
    assert not spend.cap_hit(RUN)
    # The call cost more than reserved and pushed the run over its cap.
    await _call(spend.settle, RUN, None, 500_000, 1_200_000)
    assert fake_redis.store[RUN_KEY] == 1_200_000
    assert spend.cap_hit(RUN)


@pytest.mark.asyncio
async def test_settle_refunds_an_overestimate(monkeypatch, fake_redis):
    monkeypatch.setenv("PER_RUN_COST_CAP_USD", "1.0")
    await _call(spend.reserve, RUN, None, 500_000)
    await _call(spend.settle, RUN, None, 500_000, 100_000)
    assert fake_redis.store[RUN_KEY] == 100_000
    assert not spend.cap_hit(RUN)


# --- LLM paths --------------------------------------------------------------


@pytest.fixture
def llm_world(monkeypatch, fake_redis):
    """run_llm over an engine LLM transport stub, bound to RUN."""
    transport = AsyncMock(return_value="c" * 3000)

    class Manager:
        async def execute_with_retry(self, fn, estimated_tokens=0):
            return await fn("key")

    async def get_manager():
        return Manager()

    monkeypatch.setattr(
        agents, "active_engine", lambda: SimpleNamespace(llm=transport, config=None)
    )
    monkeypatch.setattr(agents, "get_rate_limit_manager", get_manager)
    monkeypatch.setattr(agents, "_save_checkpoint", AsyncMock())
    token = agents.current_run_id.set(RUN)
    yield SimpleNamespace(transport=transport, redis=fake_redis)
    agents.current_run_id.reset(token)


@pytest.mark.asyncio
async def test_run_llm_refuses_before_transport_when_over_cap(monkeypatch, llm_world):
    monkeypatch.setenv("PER_RUN_COST_CAP_USD", "0.0005")
    with pytest.raises(spend.SpendCapExceeded):
        await agents.run_llm("a" * 30, "b" * 30, estimated_tokens=2000)
    llm_world.transport.assert_not_awaited()


@pytest.mark.asyncio
async def test_run_llm_charges_actual_usage_after_call(monkeypatch, llm_world):
    monkeypatch.setenv("PER_RUN_COST_CAP_USD", "10")
    out = await agents.run_llm("a" * 30, "b" * 30, estimated_tokens=2000)
    assert out == "c" * 3000
    # Prompt: 60 chars (20 tokens), completion: 3000 chars (1000 tokens), at
    # ceil(chars / 3). Not the 2000-token reservation.
    expected = spend.estimate_cost_microusd(LARGE, 20, 1000)
    charged = llm_world.redis.store[RUN_KEY]
    assert abs(charged - expected) <= 1
    assert abs(spend.take_run_cost_microusd(RUN) - expected) <= 1


def _fake_mcp(monkeypatch):
    """Stand-ins for the MCP client modules, so run_llm_with_tools reaches
    its tool loop without a GitNexus process. Returns the kwargs each
    StdioServerParameters got."""
    server_params = []
    monkeypatch.setattr(
        agents, "_run_repo_dir", ContextVar("run_repo_dir", default=CLONE)
    )

    class Params:
        def __init__(self, **kwargs):
            server_params.append(kwargs)

    class Ctx:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return (None, None)

        async def __aexit__(self, *exc):
            return False

        async def initialize(self):
            pass

    class Session(Ctx):
        async def __aenter__(self):
            return self

    async def load_mcp_tools(session, **kwargs):
        return []

    for name, attrs in {
        "mcp": {},
        "mcp.client": {},
        "mcp.client.stdio": {"stdio_client": Ctx, "StdioServerParameters": Params},
        "mcp.client.session": {"ClientSession": Session},
        "langchain_mcp_adapters": {},
        "langchain_mcp_adapters.tools": {"load_mcp_tools": load_mcp_tools},
    }.items():
        module = types.ModuleType(name)
        module.__dict__.update(attrs)
        monkeypatch.setitem(sys.modules, name, module)
    return server_params


@pytest.mark.asyncio
async def test_gitnexus_is_read_only_scoped_to_the_run_clone_and_secret_free(
    monkeypatch,
):
    server_params = _fake_mcp(monkeypatch)
    monkeypatch.setattr(agents, "active_engine", lambda: None)
    monkeypatch.setenv("SUPABASE_SERVICE_KEY", "service-" + "secret")

    class Manager:
        async def execute_with_retry(self, fn, estimated_tokens=0):
            return "answer"

    async def get_manager():
        return Manager()

    monkeypatch.setattr(agents, "get_rate_limit_manager", get_manager)
    assert await agents.run_llm_with_tools("sys", "usr") == "answer"
    (params,) = server_params
    assert params["cwd"] == CLONE
    assert params["env"]["GITNEXUS_MCP_READ_ONLY"] == "1"
    assert params["env"]["GITNEXUS_MCP_ALLOWED_REPOS"] == CLONE
    assert "SUPABASE_SERVICE_KEY" not in params["env"]


@pytest.mark.asyncio
async def test_no_bound_clone_answers_without_gitnexus(monkeypatch):
    server_params = _fake_mcp(monkeypatch)
    monkeypatch.setattr(
        agents, "_run_repo_dir", ContextVar("run_repo_dir", default=None)
    )
    monkeypatch.setattr(agents, "active_engine", lambda: None)
    monkeypatch.setattr(agents, "run_llm", AsyncMock(return_value="plain"))
    assert await agents.run_llm_with_tools("sys", "usr") == "plain"
    assert server_params == []


@pytest.mark.asyncio
async def test_run_llm_with_tools_does_not_swallow_spend_cap(monkeypatch):
    _fake_mcp(monkeypatch)
    monkeypatch.setattr(agents, "active_engine", lambda: None)

    class Manager:
        async def execute_with_retry(self, fn, estimated_tokens=0):
            raise spend.SpendCapExceeded("run cap")

    async def get_manager():
        return Manager()

    monkeypatch.setattr(agents, "get_rate_limit_manager", get_manager)
    fallback = AsyncMock(return_value="fallback answer")
    monkeypatch.setattr(agents, "run_llm", fallback)
    with pytest.raises(spend.SpendCapExceeded):
        await agents.run_llm_with_tools("sys", "usr")
    fallback.assert_not_awaited()


@pytest.mark.asyncio
async def test_run_llm_with_tools_engine_path_keeps_spend_cap_type(monkeypatch):
    # An engine with an LLM transport takes the plain path; its cap error must
    # not be wrapped as LLMExecutionError (that would end the run as
    # LLM_EXECUTION_FAILED instead of SPEND_CAP_REACHED).
    monkeypatch.setattr(
        agents, "active_engine", lambda: SimpleNamespace(llm=object(), config=None)
    )
    monkeypatch.setattr(
        agents, "run_llm", AsyncMock(side_effect=spend.SpendCapExceeded("cap"))
    )
    with pytest.raises(spend.SpendCapExceeded):
        await agents.run_llm_with_tools("sys", "usr")


@pytest.mark.asyncio
async def test_tool_path_error_then_fallback_cap_aborts_as_spend_cap(monkeypatch):
    _fake_mcp(monkeypatch)
    monkeypatch.setattr(agents, "active_engine", lambda: None)

    class Manager:
        async def execute_with_retry(self, fn, estimated_tokens=0):
            raise RuntimeError("tool path failed")

    async def get_manager():
        return Manager()

    monkeypatch.setattr(agents, "get_rate_limit_manager", get_manager)
    monkeypatch.setattr(
        agents, "run_llm", AsyncMock(side_effect=spend.SpendCapExceeded("cap"))
    )
    with pytest.raises(agents.PipelineAbortError) as exc:
        await agents._llm_or_abort(agents.AgentPhase.PM, "sys", "usr")
    assert exc.value.error_code == "SPEND_CAP_REACHED"


@pytest.mark.asyncio
async def test_llm_or_abort_maps_spend_cap_to_pipeline_abort(monkeypatch):
    monkeypatch.setattr(
        agents,
        "run_llm_with_tools",
        AsyncMock(side_effect=spend.SpendCapExceeded("run cap")),
    )
    with pytest.raises(agents.PipelineAbortError) as exc:
        await agents._llm_or_abort(agents.AgentPhase.PM, "sys", "usr")
    assert exc.value.error_code == "SPEND_CAP_REACHED"
    assert exc.value.phase == agents.AgentPhase.PM


# --- Maintainer gate --------------------------------------------------------


@pytest.mark.asyncio
async def test_maintainer_holds_pr_when_spend_cap_hit(monkeypatch):
    monkeypatch.setenv("MERGE_POLICY", "auto")
    repo, pr, _ = _setup(monkeypatch, review=APPROVE, statuses=[VERIFIED])
    monkeypatch.setattr(spend, "cap_hit", lambda run_id: True)
    decisions = []

    async def record(pr_, number, iteration, policy, decision, actor, reasons, *a, **k):
        decisions.append((decision, list(reasons)))

    monkeypatch.setattr(agents, "_record_merge_decision", record)
    result = await agents.maintainer_node(_state())
    pr.merge.assert_not_called()
    assert result["merge_status"] == "awaiting_human_review"
    ((decision, reasons),) = decisions
    assert decision == "held"
    # After the verification and change-limit checks, before trigger trust
    # (which only runs for a PR that is still going to merge).
    assert reasons[-1] == "spend cap reached"
    assert any(r.startswith("verification passed") for r in reasons)


@pytest.mark.asyncio
async def test_maintainer_still_merges_when_cap_not_hit(monkeypatch):
    monkeypatch.setenv("MERGE_POLICY", "auto")
    repo, pr, _ = _setup(monkeypatch, review=APPROVE, statuses=[VERIFIED])
    monkeypatch.setattr(spend, "cap_hit", lambda run_id: False)
    result = await agents.maintainer_node(_state())
    pr.merge.assert_called_once()
    assert result["merge_status"] == "merged"


# --- abort path -------------------------------------------------------------


class AbortingGraph:
    """A graph whose one node sets pr_number, then hits the spend cap."""

    def __init__(self, pr_number):
        self.pr_number = pr_number

    async def astream(self, state, stream_mode="values"):
        yield {**state, "pr_number": self.pr_number, "repo_name": "o/r"}
        raise agents.PipelineAbortError(
            "SPEND_CAP_REACHED", "The spend cap was reached.", agents.AgentPhase.PM
        )


@pytest.fixture
def abort_world(monkeypatch):
    monkeypatch.setattr(agents, "supabase", None)
    monkeypatch.setattr(
        agents, "_bind_run_github_credentials", AsyncMock(return_value=None)
    )
    pr = MagicMock()
    pr.number = 7
    pr.merged = False
    pr.draft = False
    pr.labels = []
    pr.body = ""
    repo = MagicMock()
    repo.get_pull.return_value = pr
    monkeypatch.setattr(agents, "gh", MagicMock(get_repo=MagicMock(return_value=repo)))
    hold = MagicMock()
    monkeypatch.setattr(agents, "_hold_pr_for_human", hold)
    record = AsyncMock()
    monkeypatch.setattr(agents, "_record_merge_decision", record)
    checkpoint = AsyncMock()
    monkeypatch.setattr(agents, "_save_checkpoint", checkpoint)
    return SimpleNamespace(pr=pr, hold=hold, record=record, checkpoint=checkpoint)


async def _run(graph):
    return await agents._run_pipeline(
        graph,
        "o/r",
        run_id=RUN,
        target_issue=None,
        emitter=None,
        github_installation_id=None,
        repository_id=None,
        trigger={},
    )


@pytest.mark.asyncio
async def test_spend_cap_abort_holds_existing_pr(abort_world):
    result = await _run(AbortingGraph(7))
    abort_world.hold.assert_called_once()
    assert abort_world.hold.call_args.args[0] is abort_world.pr
    assert abort_world.hold.call_args.args[1] == ["spend cap reached"]
    abort_world.record.assert_awaited_once()
    args, kwargs = abort_world.record.call_args
    assert "held" in args or kwargs.get("decision") == "held"
    assert ["spend cap reached"] in args or kwargs.get("reasons") == [
        "spend cap reached"
    ]
    abort_world.checkpoint.assert_any_await(RUN, spend_cap_hit=True)
    abort_world.pr.merge.assert_not_called()
    assert result["status"] == "failed"
    assert result.get("error_code", "SPEND_CAP_REACHED") == "SPEND_CAP_REACHED"


@pytest.mark.asyncio
async def test_spend_cap_abort_without_pr_is_safe(abort_world):
    result = await _run(AbortingGraph(0))
    abort_world.hold.assert_not_called()
    abort_world.record.assert_not_awaited()
    assert result["status"] == "failed"


@pytest.mark.asyncio
async def test_spend_cap_abort_does_not_touch_a_merged_pr(abort_world):
    abort_world.pr.merged = True
    result = await _run(AbortingGraph(7))
    abort_world.hold.assert_not_called()
    assert result["status"] == "failed"


# --- config -----------------------------------------------------------------

GROQ = "gsk_test_key"


def test_config_spend_caps_from_env():
    config = AutoMaintainerConfig.from_env({"GROQ_API_KEY": GROQ})
    assert config.per_run_cost_cap_usd is None
    assert config.per_org_daily_cost_cap_usd is None
    config = AutoMaintainerConfig.from_env(
        {
            "GROQ_API_KEY": GROQ,
            "PER_RUN_COST_CAP_USD": "2.5",
            "PER_ORG_DAILY_COST_CAP_USD": " 40 ",
        }
    )
    assert config.per_run_cost_cap_usd == 2.5
    assert config.per_org_daily_cost_cap_usd == 40
    blank = AutoMaintainerConfig.from_env(
        {"GROQ_API_KEY": GROQ, "PER_RUN_COST_CAP_USD": "  "}
    )
    assert blank.per_run_cost_cap_usd is None


@pytest.mark.parametrize("name", ["PER_RUN_COST_CAP_USD", "PER_ORG_DAILY_COST_CAP_USD"])
@pytest.mark.parametrize("value", ["0", "-1", "inf", "nan", "lots"])
def test_config_rejects_unusable_caps(name, value):
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        AutoMaintainerConfig.from_env({"GROQ_API_KEY": GROQ, name: value})


# --- tasks.py ---------------------------------------------------------------


class _Task:
    def __init__(self):
        self.request = SimpleNamespace(id="celery-675", retries=0)


def _task_world(monkeypatch, fake_redis, result):
    events = []

    async def usage(**kwargs):
        events.append(kwargs)

    async def noop(*a, **k):
        return None

    async def loop(repo_name, target_issue=None, run_id=None, **kwargs):
        # _run_pipeline reports what the run spent in its result.
        return {**result, "estimated_cost_microusd": 25_001}

    monkeypatch.setattr(tasks, "_fetch_run_status", lambda rid: "queued")
    monkeypatch.setattr(tasks, "update_run_status", noop)
    monkeypatch.setattr(tasks, "record_usage_event", usage)
    monkeypatch.setattr(tasks, "log_run_event", noop)
    monkeypatch.setattr(tasks, "run_agent_loop", loop)
    monkeypatch.setattr(tasks, "write_heartbeat", lambda *a, **k: None)
    monkeypatch.setattr(tasks, "acquire_repo_lock", lambda *a, **k: True)
    monkeypatch.setattr(tasks, "release_repo_lock", lambda *a, **k: None)
    return events


@pytest.mark.parametrize(
    "result, event_type",
    [
        ({"status": "completed", "summary": "ok"}, "agent_run_completed"),
        ({"status": "failed", "error": "boom"}, "agent_run_failed"),
    ],
)
def test_tasks_records_estimated_cost_cents(
    monkeypatch, fake_redis, result, event_type
):
    monkeypatch.setenv("PER_RUN_COST_CAP_USD", "1.0")
    events = _task_world(monkeypatch, fake_redis, result)
    tasks._execute_agent_run(
        _Task(),
        run_id=RUN,
        repo_name="org/repo",
        org_id=ORG,
        user_id="user-1",
        repository_id=42,
        github_installation_id=99,
    )
    (event,) = [e for e in events if e["event_type"] == event_type]
    assert event["estimated_cost_cents"] == math.ceil(25_001 / 10_000) == 3
    assert event["metadata"]["estimated_cost_usd"] == pytest.approx(0.025001)
    (started,) = [e for e in events if e["event_type"] == "agent_run_started"]
    assert started.get("estimated_cost_cents", 0) == 0


# --- review fixes -----------------------------------------------------------


@pytest.mark.asyncio
async def test_tool_path_failure_after_reserve_charges_one_call_not_two(
    monkeypatch, fake_redis
):
    monkeypatch.setenv("PER_RUN_COST_CAP_USD", "10")
    _fake_mcp(monkeypatch)
    monkeypatch.setattr(agents, "active_engine", lambda: None)
    monkeypatch.setattr(agents, "_save_checkpoint", AsyncMock())

    class Manager:
        async def execute_with_retry(self, fn, estimated_tokens=0):
            raise RuntimeError("tool path failed")

    async def get_manager():
        return Manager()

    async def plain(system_prompt, user_prompt, estimated_tokens=2000):
        # What run_llm does: reserve, then settle to the actual cost.
        r = await agents._reserve_spend(RUN, LARGE, 6, estimated_tokens)
        await agents._settle_spend(RUN, r, 500)
        return "fallback answer"

    monkeypatch.setattr(agents, "get_rate_limit_manager", get_manager)
    monkeypatch.setattr(agents, "run_llm", plain)
    token = agents.current_run_id.set(RUN)
    try:
        out = await agents.run_llm_with_tools("sys", "usr")
    finally:
        agents.current_run_id.reset(token)
    assert out == "fallback answer"
    assert fake_redis.store[RUN_KEY] == 500


@pytest.mark.asyncio
async def test_tool_path_retry_charges_every_attempt(monkeypatch, fake_redis):
    # #718: a failed attempt's tokens count too, not only the last attempt's.
    monkeypatch.setenv("PER_RUN_COST_CAP_USD", "10")
    _fake_mcp(monkeypatch)
    monkeypatch.setattr(agents, "active_engine", lambda: None)
    attempts = []

    class LLM:
        def __init__(self, **kwargs):
            pass

        def with_fallbacks(self, others):
            return self

    class Agent:
        async def astream(self, *a, **k):
            attempts.append(1)
            usage = {"input_tokens": 1000, "output_tokens": 1000, "total_tokens": 2000}
            msg = SimpleNamespace(
                usage_metadata=usage, content="answer", response_metadata={}
            )
            yield {"agent": {"messages": [msg]}}
            if len(attempts) == 1:
                raise RuntimeError("tool error")

    class Manager:
        async def execute_with_retry(self, fn, estimated_tokens=0):
            try:
                return await fn("k")
            except RuntimeError:
                return await fn("k")

    async def get_manager():
        return Manager()

    monkeypatch.setattr(agents, "ChatGroq", LLM)
    monkeypatch.setattr(agents, "create_react_agent", lambda llm, tools: Agent())
    monkeypatch.setattr(agents, "get_rate_limit_manager", get_manager)
    token = agents.current_run_id.set(RUN)
    try:
        assert await agents.run_llm_with_tools("sys", "usr") == "answer"
    finally:
        agents.current_run_id.reset(token)
    assert len(attempts) == 2
    assert fake_redis.store[RUN_KEY] == spend.estimate_cost_microusd(LARGE, 2000, 2000)


@pytest.mark.asyncio
async def test_settle_after_midnight_uses_the_reserved_org_key(monkeypatch, fake_redis):
    monkeypatch.setenv("PER_ORG_DAILY_COST_CAP_USD", "1")

    class FakeDatetime(datetime):
        current = datetime(2026, 12, 29, 23, 59, tzinfo=timezone.utc)

        @classmethod
        def now(cls, tz=None):
            return cls.current

    monkeypatch.setattr(spend, "datetime", FakeDatetime)
    keys = await _call(spend.reserve, RUN, ORG, 500_000)
    FakeDatetime.current = datetime(2026, 12, 30, 0, 1, tzinfo=timezone.utc)
    await _call(spend.settle, RUN, ORG, 500_000, 100_000, keys)
    assert fake_redis.store == {f"spend:org:{ORG}:20261229": 100_000}


@pytest.mark.asyncio
async def test_non_redis_error_in_reserve_fails_closed(monkeypatch, fake_redis):
    monkeypatch.setenv("PER_RUN_COST_CAP_USD", "1")

    def boom(*a, **k):
        raise ValueError("bad REDIS_URL")

    monkeypatch.setattr(fake_redis, "eval", boom)
    with pytest.raises(spend.SpendCapExceeded):
        await _call(spend.reserve, RUN, None, 1)
    assert spend.cap_hit(RUN)


def test_spend_redis_client_sets_timeouts(monkeypatch):
    seen = {}
    monkeypatch.setattr(spend, "_redis_client", None)
    monkeypatch.setattr(
        spend.redis.Redis,
        "from_url",
        classmethod(lambda cls, url, **kw: seen.update(kw) or object()),
    )
    spend.get_redis_client()
    monkeypatch.setattr(spend, "_redis_client", None)
    assert seen["socket_timeout"] and seen["socket_connect_timeout"]


@pytest.mark.asyncio
async def test_run_pipeline_forgets_spend_state_and_reports_cost(
    monkeypatch, abort_world
):
    await _call(spend.settle, RUN, None, 0, 1234)
    spend._cap_hit.add(RUN)
    result = await _run(AbortingGraph(7))
    assert result["estimated_cost_microusd"] == 1234
    assert RUN not in spend._run_cost and RUN not in spend._cap_hit


@pytest.mark.asyncio
async def test_run_llm_failure_releases_its_reservation(monkeypatch, llm_world):
    # A failed call spends nothing, so its reservation must not stay counted:
    # repeated transport failures would otherwise fill the cap with no spend.
    monkeypatch.setenv("PER_RUN_COST_CAP_USD", "10")
    monkeypatch.setattr(agents, "emit_event", AsyncMock())
    llm_world.transport.side_effect = RuntimeError("transport down")
    with pytest.raises(RuntimeError, match="transport down"):
        await agents.run_llm("a" * 30, "b" * 30, estimated_tokens=2000)
    assert llm_world.redis.store.get(RUN_KEY, 0) == 0


def _drive(client_factory, monkeypatch):
    """Run a fixed reserve/settle script through spend.py on a fresh client."""
    client = client_factory()
    monkeypatch.setattr(spend, "get_redis_client", lambda: client)
    spend.take_run_cost_microusd(RUN)
    spend._cap_hit.discard(RUN)
    records = []

    def step(name, fn, *args):
        try:
            outcome = fn(*args)
        except spend.SpendCapExceeded as e:
            outcome = f"refused: {e}"  # the message names which scope refused
        records.append((name, outcome, spend.cap_hit(RUN), dict(client.store)))
        return outcome

    run_cap, org_cap = "PER_RUN_COST_CAP_USD", "PER_ORG_DAILY_COST_CAP_USD"
    monkeypatch.setenv(run_cap, "0.001")  # 1000 micro-USD
    monkeypatch.delenv(org_cap, raising=False)
    keys = step("run cap reserve", spend.reserve, RUN, None, 600)
    step("over-estimate", spend.settle, RUN, None, 600, 200, keys)
    monkeypatch.delenv(run_cap)
    monkeypatch.setenv(org_cap, "0.002")  # a different cap from the run's
    keys = step("org cap reserve", spend.reserve, RUN, ORG, 500)
    step("under-estimate", spend.settle, RUN, ORG, 500, 800, keys)
    monkeypatch.setenv(run_cap, "0.001")
    keys = step("exactly the cap", spend.reserve, RUN, ORG, 800)
    step("one more", spend.reserve, RUN, ORG, 1)
    step("settle over the cap", spend.settle, RUN, ORG, 800, 1300, keys)
    monkeypatch.delenv(run_cap)  # only the org counter (2100 > 2000) can refuse now
    step("org only refusal", spend.reserve, RUN, ORG, 1)
    return records, client.store


def test_eval_and_unit_fake_spend_redis_agree(monkeypatch):
    from evals.e2e.fakes import FakeSpendRedis as EvalFakeSpendRedis

    unit, unit_store = _drive(FakeSpendRedis, monkeypatch)
    evaluated, eval_store = _drive(EvalFakeSpendRedis, monkeypatch)
    assert unit == evaluated
    by_name = {name: (outcome, hit) for name, outcome, hit, _ in unit}
    assert "refused" not in str(by_name["exactly the cap"][0])
    assert "per-run" in by_name["one more"][0]
    assert by_name["settle over the cap"][1] is True
    assert "per-organization daily" in by_name["org only refusal"][0]
    stores = {name: store for name, _, _, store in unit}
    assert stores["org only refusal"] == stores["settle over the cap"]
    for store in (unit_store, eval_store):
        assert set(store) == {RUN_KEY, f"spend:org:{ORG}:{_today()}"}
