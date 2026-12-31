"""Pause controls (#676): a paused repository or organization starts no run,
makes no GitHub write and merges nothing, and a merge freeze stops only
merges. Covers the guard, the run pipeline, POST /start, the label trigger,
the task enqueue and the admin routes."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient

import agents
import main
import tasks
import verification
from automaintainer._runtime import github_guard as guard
from automaintainer._runtime import pause
from automaintainer._runtime.agents import PipelineAbortError
from test_agent_merge_policy import (
    APPROVE,
    WRITER,
    WRITER_ID,
    _no_repo_config,
    _setup,
)
from test_pause import PAUSED, FakeSB, org_row, repo_row, use_db
from test_webhook_label_trigger import (  # noqa: F401 - trigger is a fixture
    _process,
    labeled,
    trigger,
    world,
)

REPO_ID = 55


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    monkeypatch.delenv("AUTOMAINTAINER_PAUSED", raising=False)
    monkeypatch.delenv("AUTOMAINTAINER_MERGES_FROZEN", raising=False)


@pytest.fixture
def bound():
    """The guard checks the run's own repository: bind one like _run_pipeline."""
    token = pause.bind_run(REPO_ID)
    yield
    pause.reset(token)


# --- The guard ------------------------------------------------------------------

WRITES = [guard.COMMENT, guard.CREATE_PULL, guard.COMMIT_FILE, guard.MERGE_PR]


@pytest.mark.parametrize("action", WRITES)
def test_guard_refuses_every_write_while_repo_paused(monkeypatch, bound, action):
    use_db(monkeypatch, FakeSB([repo_row(REPO_ID, paused_at=PAUSED)], [org_row()]))

    with pytest.raises(PipelineAbortError) as caught:
        guard.check_write(action, path="app.py")

    assert caught.value.error_code == "RUN_PAUSED"


def test_guard_allows_writes_when_nothing_is_paused(monkeypatch, bound):
    use_db(monkeypatch, FakeSB([repo_row(REPO_ID)], [org_row()]))

    for action in WRITES:
        guard.check_write(action, path="app.py")


def test_guard_merge_freeze_blocks_only_merge(monkeypatch, bound):
    use_db(
        monkeypatch, FakeSB([repo_row(REPO_ID, merges_frozen_at=PAUSED)], [org_row()])
    )

    guard.check_write(guard.COMMENT)
    guard.check_write(guard.CREATE_PULL)
    with pytest.raises(PipelineAbortError) as caught:
        guard.check_write(guard.MERGE_PR)
    assert caught.value.error_code == "MERGES_FROZEN"


def test_guard_deployment_flag_refuses_writes(monkeypatch, bound):
    use_db(monkeypatch, None)
    monkeypatch.setenv("AUTOMAINTAINER_PAUSED", "1")

    with pytest.raises(PipelineAbortError) as caught:
        guard.check_write(guard.COMMENT)
    assert caught.value.error_code == "RUN_PAUSED"


def test_guard_db_error_blocks_merge_not_comment(monkeypatch, bound):
    use_db(monkeypatch, FakeSB([repo_row(REPO_ID)], [org_row()], fail=["repositories"]))

    guard.check_write(guard.COMMENT)
    with pytest.raises(PipelineAbortError):
        guard.check_write(guard.MERGE_PR)


# --- Whole runs -----------------------------------------------------------------

WRITE_METHODS = (
    "create_issue",
    "create_git_ref",
    "create_file",
    "update_file",
    "create_pull",
    "create_issue_comment",
    "merge",
)


def _run_world(monkeypatch, tmp_path, db, merge_policy="human"):
    monkeypatch.setenv("MERGE_POLICY", merge_policy)
    monkeypatch.setenv("AUTOMAINTAINER_WORKSPACE_DIR", str(tmp_path))

    async def fake_exec(*a, **k):
        p = MagicMock()

        async def communicate():
            return (b"", b"")

        p.communicate = communicate
        return p

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)

    async def verified(clone_url, branch, head_sha, *a, **k):
        # A passed verification on the PR head: auto merges need it (#674).
        return verification.VerificationResult(
            verification.PASSED, "ok", head_sha=head_sha
        )

    monkeypatch.setattr(verification, "verify_pr_branch", verified)
    repo, pr, _ = _setup(monkeypatch)
    use_db(monkeypatch, db)
    monkeypatch.setattr(agents, "supabase", db)
    repo.default_branch = "main"
    repo.get_issue.return_value = SimpleNamespace(
        title="Set x",
        body="Set x to 2 in app.py:1-1.",
        assignees=[],
        user=SimpleNamespace(id=WRITER_ID, login=WRITER, type="User"),
    )
    repo.get_contents.return_value = SimpleNamespace(decoded_content=b"x", sha="s")
    repo.get_contents.side_effect = _no_repo_config
    repo.create_pull.return_value = pr
    prompts = []

    async def llm(system, user):
        prompts.append(system)
        return "x = 2" if "Implementer" in system else APPROVE

    monkeypatch.setattr(agents, "run_llm_with_tools", llm)
    return repo, pr, prompts


def _db(**repo_extra):
    return FakeSB(
        [repo_row(REPO_ID, merge_policy=None, **repo_extra)],
        [org_row()],
        tables={"runs": [{"id": "r", "org_id": "org-1", "repository_id": REPO_ID}]},
    )


def _writes(*mocks):
    return [
        (m, name) for m in mocks for name in WRITE_METHODS if getattr(m, name).called
    ]


@pytest.mark.asyncio
async def test_next_run_after_pause_makes_zero_github_writes(monkeypatch, tmp_path):
    db = _db(paused_at=PAUSED)
    repo, pr, prompts = _run_world(monkeypatch, tmp_path, db)

    result = await agents.run_agent_loop(
        "o/r", target_issue=3, run_id="r", repository_id=REPO_ID
    )

    assert result["status"] == "failed"
    assert result["error_code"] == "RUN_PAUSED"
    assert _writes(repo, pr) == []
    assert prompts == []  # no LLM spend either


async def _run_auto(monkeypatch, tmp_path, db, flip):
    repo, pr, _ = _run_world(monkeypatch, tmp_path, db, merge_policy="auto")

    def create_pull(*a, **k):
        flip(db.row("repositories", REPO_ID))  # the pause lands mid-run
        return pr

    repo.create_pull.side_effect = create_pull
    result = await agents.run_agent_loop(
        "o/r",
        target_issue=3,
        run_id="r",
        repository_id=REPO_ID,
        trigger_login=WRITER,
        trigger_github_id=WRITER_ID,
        trigger_source="api",
    )
    return repo, pr, result


@pytest.mark.asyncio
async def test_in_flight_run_makes_zero_merges(monkeypatch, tmp_path):
    repo, pr, result = await _run_auto(
        monkeypatch, tmp_path, _db(), lambda row: row.update(paused_at=PAUSED)
    )

    repo.create_pull.assert_called_once()  # the run really was in flight
    pr.merge.assert_not_called()
    assert result["status"] == "failed"
    assert result["error_code"] == "RUN_PAUSED"


@pytest.mark.asyncio
async def test_in_flight_run_with_merge_freeze_leaves_pr_open(monkeypatch, tmp_path):
    repo, pr, result = await _run_auto(
        monkeypatch, tmp_path, _db(), lambda row: row.update(merges_frozen_at=PAUSED)
    )

    repo.create_pull.assert_called_once()
    pr.merge.assert_not_called()
    assert result["error_code"] == "MERGES_FROZEN"


@pytest.mark.asyncio
async def test_unpaused_run_still_merges(monkeypatch, tmp_path):
    """Control: the same flow merges when nothing is paused, so the tests
    above fail because of the pause and not because of the harness."""
    repo, pr, result = await _run_auto(monkeypatch, tmp_path, _db(), lambda row: None)

    pr.merge.assert_called_once()
    assert result["status"] == "completed"


# --- Entry points ---------------------------------------------------------------

USER = {
    "user_id": "u1",
    "org_id": "org-1",
    "role": "member",
    "email": "e",
    "github_id": 4242,
    "github_login": "octo",
}


@pytest.fixture
def start(monkeypatch):
    async def user():
        return dict(USER)

    main.app.dependency_overrides[main.get_current_user] = user
    monkeypatch.setattr(main, "agent_worker_available", AsyncMock(return_value=True))
    sb = MagicMock()
    repo_q = sb.table.return_value.select.return_value.eq.return_value.eq.return_value
    repo_q.limit.return_value.maybe_single.return_value.execute.return_value = (
        SimpleNamespace(data={"id": 1, "github_installation_id": 2})
    )
    monkeypatch.setattr(agents, "supabase", sb)
    task = MagicMock()
    task.apply_async.return_value = SimpleNamespace(id="celery-1")
    monkeypatch.setattr(main, "run_agent_loop_task", task)
    yield SimpleNamespace(sb=sb, task=task, insert=sb.table.return_value.insert)
    main.app.dependency_overrides.clear()


def _post_start():
    return TestClient(main.app).post("/start", json={"repo_name": "o/r"})


@pytest.mark.parametrize("what", ["repo", "org", "deployment"])
def test_start_refuses_paused_repo_and_org(monkeypatch, start, what):
    repos = [repo_row(1, paused_at=PAUSED if what == "repo" else None)]
    orgs = [org_row(paused_at=PAUSED if what == "org" else None)]
    use_db(monkeypatch, FakeSB(repos, orgs))
    if what == "deployment":
        monkeypatch.setenv("AUTOMAINTAINER_PAUSED", "1")

    response = _post_start()

    assert response.status_code == 409, response.text
    assert response.json()["code"] == "RUN_PAUSED"
    start.task.apply_async.assert_not_called()
    start.insert.assert_not_called()


def test_start_is_503_when_the_pause_state_cannot_be_read(monkeypatch, start):
    use_db(monkeypatch, FakeSB([repo_row(1)], [org_row()], fail=["repositories"]))

    response = _post_start()

    assert response.status_code == 503
    start.task.apply_async.assert_not_called()
    start.insert.assert_not_called()


def test_start_is_allowed_while_only_merges_are_frozen(monkeypatch, start):
    use_db(monkeypatch, FakeSB([repo_row(1, merges_frozen_at=PAUSED)], [org_row()]))

    assert _post_start().status_code == 200
    start.task.apply_async.assert_called_once()


def test_label_trigger_ignored_while_paused(monkeypatch, trigger):  # noqa: F811
    ev = labeled()
    db = world(ev)
    db["repositories"][0]["paused_at"] = PAUSED
    use_db(monkeypatch, db)

    _process(db, ev)

    assert db["runs"] == []
    trigger.task.apply_async.assert_not_called()


def test_label_trigger_ignored_while_org_paused(monkeypatch, trigger):  # noqa: F811
    ev = labeled()
    db = world(ev)
    # PostgREST embeds the organization in the repository row (one read).
    db["repositories"][0]["organizations"] = org_row(paused_at=PAUSED)
    use_db(monkeypatch, db)

    _process(db, ev)

    assert db["runs"] == []
    trigger.task.apply_async.assert_not_called()


def test_label_trigger_still_queues_when_not_paused(monkeypatch, trigger):  # noqa: F811
    ev = labeled()
    db = world(ev)
    use_db(monkeypatch, db)

    _process(db, ev)

    assert len(db["runs"]) == 1
    trigger.task.apply_async.assert_called_once()


def test_merge_pr_refuses_while_paused(monkeypatch, bound):
    use_db(monkeypatch, FakeSB([repo_row(REPO_ID, paused_at=PAUSED)], [org_row()]))
    pr = MagicMock()

    with pytest.raises(PipelineAbortError) as caught:
        agents._merge_pr(pr, 1, "sha")

    assert caught.value.error_code == "RUN_PAUSED"
    pr.merge.assert_not_called()


# --- Admin routes ---------------------------------------------------------------


@pytest.fixture
def api(monkeypatch):
    db = FakeSB(
        [repo_row(4242, "org-1"), repo_row(5353, "org-2")],
        [org_row("org-1"), org_row("org-2")],
    )
    use_db(monkeypatch, db)
    monkeypatch.setattr(agents, "supabase", db)
    http = TestClient(main.app)
    http.db = db

    def as_role(role, org_id="org-1"):
        async def user():
            return {"user_id": "u1", "org_id": org_id, "role": role, "email": "e"}

        main.app.dependency_overrides[main.get_current_user] = user
        return http

    http.as_role = as_role
    yield http
    main.app.dependency_overrides.clear()


REPO_URL = "/repositories/4242/pause"
ORG_URL = "/organizations/pause"


@pytest.mark.parametrize("url", [REPO_URL, ORG_URL])
@pytest.mark.parametrize("role", ["member", "viewer", None])
def test_pause_routes_are_admin_only(api, url, role):
    response = api.as_role(role).put(url, json={"action": "pause"})

    assert response.status_code == 403
    assert api.db.rpcs == []


def test_pause_route_hides_another_orgs_repository(api):
    response = api.as_role("admin").put(
        "/repositories/5353/pause", json={"action": "pause"}
    )

    assert response.status_code == 404
    assert api.db.rpcs == []


@pytest.mark.parametrize("role", ["owner", "admin"])
def test_admin_pauses_a_repository_through_the_audited_function(api, role):
    response = api.as_role(role).put(
        REPO_URL,
        # The actor and the org come from the token, never from the body.
        json={"action": "pause", "reason": "incident", "changed_by": "someone-else"},
    )

    assert response.status_code == 200, response.text
    ((name, params),) = api.db.rpcs
    assert name == "set_pause_state"
    assert params["p_org_id"] == "org-1"
    assert params["p_repository_id"] == 4242
    assert params["p_action"] == "pause"
    assert params["p_reason"] == "incident"
    assert params["p_changed_by"] == "u1"
    assert api.db.row("repositories", 4242)["paused_at"]


def test_admin_unpauses_and_freezes_a_repository(api):
    client = api.as_role("admin")
    client.put(REPO_URL, json={"action": "pause"})
    client.put(REPO_URL, json={"action": "unpause"})
    client.put(REPO_URL, json={"action": "freeze_merges"})
    client.put(REPO_URL, json={"action": "unfreeze_merges"})

    assert [p["p_action"] for _, p in api.db.rpcs] == [
        "pause",
        "unpause",
        "freeze_merges",
        "unfreeze_merges",
    ]


def test_admin_pauses_the_token_organization(api):
    response = api.as_role("owner").put(
        ORG_URL, json={"action": "pause", "org_id": "org-2"}
    )

    assert response.status_code == 200, response.text
    ((name, params),) = api.db.rpcs
    assert name == "set_pause_state"
    assert params["p_org_id"] == "org-1"  # not the body's org-2
    assert params["p_repository_id"] is None
    assert params["p_action"] == "pause"
    assert params["p_changed_by"] == "u1"
    assert api.db.row("organizations", "org-1")["paused_at"]
    assert api.db.row("organizations", "org-2")["paused_at"] is None


def test_reason_is_limited_to_500_characters(api):
    response = api.as_role("admin").put(
        REPO_URL, json={"action": "pause", "reason": "x" * 501}
    )

    assert response.status_code == 422
    assert api.db.rpcs == []


@pytest.mark.parametrize(
    "body", [{"paused": True}, {"action": "stop"}, {"action": "pause", "x": 1}]
)
def test_pause_body_needs_a_known_action(api, body):
    response = api.as_role("admin").put(REPO_URL, json=body)

    if body.get("action") == "pause":
        assert response.status_code == 200  # extra keys are ignored
    else:
        assert response.status_code == 422
        assert api.db.rpcs == []
