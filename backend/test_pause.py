"""Pause and merge-freeze state (#676): pause.pause_state reads the
deployment flags and the repository and organization rows, and fails closed
for merges when the database cannot be read."""

from types import SimpleNamespace

import pytest

import agents
from automaintainer._runtime import pause

PAUSED = "2026-12-29T10:00:00+00:00"


class FakeQuery:
    """The subset of the postgrest query builder the pause code may use."""

    def __init__(self, client, name):
        self.client, self.name = client, name
        self.filters, self.single, self.writing = [], False, False
        self.columns = ""

    def select(self, columns="*", *args, **kwargs):
        self.columns = columns
        return self

    def __getattr__(self, method):
        # select, limit, order, in_, ... : chainable and ignored.
        def chain(*args, **kwargs):
            if method in ("update", "insert", "upsert", "delete"):
                self.writing = True
            return self

        return chain

    def eq(self, col, val):
        self.filters.append((col, val))
        return self

    def maybe_single(self):
        self.single = True
        return self

    def execute(self):
        embeds_org = "organizations(" in self.columns
        if self.name in self.client.fail or (
            embeds_org and "organizations" in self.client.fail
        ):
            raise RuntimeError(f"{self.name} unavailable")
        if self.writing:
            return SimpleNamespace(data=[])
        rows = [
            dict(r)
            for r in self.client.tables.get(self.name, [])
            if all(r.get(c) == v for c, v in self.filters)
        ]
        if embeds_org:
            orgs = self.client.tables["organizations"]
            for r in rows:
                found = [o for o in orgs if o["id"] == r.get("org_id")]
                r["organizations"] = dict(found[0]) if found else None
        if self.single:
            return SimpleNamespace(data=rows[0]) if rows else None
        return SimpleNamespace(data=rows)


class FakeSB:
    """In-memory repositories and organizations; every other table is empty
    and accepts writes, so a whole run can use it as its database."""

    def __init__(self, repositories=(), organizations=(), tables=None, fail=()):
        self.tables = {
            "repositories": [dict(r) for r in repositories],
            "organizations": [dict(o) for o in organizations],
            **(tables or {}),
        }
        self.fail = set(fail)
        self.rpcs = []

    def table(self, name):
        return FakeQuery(self, name)

    def row(self, table, row_id):
        (row,) = [r for r in self.tables[table] if r["id"] == row_id]
        return row

    def rpc(self, name, params):
        client = self
        client.rpcs.append((name, dict(params)))

        class Call:
            def execute(self):
                p = params
                if p["p_repository_id"] is None:
                    rows = [
                        r
                        for r in client.tables["organizations"]
                        if r["id"] == p["p_org_id"]
                    ]
                else:
                    rows = [
                        r
                        for r in client.tables["repositories"]
                        if r["id"] == p["p_repository_id"]
                        and r["org_id"] == p["p_org_id"]
                    ]
                if not rows:
                    from postgrest.exceptions import APIError

                    raise APIError({"message": "not found", "code": "P0002"})
                (row,) = rows
                act = p["p_action"]
                if act == "pause":
                    row["paused_at"], row["pause_reason"] = PAUSED, p["p_reason"]
                elif act == "unpause":
                    row["paused_at"], row["pause_reason"] = None, None
                elif act == "freeze_merges":
                    row["merges_frozen_at"] = PAUSED
                elif act == "unfreeze_merges":
                    row["merges_frozen_at"] = None
                return SimpleNamespace(data=dict(row))

        return Call()


def repo_row(repo_id=55, org_id="org-1", **extra):
    return {
        "id": repo_id,
        "org_id": org_id,
        "paused_at": None,
        "pause_reason": None,
        "merges_frozen_at": None,
        **extra,
    }


def org_row(org_id="org-1", **extra):
    return {
        "id": org_id,
        "paused_at": None,
        "pause_reason": None,
        "merges_frozen_at": None,
        **extra,
    }


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    monkeypatch.delenv("AUTOMAINTAINER_PAUSED", raising=False)
    monkeypatch.delenv("AUTOMAINTAINER_MERGES_FROZEN", raising=False)


def postgrest_pause_read(client):
    """pause._read served from an in-memory PostgREST-style fake. The SQL
    itself runs on PostgreSQL in tests/rls (test_pause_state_reads_postgres)."""
    cols = "paused_at, pause_reason, merges_frozen_at"

    def read(repository_id):
        if client is None:
            return None
        query = client.table("repositories").select(f"{cols}, organizations({cols})")
        data = query.eq("id", repository_id).limit(1).execute().data
        return data[0] if data else {}

    return read


def use_db(monkeypatch, db):
    monkeypatch.setattr(agents, "get_supabase", lambda: db)  # the rest of a run
    monkeypatch.setattr(pause, "_read", postgrest_pause_read(db))
    return db


def test_deployment_flag_pauses_everything(monkeypatch):
    use_db(monkeypatch, None)
    monkeypatch.setenv("AUTOMAINTAINER_PAUSED", "1")

    assert pause.pause_state(1)
    assert pause.pause_state(1, for_merge=True)


def test_merge_freeze_flag_only_blocks_merges(monkeypatch):
    use_db(monkeypatch, None)
    monkeypatch.setenv("AUTOMAINTAINER_MERGES_FROZEN", "true")

    assert pause.pause_state(1) is None
    assert pause.pause_state(1, for_merge=True)


@pytest.mark.parametrize("value", ["1", "true", "yes", "on", "ON"])
def test_truthy_flag_values_pause(monkeypatch, value):
    use_db(monkeypatch, None)
    monkeypatch.setenv("AUTOMAINTAINER_PAUSED", value)

    assert pause.pause_state(1)


@pytest.mark.parametrize("value", ["0", "false", "", "no"])
def test_falsy_flag_values_do_not_pause(monkeypatch, value):
    use_db(monkeypatch, None)
    monkeypatch.setenv("AUTOMAINTAINER_PAUSED", value)

    assert pause.pause_state(1) is None


def test_repo_paused_at_and_org_paused_at_each_pause(monkeypatch):
    repo_paused = FakeSB(
        [repo_row(paused_at=PAUSED, pause_reason="incident")], [org_row()]
    )
    org_paused = FakeSB([repo_row()], [org_row(paused_at=PAUSED)])
    neither = FakeSB([repo_row()], [org_row()])

    use_db(monkeypatch, repo_paused)
    assert "incident" in pause.pause_state(55)
    use_db(monkeypatch, org_paused)
    # The organization is found through the repository row.
    assert pause.pause_state(55)
    use_db(monkeypatch, neither)
    assert pause.pause_state(55) is None


def test_other_repository_and_org_are_not_paused(monkeypatch):
    db = FakeSB(
        [repo_row(55, "org-1"), repo_row(56, "org-2", paused_at=PAUSED)],
        [org_row("org-1"), org_row("org-2", paused_at=PAUSED)],
    )
    use_db(monkeypatch, db)

    assert pause.pause_state(55) is None
    assert pause.pause_state(56)


def test_freeze_columns_count_only_for_merges(monkeypatch):
    use_db(monkeypatch, FakeSB([repo_row(merges_frozen_at=PAUSED)], [org_row()]))
    assert pause.pause_state(55) is None
    assert pause.pause_state(55, for_merge=True)

    use_db(monkeypatch, FakeSB([repo_row()], [org_row(merges_frozen_at=PAUSED)]))
    assert pause.pause_state(55) is None
    assert pause.pause_state(55, for_merge=True)


@pytest.mark.parametrize("table", ["repositories", "organizations"])
def test_db_read_error_fails_closed_for_merges(monkeypatch, table):
    use_db(monkeypatch, FakeSB([repo_row()], [org_row()], fail=[table]))

    reason = pause.pause_state(55, for_merge=True)

    assert reason == "pause state could not be read"
    # Entry points need the error itself, to answer 503 or retry.
    with pytest.raises(Exception):
        pause.pause_state(55)


def test_no_database_or_no_repository_id_uses_only_env_flags(monkeypatch):
    use_db(monkeypatch, None)
    assert pause.pause_state(55) is None
    assert pause.pause_state(55, for_merge=True) is None

    # A failing database is never read without a repository id.
    use_db(monkeypatch, FakeSB(fail=["repositories", "organizations"]))
    assert pause.pause_state(None) is None
    assert pause.pause_state(None, for_merge=True) is None


def test_missing_repository_row_blocks_merges_only(monkeypatch):
    # The organization cannot be checked without the row: fail closed.
    use_db(monkeypatch, FakeSB([], [org_row(paused_at=PAUSED)]))

    assert pause.pause_state(55, for_merge=True) == "pause state could not be read"
    assert pause.pause_state(55) is None


def test_pause_state_reads_the_database_once(monkeypatch):
    db = use_db(monkeypatch, FakeSB([repo_row()], [org_row(paused_at=PAUSED)]))
    calls = []
    table = db.table
    monkeypatch.setattr(db, "table", lambda name: calls.append(name) or table(name))

    assert pause.pause_state(55)
    assert calls == ["repositories"]
