"""GET /runs/{run_id}/logs: the live-log poll (ADR 0001, phase 4)."""

import uuid
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

import agents
from main import list_run_logs

RUN = uuid.uuid4()
LOG_ID = str(uuid.uuid4())


class Query:
    def __init__(self, data):
        self.data, self.calls = data, []

    def __getattr__(self, name):
        def record(*args, **_kwargs):
            self.calls.append((name, args))
            return self

        return record

    def execute(self):
        return SimpleNamespace(data=self.data)


@pytest.fixture
def tables(monkeypatch):
    tables = {"runs": Query({"id": str(RUN)}), "logs": Query([{"id": LOG_ID}])}
    monkeypatch.setattr(agents, "supabase", SimpleNamespace(table=tables.get))
    return tables


@pytest.mark.asyncio
async def test_rows_after_the_cursor_of_the_callers_org(tables):
    result = await list_run_logs(RUN, "org-1", f"2026-12-31T10:00:00.5Z,{LOG_ID}")

    assert result == {"run_id": str(RUN), "logs": [{"id": LOG_ID}]}
    calls = tables["logs"].calls
    assert ("eq", ("org_id", "org-1")) in calls
    ts = "2026-12-31T10:00:00.500000+00:00"
    assert (
        "or_",
        (f'created_at.gt."{ts}",and(created_at.eq."{ts}",id.gt.{LOG_ID})',),
    ) in calls


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "after",
    ["garbage", f"2026-12-31T10:00:00Z,{LOG_ID}),id.gt.0", "2026-12-31T10:00:00Z,x"],
)
async def test_a_bad_cursor_is_refused_not_passed_to_the_filter(tables, after):
    with pytest.raises(HTTPException) as err:
        await list_run_logs(RUN, "org-1", after)
    assert err.value.status_code == 422
    assert all(name != "or_" for name, _ in tables["logs"].calls)


@pytest.mark.asyncio
async def test_another_orgs_run_is_not_found(tables):
    tables["runs"].data = None
    with pytest.raises(HTTPException) as err:
        await list_run_logs(RUN, "org-2", None)
    assert err.value.status_code == 404
