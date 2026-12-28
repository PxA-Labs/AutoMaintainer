# AutoMaintainer safety rails: what any added autonomy must keep

All paths are relative to `backend/` unless noted. I read the code only and changed nothing. "Gap" means a limit the code or its docs admit to, or something I checked and found missing. Gaps I could not confirm are marked UNVERIFIED.

## 1. MERGE_POLICY and the per-repo merge policy
- **What it prevents:** the agent merging its own PRs unless an operator has allowed it.
- **Where it is enforced:**
  - `automaintainer/_runtime/merge_policy.py:38-40` sets the order `human < ci < auto`, with `human` as the default.
  - `deployment_ceiling()` (:54-66) turns an unknown value into `human`.
  - `effective()` (:79-92) takes the stricter of the deployment ceiling and the repo setting.
  - `resolve_for_run()` (:155) fails closed to `human` when the setting cannot be read or a row is missing (docstring :14-24).
  - The API refuses a repo setting looser than the ceiling with a 422 (`main.py:1242-1249`). Changes go through a database function that writes an audit row (`main.py:1255-1266`).
  - The merge decision itself is made in `automaintainer/_runtime/agents.py:3693-3747`. The merge is pinned to the reviewed head SHA (`agents.py:3366`, `pr.merge(..., sha=head_sha)`).
- **Gaps:**
  - **Under `auto`, test results do not gate the merge.** `should_merge` is set from `policy == "auto"` (`agents.py:3711`). Only `ci` calls `_ci_checks_passed` (:3716). Under `auto`, the verification output reaches only the Maintainer model's prompt (:3609). README.md:245 confirms that `auto` merges "without running any tests".
  - `MERGE_POLICY` must be set identically on the API and on every worker. If they differ, the dashboard shows a different ceiling from the one runs follow (docs/DEPLOYMENT.md:647).
  - Under `ci`, the checks are evaluated once, right after the PR opens, so the run usually holds the PR for a human (DEPLOYMENT.md:647).

## 2. Trust checks (`_runtime/trust.py`)
- **What it prevents:** a prompt-injected run, or a run started by an outsider, getting merged automatically. The reason given: a compromised run controls both the change and the model's approval (docstring :1-7).
- **Where it is enforced:**
  - `check_actors()` (:162-199) requires every actor who caused the run to have `admin` or `write` permission (:73). Every actor is identified by numeric GitHub id and resolved to their current login (:133-159).
  - It fails closed. A missing id, a bot, a non-collaborator or a deleted account counts as "untrusted". A failed lookup counts as "check failed" (:41-50).
  - The issue's author must also be trusted (:20-23).
  - It is the last gate before a merge (`agents.py:3740-3747`), and `_trigger_trust` is defined at `agents.py:3462`.
- **Gaps:**
  - A trusted trigger vouches for the run, not for the repository content the run reads (:54-55). VERIFICATION.md:342-351 says an injection payload in the README of a run a writer started can still merge under `ci`/`auto`.
  - There is no bot allowlist (:50-52), so autonomous self-started runs could never auto-merge without redesigning this gate.

## 3. Change limits and the denylist
- **What it prevents:** sprawling rewrites, and edits to CI, the build, lockfiles, secrets, the test-runner configuration (which could fake a passing test run, #480) and AutoMaintainer's own config.
- **Where it is enforced:**
  - Defaults are 10 files and 500 lines (`automaintainer/_runtime/change_limits.py:51-52`). The default denylist is at :77-125.
  - Limits are read from the **base branch** `.automaintainer.yml` (:16-19, `agents.py:2807-2823`), so a change cannot relax its own limits.
  - An unreadable config fails closed, and then no path may be committed (`agents.py:2808-2845`).
  - Violations are sticky across iterations (`agents.py:2854-2870`) and block a merge (`agents.py:3733-3739`).
  - A denied path is refused before anything is committed. The run aborts with `PROTECTED_PATH` (`agents.py:3118-3133`, `_refuse_protected_change` :2875-2903).
- **Gaps:**
  - By the module's own account (:65-76) the denylist is partial. Test files and the modules tests load are not denied, and a custom `test_command` entry point is unprotected unless the repo adds it to its own denylist.
  - The limits are checked one file at a time, because the Implementer rewrites one file per iteration (:49-50). A multi-file autonomous agent needs whole-diff accounting; `find_violations` (:322) already accepts a sequence of file changes.
  - Doc drift: the module docstring (:3-5) says over-limit changes are "not refused", but since #488 a denied path is refused.

## 4. Protected paths
- **Where it is enforced:** `PROTECTED = (".automaintainer.yml",)` (`change_limits.py:127`). `denied_by()` checks it before the `allow` list (:287-296), so no repo setting can exempt it. The reason is that this one file holds both the change limits and the verification command (:21-22).
- **Gap:** only that one file is protected unconditionally. Everything else on the denylist can be exempted with `allow`.

## 5. Verification and the Docker sandbox
- **What it prevents:** untrusted repository test code running on the API/worker host, and unverified heads merging under `ci`.
- **Where it is enforced:**
  - Local execution is refused unless `VERIFY_ALLOW_LOCAL=true` (`automaintainer/_runtime/verification.py:159-179`). The local fallback keeps only an allowlisted set of environment variables (:73-83).
  - Test timeouts are capped at 900 s (:57).
  - The Docker sandbox runs each command in a fresh container (`automaintainer/runners/docker_sandbox.py:266-298`): `--network none`, a read-only root filesystem, `--cap-drop=ALL`, `no-new-privileges`, limits on processes, memory and CPU (swap equal to memory), a non-root user, and a fixed entrypoint. The host network is refused (:195), the code is copied in as a tar archive with no bind mount, and gVisor is optional (:20).
  - Under `ci`, the `automaintainer/verification` commit status must be `success`; if it is missing, that counts as a failure (`agents.py:3317-3320`).
  - Under `ci`, failing to post that status aborts the run (`agents.py:2763-2769`).
- **Gaps:**
  - Anyone who can reach the Docker daemon is root-equivalent on its host (docker_sandbox.py:29-31).
  - The local runner does not stop file reads or network access (verification.py:15-17).
  - Setting `VERIFY_CHANGES=false` skips verification entirely (:145-152).
  - The sandbox is not applied to agent tool use, only to running tests.

## 6. Rate limits and LLM budget
- **Where it is enforced:**
  - Per-key token buckets: `GROQ_REQUESTS_PER_MINUTE` defaults to 30 and `GROQ_TOKENS_PER_MINUTE` to 6000 (`automaintainer/_runtime/rate_limiter.py:229-231`).
  - A single request larger than any key's per-minute budget is refused (:312-317).
  - Keys are rotated and benched after repeated errors (:27-28).
  - `/assist/inline` has per-user, per-org and daily request quotas (`quotas.py:7-9`, `main.py:1396-1403`).
  - Runs are bounded by `max_iterations` (`agents.py:3847-3855`, default 3 without an engine) and a Celery soft/hard time limit of 1800/1920 s (`tasks.py:260-261`).
  - The database allows only one active run per (repository, issue) (`main.py:860-870`).
- **Gaps:**
  - I found **no per-run or per-org token or dollar cap on agent runs**. I searched for "budget" and similar terms; the only cost figure is a metric (`telemetry_metrics.py:12-15`). Treat "no cap exists" as UNVERIFIED beyond that search.
  - Without Redis, the assist quotas fail open and count per process (`quotas.py:23-28`).
  - Anyone with the triage role can start runs through the label trigger, and those runs spend LLM budget (DEPLOYMENT.md:645).

## 7. Auth and tenant isolation
- **Where it is enforced:**
  - Every org-scoped route goes through `get_current_user` (`main.py:278-341`): a Supabase token plus an accepted org membership, otherwise 403.
  - `require_write_role` blocks viewers from write routes (:356-367).
  - `validate_repo_access` filters by `org_id` (:370-393).
  - `AUTH_DEV_BYPASS` is ignored in production (:155-171).
  - In GitHub App mode, every call uses an installation token for that repository, with no fallback to a global PAT (`automaintainer/_runtime/github_app.py:5-21`, refusal at :590-598). Tokens are not minted for suspended installations (:365-378).
  - The merge-policy read is also scoped by `org_id` (`merge_policy.py:142-143`).
- **Gaps:**
  - `pat` mode uses one PAT across all tenants (github_app.py:13-17).
  - Isolation depends on the application adding `org_id` filters, because the backend uses the service key (`main.py:741`). Whether row-level security covers every table is UNVERIFIED: 5 of the 8 migration files contain "enable row level security".

## 8. Terminal gate
- **Where it is enforced:** `terminal_ws` (`main.py:2465-2512`) checks, in order: an exact Origin match, then the token, then `ENABLE_TERMINAL=true`, then that the user is on `TERMINAL_ADMIN_USER_IDS`, then that the repo belongs to the caller's org. The shell environment is allowlisted (:2314-2366), and the dev bypass alone never grants a shell (:409-410).
- **Gap (documented at `main.py:2302-2307`):** the shell runs as the API's OS user. It can read `/proc/<pid>/environ`, `backend/.env` and every tenant's clone. The comment says not to enable it on shared deployments.

## 9. Agent worker check
- **What it prevents:** runs that sit in "queued" forever because no worker will pick them up.
- **Where it is enforced:** `worker_probe.agent_worker_available()` (`worker_probe.py:156-185`) runs before the run row is created (`main.py:820-830`) and in the label trigger. A broker error or a timeout returns False.
- **Gaps:**
  - `AGENT_WORKER_CHECK=false` turns it off, even in production; it only logs a warning (:139-153).
  - A label added while no worker is available is dropped and not retried (DEPLOYMENT.md:645).

## Cross-cutting
- **Prompt injection:** untrusted text is wrapped in `<untrusted-data>` blocks the model cannot break out of (`agents.py:1209-1234`). Output that contains such tags is rejected (:669).
- **Other Maintainer gates:**
  - A review comment that could not be posted blocks the merge (`agents.py:3724-3727`).
  - So does a diff the model saw only partially (:3728-3732, `_review_diff_incomplete` :3299).
  - The optional ADK Reviewer must return the same `MaintainerDecision` (:3622-3654), so it passes through the same gates.

## What a more autonomous version must keep
1. Fix the `auto` gap first: require the verification status under `auto` too.
2. Keep trust, change limits and the merge policy as deterministic code outside any model's reach.
3. Self-initiated runs (Hermes-style scheduled or self-directed work) have no trusted human trigger. By design (trust.py:50-52) they must end as PRs held for a human unless a new, audited trust path is designed.
4. Add a per-run and per-org LLM spend cap before adding loops or more agents.
5. Extend the change limits to multi-file, whole-diff accounting.
6. Sandbox any new agent tool execution, not just test runs.

## Sources
- `backend/automaintainer/_runtime/merge_policy.py`
- `backend/automaintainer/_runtime/trust.py`
- `backend/automaintainer/_runtime/change_limits.py`
- `backend/automaintainer/_runtime/agents.py`
- `backend/automaintainer/_runtime/verification.py`
- `backend/automaintainer/runners/docker_sandbox.py`
- `backend/automaintainer/_runtime/rate_limiter.py`
- `backend/automaintainer/_runtime/github_app.py`
- `backend/quotas.py`
- `backend/main.py`
- `backend/worker_probe.py`
- `backend/tasks.py`
- `backend/telemetry_metrics.py`
- `README.md`
- `docs/DEPLOYMENT.md`
- `docs/VERIFICATION.md`
- No external URLs: this task needed only the repository.
