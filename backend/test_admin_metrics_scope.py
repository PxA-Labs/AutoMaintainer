from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

import agents
from main import get_admin_metrics


class Query:
    def __init__(self, result):
        self.result = result
        self.filters = []

    def select(self, *_columns):
        return self

    def eq(self, column, value):
        self.filters.append((column, value))
        return self

    def order(self, *_args, **_kwargs):
        return self

    def limit(self, *_args, **_kwargs):
        return self

    def gte(self, *_args, **_kwargs):
        return self

    def maybe_single(self):
        return self

    def execute(self):
        return self.result


class Supabase:
    def __init__(self):
        self.queries = {}
        self.responses = {
            "org_health": [
                {
                    "org_id": "org-1",
                    "org_name": "Acme",
                    "slug": "acme",
                    "plan": "team",
                    "member_count": 1,
                    "repo_count": 1,
                    "active_runs": 0,
                    "runs_24h": 0,
                    "failed_24h": 0,
                    "estimated_cost_30d_usd": 0,
                    "last_run_at": None,
                }
            ],
            "recent_runs_detailed": [],
            "daily_usage_summary": [],
            "organization_members": {"role": "admin"},
        }

    def table(self, name):
        query = Query(SimpleNamespace(data=self.responses[name]))
        self.queries[name] = query
        return query


@pytest.mark.asyncio
async def test_admin_metrics_filter_every_view_to_current_org(monkeypatch):
    supabase = Supabase()
    monkeypatch.setattr(agents, "supabase", supabase)

    metrics = await get_admin_metrics("org-1", "user-1")

    assert metrics["organizations"][0]["org_id"] == "org-1"
    assert all(
        ("org_id", "org-1") in supabase.queries[name].filters
        for name in ("org_health", "recent_runs_detailed", "daily_usage_summary")
    )


@pytest.mark.asyncio
async def test_admin_metrics_last_30_days_are_per_day(monkeypatch):
    # #724: each bar used to show its whole month's usage.
    now = datetime.utcnow()
    days = [(now - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(30)]
    by_month = {}
    for day in days:
        by_month.setdefault(day[:7], []).append(day)
    first, second = max(by_month.values(), key=len)[:2]
    month = first[:7] + "-01T00:00:00+00:00"
    rows = [(first, 100, 1), (second, 300, 3)]

    metrics = await _metrics(
        monkeypatch,
        daily_usage_summary=[
            {
                "org_id": "org-1",
                "day": day,
                "event_type": "llm_tokens_consumed",
                "total_quantity": tokens,
                "total_estimated_cost_cents": cents,
            }
            for day, tokens, cents in rows
        ],
        # What the old month-grouped query would have returned.
        monthly_usage_summary=[
            {
                "org_id": "org-1",
                "month": month,
                "event_type": "llm_tokens_consumed",
                "total_quantity": 400,
                "total_estimated_cost_cents": 4,
            }
        ],
    )

    daily = {d["date"]: d for d in metrics["usage"]["last30Days"]}
    assert (daily[first]["tokens"], daily[first]["costCents"]) == (100, 1)
    assert (daily[second]["tokens"], daily[second]["costCents"]) == (300, 3)
    assert metrics["usage"]["totalTokens"] == 400


async def _metrics(monkeypatch, **responses):
    supabase = Supabase()
    supabase.responses.update(responses)
    monkeypatch.setattr(agents, "supabase", supabase)
    return await get_admin_metrics("org-1", "user-1")


@pytest.mark.asyncio
async def test_admin_metrics_refuse_a_non_admin(monkeypatch):
    with pytest.raises(HTTPException) as refused:
        await _metrics(monkeypatch, organization_members={"role": "member"})
    assert refused.value.status_code == 403
