"""The Implementer retry goes through the real spend path (reserve/settle)."""

import pytest

import agents
from test_spend_cap import (  # noqa: F401 - fixtures
    RUN,
    RUN_KEY,
    clean,
    fake_redis,
    llm_world,
    spend,
)

BAD = "def f(:\n"
GOOD = "x = 2\n"


@pytest.fixture
def world(monkeypatch, llm_world):
    """llm_world plus spies on reserve/settle and a captured event list."""
    reserves, settles, events = [], [], []
    real_reserve, real_settle = spend.reserve, spend.settle

    def reserve(*a, **k):
        reserves.append(a)
        return real_reserve(*a, **k)

    def settle(*a, **k):
        settles.append(a)
        return real_settle(*a, **k)

    async def capture(event):
        events.append(event)

    monkeypatch.setattr(spend, "reserve", reserve)
    monkeypatch.setattr(spend, "settle", settle)
    monkeypatch.setattr(agents, "emit_event", capture)
    llm_world.reserves, llm_world.settles, llm_world.events = reserves, settles, events
    return llm_world


async def _drive(w):
    w.transport.side_effect = [BAD, GOOD]
    return await agents._generate_implementer_code(
        "sys",
        "usr",
        path="app.py",
        idea="Fix app.py:1-1",
        original_content="x = 1\n",
        target_file_exists=True,
    )


async def _measure(monkeypatch, w):
    """Uncapped run: the reserve estimates and settled actuals of both calls."""
    monkeypatch.setenv("PER_RUN_COST_CAP_USD", "100")
    await _drive(w)
    r1, r2 = (r[2] for r in w.reserves)
    a1, a2 = (s[3] for s in w.settles)
    w.redis.store.clear()
    spend.take_run_cost_microusd(RUN)
    spend._cap_hit.discard(RUN)
    w.transport.reset_mock()
    for lst in (w.reserves, w.settles, w.events):
        lst.clear()
    return r1, r2, a1, a2


def _cap(monkeypatch, micro):
    monkeypatch.setenv("PER_RUN_COST_CAP_USD", f"{micro / 1_000_000:.6f}")


@pytest.mark.asyncio
async def test_retry_over_cap_fails_with_spend_cap_and_no_second_provider_call(
    monkeypatch, world
):
    r1, r2, a1, _ = await _measure(monkeypatch, world)
    cap = a1 + r2 - 1
    assert r1 <= cap < a1 + r2  # first call fits, the retry reservation does not
    _cap(monkeypatch, cap)
    with pytest.raises(agents.PipelineAbortError) as exc:
        await _drive(world)
    assert exc.value.error_code == "SPEND_CAP_REACHED"
    assert world.transport.await_count == 1
    assert world.redis.store[RUN_KEY] == a1
    assert len(world.reserves) == 2
    assert len(world.settles) == 1


@pytest.mark.asyncio
async def test_retry_within_cap_reserves_and_settles_the_retry(monkeypatch, world):
    r1, r2, a1, a2 = await _measure(monkeypatch, world)
    _cap(monkeypatch, a1 + a2 + r2)
    assert await _drive(world) == GOOD.strip()
    assert [r[0] for r in world.reserves] == [RUN, RUN]
    assert [s[0] for s in world.settles] == [RUN, RUN]
    assert [s[3] for s in world.settles] == [a1, a2]
    assert world.transport.await_count == 2
    assert world.redis.store[RUN_KEY] == a1 + a2
    assert [e.error_code for e in world.events] == ["IMPLEMENTER_OUTPUT_RETRY"]
