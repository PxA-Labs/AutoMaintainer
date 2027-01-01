"""GET /github/app/state: the dashboard's GitHub App panel (ADR 0001, phase 2)."""

from types import SimpleNamespace

import pytest

import agents
from main import get_github_app_state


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


@pytest.mark.asyncio
async def test_role_and_lists_of_the_callers_org(monkeypatch):
    tables = {
        "github_installations": Query([{"id": 42, "account_login": "acme"}]),
        "repositories": Query(None),
    }
    monkeypatch.setattr(agents, "supabase", SimpleNamespace(table=tables.get))

    state = await get_github_app_state({"org_id": "org-1", "role": "admin"})

    assert state == {
        "role": "admin",
        "installations": [{"id": 42, "account_login": "acme"}],
        "repositories": [],
    }
    for query in tables.values():
        assert ("eq", ("org_id", "org-1")) in query.calls
