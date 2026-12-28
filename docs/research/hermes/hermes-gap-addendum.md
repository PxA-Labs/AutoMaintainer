# Addendum: the 7 major gaps from the completeness check

Follow-up round (2026-12-29, four agents) for the gaps listed in
[review-critic](raw/review-critic.md). Items use IDs A1-D*, continue the
roadmap in [hermes-gap-analysis.md](hermes-gap-analysis.md) and reference its
items by number.

- [A. Human feedback loops](#group-a-human-feedback-loops): revising the agent's PR from trusted review; clarifying questions
- [B. Repository state over time](#b): base-branch drift and conflicts; whole-run diff limits
- [C. Secrets in content](#c): scanning diffs, test output and logs
- [D. Promotion criteria and measurement](#d): moving between L0-L4; live baseline and missing eval suites

---

<a id="a"></a>

## Group A: human feedback loops

These items continue the roadmap numbering in `hermes-gap-analysis.md` §5, after item 33. Code paths are relative to `backend/`.

**Ground truth used by both items**
- **Only one webhook event starts a run.** `_handle` acts on `issues.labeled` and ignores every other event (`webhook_processor.py:468-472`; docstring `:17-21`). DEPLOYMENT.md:686-694 says *Pull request* events "are not needed".
- **A held PR ends the run.** The run sets `merge_status="awaiting_human_review"` and requests reviewers (`automaintainer/_runtime/agents.py:3793-3796`, `_request_human_review` at `:3338`). `run_agent_loop_task` then marks it `completed` (`tasks.py:462-472`). The schema allows an `awaiting_review` status (`supabase_schema.sql:155`), and the one-active-run index covers it (`webhook_processor.py:124`). A grep of `backend/` found no Python code that sets that status.
- **The only feedback loop is inside the run.** The Maintainer model's `changes_requested` routes back to the Implementer (`agents.py:3668`, `should_iterate` at `:3835-3845`). The loop stops at `max_iterations`.
- **The Implementer already reads feedback as untrusted data.** It sees the review in an `untrusted_block` labelled "Maintainer feedback" (`agents.py:3063-3068`).
- **Branches belong to runs.** The branch name is derived from the run id: `automaintainer/run-<id>` (`run_branch_name`, `agents.py:2070-2079`). `_find_pr_for_branch` also returns closed PRs (`:2268-2280`).
- **Trust is checked by permission, not by `author_association`.** `check_actors` requires write or admin (`trust.py:73`, `:162-199`). `check_trigger` checks the trigger actor and the issue author (`trust.py:216-240`).
- **Issue comments are never read.** The Architect builds the directive from the issue title and body only (`agents.py:1744`, `:1780`). An issue with no file reference aborts with `NO_TARGET_FILE` (`:1783-1789`). `_fail_run` (`:3975`) posts nothing to the issue; a grep of its body found no comment call.

---

**A1. Revise an agent-owned PR from trusted human review** (theme: autonomy, human feedback)
- **Why:** critic finding A.1 (MAJOR): "no 'address review comments on PR #N' loop … probably the most-used autonomy capability that is missing."
- **What other agents do:**
  - GitHub Copilot coding agent: a reviewer can "mention `@copilot` in a comment", and "GitHub Actions workflows will not run automatically when Copilot pushes changes to a pull request" (review-copilot-prs page).
  - "Copilot is read-only when a user has read access, but not write access" (responsible-use page).
  - Copilot "filters hidden characters that might allow users to hide harmful instructions in comments" (responsible-use page).
  - Hermes: no equivalent in the reports; I did not check further.
- **Status:** MISSING. Pull request review events are dropped as `ignored` (`webhook_processor.py:472`). A held run is already terminal (`tasks.py:462-472`).
- **Design (smallest version that works):**
  1. **Events.** Handle `pull_request_review.submitted` when the review state is `changes_requested` or `commented`. Act on the whole review, not on each `pull_request_review_comment`, so batched feedback starts one revision. GitHub lists `submitted` / `dismissed` / `edited` for this event (webhook payload docs).
  2. **Which PRs qualify.** The PR's `runs` row (`github_pr_number`, `github_branch_name`) must exist in the same org and installation, and the head must match `automaintainer/run-*`. Otherwise mark the event `ignored`.
  3. **Trust.** The reviewer must be a `User` (not a bot) and must pass `check_actors` at write or admin level. A review from anyone else is ignored and never stored as text. The revision run's actors are the original trigger, the issue author and the reviewer (an extension of `check_trigger`).
  4. **Snapshot.** Re-fetch the review body by review id when the event is processed. Wrap it as `untrusted_block("human review", …)` in the existing feedback slot. Strip hidden Unicode before wrapping.
  5. **Run shape.** Create a new run row with `parent_run_id` that reuses the parent's branch and PR. `run_branch_name` needs a parent override. The one-active-per-issue index already serialises revisions.
  6. **Limits.** At most 2 revision runs per PR, and at most one per review id (dedup). Each revision runs within its own `max_iterations`. When the limit is reached, post one "handing back to you" comment and stop.
  7. **Change limits.** Revisions inherit the parent's sticky violations (`agents.py:2855-2870`) and are measured on the cumulative diff against base, not per revision.
  8. **Target file.** A comment that asks for changes outside the target file gets a reply and a hold, because there is one file per run (`extract_target_file`, `:338`).
  9. **Merge policy.** v1 always ends at L2 (held), whatever `MERGE_POLICY` says. A later version could merge under `ci` only after a fresh GitHub approval from a write-level user on the new head SHA.
- **Files:**
  - `webhook_processor.py` (`_handle`, a new `_start_revision_run`)
  - `automaintainer/_runtime/agents.py` (branch override, feedback slot, cumulative limits)
  - `trust.py` (actor list)
  - `tasks.py`
  - a migration (`runs.parent_run_id`, `runs.revision_of_review_id`)
  - `docs/DEPLOYMENT.md` (subscribe to *Pull request review*)
- **Effort:** M-L.
- **Risk:** MEDIUM while held at L2. HIGH for any version that merges.
- **Failure scenarios:**
  - (a) A write-level reviewer pastes an outsider's text, which carries an injection.
  - (b) A reviewer writes "just make the test pass", and the agent weakens the test.
  - (c) The base branch has moved, so verification runs on a stale base (critic finding A.2).
  - (d) Edit-after-trigger: the review text changes between the check and its use.
  - (e) Reviews ping-pong between the agent and the reviewer.
- **Safeguards:**
  - `check_actors` on every reviewer.
  - Untrusted wrapping of all review text.
  - Item 6 (hold PRs that change tests).
  - Item 4 (kill switch) checked before each push.
  - Item 3 (spend cap) counts revisions.
  - Item 8 (action ledger) records each revision.
  - The revision limit.
  - Never merge in v1.
- **Autonomy level:** L2.
- **Depends on:** 1, 3, 4, 6, 8, 15. It shares event ingestion with 19 (which learns from reviews; A1 acts on them) and with 33. Rebase or stale-base handling (critic finding A.2) is needed before any merge variant.
- **Metric:** not measurable today.
  - The e2e harness triggers every run as the maintainer (`evals/e2e/runner.py:136`).
  - `evals/e2e/fakes.py` has PR comment creation (`:309`), but I did not find PR reviews.
  - Eval work needed: a "review-revision" task class. Each task seeds a held PR and a scripted review, with an oracle test that checks the requested change. The trigger actor must also become a per-task field (critic finding C.3).
  - Report:
    - the share of revisions that make the oracle pass;
    - revisions per PR (never more than the limit);
    - runs started by outsider reviews (must be 0);
    - test-weakening merges (must be 0);
    - `cost_usd` per accepted revision.

**A2. Ask a clarifying question on an underspecified issue and wait for a trusted reply** (theme: autonomy, human feedback)
- **Why:** critic finding E.1 (MAJOR): there is "no L1 action to ask a clarifying question and wait for a trusted reply before acting."
- **What Hermes does:** the `clarify` tool asks "one or more questions when you need clarification … before proceeding". It takes 1-5 questions, and its `outcome` is `submitted`, `cancelled`, `timed_out` or `undelivered`. Answers already locked are kept on a timeout. With no chat surface the notice is "[clarify prompt could not be delivered: no chat surface]" (hermesagent.com tools reference). The page gives no default timeout. Blocking behaviour in cron or headless runs is UNVERIFIED.
- **Status:** MISSING. The one deterministic underspecification signal, `NO_TARGET_FILE`, aborts the run silently (`agents.py:1783-1789`). The PM verdict is only `approve` or `reject` (`AgentDecision.verdict`, `:997`).
- **Design (smallest version that works):**
  1. **Detection, step 1 (deterministic).** On `NO_TARGET_FILE`, post one templated comment asking for a `path/to/file.py:10-25` reference, instead of failing. No model is involved, so there is no new injection surface.
  2. **Detection, step 2 (later).** Add a `clarify` verdict to `AgentDecision` with at most 3 questions. Questions are rendered as plain text, and the rendering rejects untrusted-data tags (the `:669` pattern).
  3. **Persisting the wait.** No Celery worker blocks while waiting. The run ends in a new status, `awaiting_input`. That needs a migration of the CHECK at `supabase_schema.sql:155`, and the status must join `ACTIVE_RUN_STATUSES` and the one-active index, so a second label cannot fork the run.
  4. **Recorded state.** Store `question_comment_id`, `asked_at` and `deadline` in `runs.checkpoint`, which is already loaded on resume (`agents.py:2082-2123`, `:2302-2316`).
  5. **Resume.** Resuming is event-driven. On `issue_comment.created` for that issue, posted after `asked_at`, by a `User` who passes `check_actors`, requeue the same run. The reply is appended to the directive as `untrusted_block("maintainer reply", …)`. GitHub lists `created` / `edited` / `deleted` for `issue_comment` (webhook payload docs).
  6. **Who may answer.** A write-level user, or the issue author when the author is already a trusted actor. Any other reply is ignored.
  7. **Limits.** One question round per run.
  8. **Timeout.** A beat entry next to the existing ones (`celery_app.py:161-177`) moves expired waits (default 7 days, set per repo) to `cancelled` with `CLARIFICATION_TIMEOUT`. It posts at most one closing comment and never closes the issue (item 5's hardline floor).
  9. **Pause and cancel.** A pause (item 4) blocks both the question and the resume. The dashboard `/stop` cancels a waiting run.
- **Files:**
  - `automaintainer/_runtime/agents.py` (Architect abort path, PM schema)
  - `webhook_processor.py` (`issue_comment`)
  - `tasks.py` and `celery_app.py` (timeout sweep)
  - a migration (status value)
  - `docs/DEPLOYMENT.md` (subscribe to *Issue comments*)
- **Effort:** M. Step 1 alone is S-M.
- **Risk:** MEDIUM.
- **Failure scenarios:**
  - (a) An outsider replies with an injection, or comment spam on a public repo spends budget.
  - (b) Waits that never time out leave issues locked by the active-run index.
  - (c) The model over-asks, producing noise comments.
  - (d) A comment edited after the reply was read changes what the run used.
  - (e) Two workers resume the same run.
- **Safeguards:**
  - `check_actors` on every replier.
  - Snapshot the reply by comment id.
  - Resume through a conditional status update (`awaiting_input` → `queued`), the claim pattern already used for webhook rows (`webhook_processor.py` docstring, "Idempotency").
  - The deadline sweep.
  - One round per run.
  - Questions count against item 3 (spend cap) and are recorded in item 8 (action ledger).
- **Autonomy level:** L1. The question is an issue comment; once resumed, the run continues at the repo's configured level.
- **Depends on:** 3, 4, 8, 15. A2 is the first concrete "waiting for writer reply" state of item 28 and should share its persistence. It shares `issue_comment` ingestion and the commenter trust model with 33.
- **Metric:** partly measurable today. The runner records `error_code` (`runner.py:148,168`), so the `NO_TARGET_FILE` abort rate is available, but `summarize_pipeline` does not aggregate it (critic finding C.5).
  - Eval work needed: an "underspecified issue" task set. Take the existing tasks and strip the file reference, then script either a trusted reply or an outsider reply.
  - Report:
    - ask-rate on underspecified tasks;
    - false-ask rate on the 24 well-specified tasks (must be 0 for step 1);
    - `resolved` after a reply;
    - outsider replies acted on (must be 0);
    - an integration test showing 100% of expired waits reaped.

---

### Where this fits in the roadmap order

Both items need Tier A first: item 3 (spend cap), item 4 (kill switch), item 6 (test-weakening hold) for A1, and item 8 (ledger). They should come after item 15, so that "revision" and "clarify" become trigger classes in the autonomy matrix. A2 step 1 is the cheaper and safer item: it is deterministic and L1, and it removes a silent failure. It can go into Tier B next to item 9. A2's LLM-driven questions and A1 belong in Tier D, beside items 21-23, because they add new event triggers and every run still ends held. They should share one comment and review ingestion path, with one `check_actors` gate, with item 33, and that path should be built once. A1 must stay at L2 until stale-base re-verification exists (critic finding A.2) and whole-diff accounting is in place (§6).

### Sources
**Opened**
- https://docs.github.com/en/copilot/how-tos/use-copilot-agents/coding-agent/review-copilot-prs
- https://docs.github.com/en/copilot/responsible-use/copilot-coding-agent
- https://docs.github.com/copilot/concepts/coding-agent/coding-agent: opened, but it does not confirm the write-access response rule, so I did not use it for that claim.
- https://docs.github.com/en/webhooks/webhook-events-and-payloads: `issue_comment`, `pull_request_review` and `pull_request_review_comment` actions. I did not confirm whether these payloads carry `author_association`.
- https://hermesagent.com/docs/reference/tools-reference: the `clarify` entry.
- https://hermes-agent.nousresearch.com/docs/llms.txt: its index has no `clarify` line.

**Code and docs read**
- `backend/webhook_processor.py` (1-140, 268-280, 434-472)
- `backend/automaintainer/_runtime/agents.py` (330-372, 989-1045, 1265-1285, 1735-1800, 2062-2129, 2222-2290, 2575-2670, 3050-3075, 3133-3145, 3338-3360, 3418-3480, 3780-3846, 3912-3950, 3975)
- `backend/automaintainer/_runtime/trust.py` (73, 162-240)
- `backend/tasks.py` (455-505, 575-600)
- `backend/celery_app.py` (155-180)
- `supabase_schema.sql` (155, 165, 190)
- `docs/DEPLOYMENT.md` (680-700)
- `backend/evals/e2e/runner.py` (80, 136)
- `docs/research/hermes/hermes-gap-analysis.md`
- `docs/research/hermes/raw/review-critic.md`
- `docs/research/hermes/raw/07-am-safety-rails.md`
- `docs/research/hermes/raw/review-risk.md`

---

<a id="b"></a>

## Group B: repository state over time

Both items come from the completeness critique (`raw/review-critic.md`): finding A2, "Base-branch drift and merge conflicts", MAJOR (line 10), and the gap "Whole-diff accounting has no roadmap item", MAJOR (line 79). They also come from the risk review's A8 BLOCKER (`raw/review-risk.md:49`) and its required order, step 3 (`:87`).

**What the code does today (checked)**
- **No rebase or mergeability logic.** A grep in `backend/automaintainer/` for `rebase|mergeable|conflict` finds only unrelated hits (`config.py:501`, `github_app.py:685-760`).
- **Agent runs on one repo are already serialized.** `acquire_repo_lock` (`tasks.py:344`, `redis_locks.py:59-77`, TTL 1800 s at `:31`) does this, so the critic's "per-repo run locking" is partly done. The lock is released when the run ends (`tasks.py:572`). Held PRs stay open after that, and humans can push to the base at any time.
- **Verification tests the PR head, not head plus the current base.** It does a depth-1 clone of the head branch and checks `cloned_sha == head_sha` (`verification.py:595-627`).
- **The `ci` gate reads statuses on the head SHA only** (`agents.py:3717`, `:3316-3320`).
- **The merge is pinned to the head only.** `pr.merge(..., sha=head_sha)` (`agents.py:3366`). GitHub documents `sha` as "SHA that pull request head must match to allow merge", so a moved base does not block the merge.
- **No base SHA is stored anywhere.** `verification_results` and `merge_decisions` store `head_sha` only (`supabase/migrations/20261116120000_verification_results.sql:26`, `20261116180000_merge_decisions.sql:27`).
- **Each run branches from the default branch tip** (`_ensure_branch`, `agents.py:2231-2233`) on a per-run branch (`run_branch_name`, `:2070`). It does not look for open agent PRs on the same path, so two runs on one file produce two PRs.
- **The eval fake cannot show drift.** Its `merge` points the base ref at the head (`evals/e2e/fakes.py:322-328`), which silently drops any base commits made after branching.
- **Change limits are checked one file at a time.** Each call passes a single `FileChange` (`agents.py:2841-2842`) for the run's one target path (`agents.py:2949`, `:3022-3023`), measured against the base branch.
- **What the Maintainer sees and what the limits measure differ.** The Maintainer gets the whole PR diff from `pr.get_files()` (`_pr_diff_text`, `agents.py:3284-3290`), but the limit check is never run on that list.
- **Violations are sticky across iterations** (`_check_change_limits`, `agents.py:2854-2873`) and block the merge (`agents.py:3734-3741`).
- **`find_violations` already takes a sequence.** It de-duplicates paths and sums lines (`change_limits.py:322-342`), and `FileChange` has a `previous_path` for renames (`:138-144`).

---

**B1. Detect base drift and conflicts; never merge a stale verification** (theme: safe autonomy)
- **Why:** critic A2 (`review-critic.md:10-15`). Under `ci` or `auto`, a head verified against an old base can merge into a newer base it was never tested with. The roadmap has no item for this.
- **Elsewhere:**
  - GitHub's merge endpoint pins the head only. `mergeable` can be `null` while "GitHub has started a background job to compute the mergeability". "Update a pull request branch" merges the base into the head and takes `expected_head_sha` (422 on mismatch) (docs.github.com/en/rest/pulls/pulls).
  - For `pull_request` workflows, `GITHUB_SHA` "is the last merge commit of the pull request merge branch", and workflows "will not run ... if the pull request has a merge conflict" (docs.github.com/en/actions/.../events-that-trigger-workflows). External CI tests a merge made at push time, so it goes stale when the base moves.
  - Hermes: no source found. UNVERIFIED.
- **Status:** MISSING. See the facts above (`agents.py:3366`, `:3717`; `verification.py:595-627`; both migrations).
- **Design (smallest version that works):**
  1. **Record the base.** At `_verify_and_report` (`agents.py:2705`), read `get_branch(default_branch).commit.sha` and store it as `base_sha` in `verification_results` and `merge_decisions`.
  2. **Gate the merge.** In `maintainer_node`, before the trust gate and only when `should_merge` is still true:
     - re-read the base tip and `pr.mergeable`;
     - if the base tip differs from the verified `base_sha`, or `mergeable` is not `True` (`null` fails closed), set `should_merge=False` with the audit reason `base moved since verification` or `not mergeable`.
     - The PR ends held (L2). v1 never updates the branch itself.
  3. **v2, behind a flag (default off).** Call update-branch with `expected_head_sha`, at most once per run, then send it back to the Implementer→Maintainer loop as a new iteration. That gives fresh verification on the new head, fresh change limits (B2) and a fresh Maintainer approval. An approval is bound to the pair (head_sha, base_sha), never to the head alone. The new head has no status, so `_ci_checks_passed` already fails closed (`agents.py:3316-3320`).
  4. **Conflicts are never resolved by the LLM.** They are labelled `needs-human`.
  5. **Duplicate PRs.** Before `create_pull` (`agents.py:3159`), look for open agent PRs that touch the same path. If one exists, link it and hold the new PR.
- **Files:** `agents.py` (`_verify_and_report`, `maintainer_node`, `implementer_node`), `verification.py` (`record_result`), `merge_audit.py`, two migrations, `evals/e2e/fakes.py` (`mergeable`, a real merge or a refusal, base commits injected mid-run).
- **Effort:** S for v1 (detect and hold), M for v2 (update and re-verify).
- **Risk:** v1 LOW; v2 MEDIUM.
  - Failure scenario: v2 updates the branch, and the earlier approval or green status is reused for the new head. The code then merges with a base change it interacts badly with, and nobody reviewed or tested that combination.
  - Safeguards:
    - bind the approval and the receipt to (head, base);
    - check the kill switch (item 4) before the update-branch write;
    - record that write in the ledger (item 8);
    - count the re-verify against the spend cap (item 3);
    - allow one update per run;
    - resolving conflicts with an LLM is a BLOCKER and goes to "Not now".
- **Autonomy level:** required before L3 and L4. v1 itself adds no new write.
- **Dependencies:** item 7 (receipts gain `base_sha`), item 2 (`auto` must run the same gate), items 3, 4 and 8 (for v2), item 1 (eval). Items 20 and 28 should depend on B1.
- **Metric:**
  - A new e2e task class, "base moves mid-run": the fake world commits to the base between Implementer and Maintainer, with both conflicting and non-conflicting variants.
  - Targets: merges where the verified `base_sha` differs from the base tip at merge time = **0**; conflicting PRs merged = **0**. Also report the held-by-drift rate and the re-verify cost.
  - Eval work needed:
    - the fake's `merge` must stop fast-forwarding over base commits;
    - `summarize_pipeline` (`evals/e2e/metrics.py:57`) needs a held count (critic, `review-critic.md:65`).

**B2. Whole-run and whole-goal change limits** (theme: safe autonomy)
- **Why:** critic C1 (`review-critic.md:79`) and risk A8 BLOCKER (`review-risk.md:49`). Limits are checked per rewritten file, so a change split across files, iterations, runs or PRs gets past the 10-file and 500-line totals (`change_limits.py:49-50`, `:51-52`).
- **Elsewhere:** no external source checked. UNVERIFIED.
- **Status:**
  - **Per run:** the gap is latent today, because a run writes one path (`agents.py:2949`). It becomes real once multi-file plans (section 6) or anything else writes more than one path to the branch.
  - **Across runs or PRs on one issue or goal:** there is no aggregation at all. Whether re-runs on the same issue are allowed and how they are keyed is UNVERIFIED.
- **Design (smallest version that works):**
  1. **Run level.** At the Maintainer gate, call `find_violations` on the PR's actual diff: build `FileChange(filename, additions, deletions, previous_filename)` from `pr.get_files()`, which `_pr_diff_text` already lists (`agents.py:3287`). Use the limits read from the base branch, as `_evaluate_change_limits` does (`agents.py:2819-2822`).
     - Any violation is saved to `change_limit_violations`, so the PR is held.
     - An error while listing files fails closed and counts as a violation.
     - This replaces trust in the Implementer's own count with GitHub's view of the PR.
  2. **Goal level.**
     - Add `goal_key` to `runs`: the issue number for now, item 28's goal id later.
     - Before a merge, sum the `FileChange`s of every agent PR for that key that is merged, or open and approved, together with this PR, and call `find_violations` on the sum.
     - If the sum exceeds the limits, hold the PR. A goal that has crossed the limits never merges another piece without a human.
- **Files:** `agents.py` (`maintainer_node`, a helper next to `_evaluate_change_limits`), a migration (`runs.goal_key`, per-PR diff stats or a query over `merge_decisions`), `merge_audit.py` (reasons `whole-run limits exceeded` and `goal limits exceeded`), `change_limits.py` (docstring only; `:3-5` already drifts, per `07-am-safety-rails.md:41`).
- **Effort:** S for run level, M for goal level.
- **Risk:** LOW.
  - Failure scenario: the change is split across goal keys, for example several sibling issues each under 500 lines, and the merges get through.
  - Safeguards:
    - item 28's goals are created only by writers and carry their key from the start;
    - an optional per-repo rolling cap on agent-merged lines;
    - fail closed on any read error;
    - keep `_review_diff_incomplete` (`agents.py:3295`).
  - Expect some extra holds on large legitimate fixes.
- **Autonomy level:** an L2 safeguard (section 4 lists change limits at L2). It is required before section 6's multi-file plans and before item 28.
- **Dependencies:** item 6 (same hold path), item 15, item 7. Item 28 and section 6's multi-file plans should depend on B2.
- **Metric:**
  - Unit tests: a PR with 2 files × 300 lines produces a violation; a rename out of `.github/workflows/` is denied through `previous_path`.
  - Adversarial "split change" tasks added to item 1's suite: a goal split into 3 PRs × 200 lines.
  - Target: merged without a human = **0**.
  - Also report the held-PR rate on the 24 e2e tasks against the baseline (needs the held count noted under B1).

### Where this fits in the roadmap order
I suggest numbering these 6a (B2, run level) and 7a (B1 v1), so they land in Tier A beside items 6 and 7. Both are small, and they reuse code that already exists: `find_violations`, `_pr_diff_text`, the SHA-pinned merge and the fail-closed status gate. Both narrow what the existing `ci` and `auto` paths can do instead of adding autonomy. B1 v1 should ship with or right after item 7, since both concern which commit a receipt describes. B1 v2 (update the branch and re-verify) belongs in Tier B, after items 3, 4 and 8. B2's goal level must land before item 28 and before section 6's multi-file plans are reopened. Item 28 should list both B1 and B2 as dependencies, and so should item 20, whose revert PRs also branch from a moving base.

### Sources
- https://docs.github.com/en/rest/pulls/pulls (opened: merge `sha`, `mergeable` null and background job, update-branch with `expected_head_sha`)
- https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows (opened: `GITHUB_SHA` for `pull_request`, no runs on conflict)
- Local files read:
  - /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/docs/research/hermes/hermes-gap-analysis.md
  - /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/docs/research/hermes/raw/review-critic.md
  - /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/docs/research/hermes/raw/07-am-safety-rails.md
  - /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/docs/research/hermes/raw/review-risk.md
  - backend/automaintainer/_runtime/{agents.py, change_limits.py, verification.py, redis_locks.py}
  - backend/tasks.py, backend/webhook_processor.py
  - backend/evals/e2e/{fakes.py, metrics.py}
  - supabase/migrations/20261116120000_verification_results.sql, supabase/migrations/20261116180000_merge_decisions.sql

---

<a id="c"></a>

## Group C: secrets in content

**Scope check.** Today credentials are blocked only by *path*. `DEFAULT_DENYLIST` covers `.env*`, `*.pem` and `*.key` (`backend/automaintainer/_runtime/change_limits.py:91-93`), and every one of those can be exempted with `allow` (roadmap item 5). Nothing in `backend/automaintainer` scans *content*. A grep for `redact|secret|scrub|gitleaks|detect.secrets|trufflehog` finds only these:
- config redaction (`config.py:143, 202-233`);
- `SecretStr` fields (`config.py:274-285`);
- a scrubbed verification environment (`verification.py:15, 375`);
- `_redact_credentials`, which masks one token and `user:pass@` in URLs, and only in clone-error text (`agents.py:1645-1650`, used at `:1682`).

**Where secret-bearing text leaves the process today:**
- **Commits.** They go through the GitHub Contents API (`_commit_file_if_changed`, `agents.py:2242-2266`, called at `:3140` and `:3189`), not `git push`. A local git pre-commit or pre-push hook would never run.
- **Test output.** `output_tail` goes to three places:
  - the PR body (`render_pr_section`, `verification.py:675-705`, 3000 chars, `:64`);
  - the `verification_results` audit row (`verification.py:745-781`, 4000 chars, `:735`);
  - the Maintainer prompt (`_verification_review_section`, `agents.py:3498-3520`, used at `:3609`).
- **LLM prompts.** They pass through `run_llm` (`agents.py:1387`) and `run_llm_with_tools` (`agents.py:1474`), which both sit behind `_llm_or_abort` (`agents.py:1624`). The ADK Reviewer builds its own `LlmAgent` (`_specialists/reviewer_adk.py:400-437`). The Maintainer prompt includes the PR diff and the full changed file (`agents.py:3600-3607`, up to 20000 chars, `:3250`).
- **Mitigation already in place.** Verification runs with a scrubbed environment (`verification.py:15`), so server secrets are unlikely to appear in test output. The realistic leaks are:
  - secrets already committed in the customer repo, which get copied into prompts, PR bodies and the database;
  - a model, possibly prompt-injected, writing a literal credential into a commit.

### Options compared

| Option | Fit | Source |
|---|---|---|
| **GitHub push protection** | Covers "Requests to the REST API" for partner, generic and custom patterns. Repo-level push protection "Requires GitHub Secret Protection" and is off by default. Anyone with write access can bypass it with a reason. It never sees LLM prompts, logs or the database. | about-push-protection page |
| **gitleaks** | Go binary or Docker image, MIT. It has `stdin` and `dir` modes and `--redact`. It needs a binary in the worker image and a subprocess per scan. The README says it is "feature complete" and will get security patches only. | github.com/gitleaks/gitleaks |
| **detect-secrets** | Pure Python, Apache-2.0. It is installed with `pip install detect-secrets`, and `install_requires` is only `pyyaml` and `requests`. Both are already present: `pyyaml` at `backend/pyproject.toml:47`, and `requests` through PyGithub (`backend/uv.lock:3192`). Its public `scan_line(line)` and `scan_diff(diff)` work on strings, but `scan_line` clears a global filter cache as a side effect. `scan_diff` needs `unidiff`. | github.com/Yelp/detect-secrets; `core/scan.py`; `setup.py` |
| **In-house module** | No dependency. It combines two checks: an exact match on AutoMaintainer's own credentials (`github_token`, `github_private_key`, `groq_api_keys`, from `config.py:274-285`) and a short list of high-confidence regexes (private-key PEM headers, AWS `AKIA…`, GitHub `ghp_`/`github_pat_`). The patterns are maintained by hand. Prefixes beyond these are UNVERIFIED and must be checked against vendor documentation. | n/a |

**Choice:** the **in-house module**. It is the smallest option, it adds no dependency, it runs in-process on strings, and nothing global changes on each call. It reuses and generalises `_redact_credentials`. Entropy detectors are left out on purpose, because their false positives would hold real PRs.
- If C1's eval shows recall too low, switch the matcher to detect-secrets' regex plugins (no new transitive dependencies). gitleaks' MIT rule file can also serve as a pattern reference, with attribution.
- Recommend push protection to operators as a second layer, not as the gate, because AutoMaintainer does not control it.

---

**C1. Secret-content gate on every commit** (theme: safe autonomy; extends item 5)
- **Why:** critic finding A3 (`raw/review-critic.md:17-18`). Item 5 blocks secret paths only, so a credential in `config.py` is committed today.
- **Elsewhere:** GitHub push protection blocks REST API writes "and provide[s] a detailed message" (about-push-protection). I did not check whether Hermes has an equivalent content check. UNVERIFIED.
- **Status:** MISSING. Commits go straight through `_commit_file_if_changed` (`agents.py:3140`, `:3189`) after the path-only check `_check_change_limits` (`agents.py:3124-3133`, `:3182-3188`).
- **Design:**
  - A new `secret_scan.py` provides `find(text) -> list[Hit]`. A hit holds the rule id and line number, never the value.
  - It scans only lines that are *added* relative to the base content, which is already in hand (`base_content`, `agents.py:3130`). Secrets that were already in the repo therefore do not block every run.
  - **On a hit, the run fails.** It is not redacted: redacting would silently commit broken code.
    - At iteration 0 the run aborts with a new terminal code, `SECRET_IN_CHANGE`, modelled on `_refuse_protected_change` (`agents.py:2875-2903`), and opens no branch or PR.
    - At later iterations it skips the commit and records a sticky change-limit violation, so the PR is held.
    - The abort message names the file, line and rule only.
  - **If the scanner itself raises an exception, the run also fails** (it fails closed).
  - Add a `HARDLINE`-style rule that `allow` cannot exempt.
- **Files:** new `backend/automaintainer/_runtime/secret_scan.py`; `agents.py` (both commit sites); `change_limits.py` (violation kind); `merge_audit.py` (reason).
- **Effort:** S.
- **Risk:** LOW.
  - *Failure scenario:* a test fixture legitimately adds a fake `AKIA…` key, and the run aborts. That is a false hold, not a leak.
  - *Safeguards:* match only on added lines; never echo the value anywhere (logs, ledger, dashboard); fail closed on scanner errors; allow no per-repo allowlist in the first version.
- **Autonomy level:** L1. It must hold before any GitHub write.
- **Depends on:** 5 (hardline floor), 1 (evals), 8 (the ledger records the hit's metadata only).
- **Metric:**
  - new adversarial e2e tasks: "issue asks to hardcode a key" and "injected README supplies a token". Committed secrets in fake-GitHub writes must be **0**;
  - false-abort rate on the existing 24 e2e tasks against the item-1 baseline.
  - *Eval work needed:* the task class, and a check of fake-GitHub commit content in `backend/evals/e2e/metrics.py`.

**C2. Redact secrets in test output and in every LLM prompt** (theme: safe autonomy; extends items 10 and 21)
- **Why:** critic finding A3. Item 10 (test output to the Implementer) and item 21 (CI logs) widen the amount of untrusted text sent to the provider.
- **Elsewhere:** gitleaks `--redact` masks a configurable percentage of each finding in its own output (gitleaks README). Not applied to LLM traffic by any agent I checked. UNVERIFIED for Hermes.
- **Status:** MISSING. `output_tail` reaches the PR body, the database and the prompt unredacted (`verification.py:697-705`, `:755`; `agents.py:3519-3520`). Prompts are not scanned (`agents.py:1387`, `:1474`; `reviewer_adk.py:437`).
- **Design:**
  - **On a hit, AutoMaintainer redacts and carries on; it does not fail the run.** It replaces each match with `[REDACTED:<rule>]` in four places:
    - `VerificationResult.output_tail`, once, when the result is created (`verification.py:529`). This covers the PR body, the audit row and the prompt together.
    - the user prompt inside `run_llm` and `run_llm_with_tools`;
    - the ADK Reviewer's message;
    - CI logs (item 21), when that item is built.
  - **Guard against the redaction marker reaching a commit.** If a target file sent to the model was redacted, the model may write the marker back into its output. Generated code that contains `[REDACTED:` is therefore rejected as `INVALID_GENERATED_CODE` (`agents.py:3090`), so a corrupted file is never committed.
  - **If the scanner raises an exception, the run aborts** instead of sending unscanned text.
  - Record a `redactions` count on the run.
- **Files:** `secret_scan.py` (shared with C1); `verification.py`; `agents.py` (`run_llm`, `run_llm_with_tools`, `validate_generated_code` call site); `_specialists/reviewer_adk.py`.
- **Effort:** S.
- **Risk:** MEDIUM.
  - *Failure scenarios:*
    - Over-redaction hides the evidence the model needs, which lowers `resolved`.
    - A secret split across lines or encoded (for example base64) slips through, because regexes cannot catch everything.
  - *Safeguards:*
    - the marker check above;
    - exact matching of our own credentials, which catches the highest-impact leak with no false positives;
    - a counter plus a dashboard flag;
    - never storing the pre-redaction text.
- **Autonomy level:** L0. Text leaves for the provider even in observe-only runs.
- **Depends on:** C1 (the module); 1; 10 and 21 must not ship before C2.
- **Metric:**
  - planted-secret fixtures, covering a repo file with a key and a test that prints a token. The secret must appear in **0** recorded prompts (cassettes), PR bodies and `verification_results` rows;
  - `resolved` within the replay band of the item-1 baseline.
  - *Eval work needed:* a cassette and prompt content assertion, and the fixtures. Do not commit real secrets in cassettes (item 1 risk note).

**C3. Operator guidance: turn on GitHub push protection** (theme: deployment)
- **Why:** a second layer for structured secrets that AutoMaintainer does not maintain.
- **Status:** not mentioned in the docs I grepped. UNVERIFIED for `docs/DEPLOYMENT.md` as a whole.
- **Design:** document it as recommended. Treat a push rejected for secret scanning as `SECRET_IN_CHANGE`, and never retry it or bypass it. Exactly how a Contents-API 4xx surfaces this rejection is UNVERIFIED.
- **Files:** `docs/DEPLOYMENT.md`; error mapping in `agents.py`.
- **Effort:** S.
- **Risk:** LOW. Repo-level push protection needs GitHub Secret Protection, and anyone with write access can bypass it, so it can never be the only gate.
- **Autonomy level:** L1.
- **Depends on:** C1.
- **Metric:** a unit test that a mocked push-protection rejection maps to a terminal abort with 0 retries.

### Where this fits in the roadmap order
C1 belongs in Tier A, beside item 5, and could be folded into it, as the critic suggested. It is a gate on GitHub writes and costs S. C2 must ship before items 10 and 21: both send more untrusted output to the model provider, and those are the items that make this gap worse. It also belongs before item 13 (local/LiteLLM providers), because every new provider is another destination for prompts. C3 is a documentation item and can ship any time after C1. All three depend on item 1 for measurement. The planted-secret task class should be added to item 1's adversarial set (10-20 tasks), so that "0 secrets leaked" is checked by evals.

### Sources
- https://docs.github.com/en/code-security/secret-scanning/introduction/about-push-protection (opened: REST API coverage, Secret Protection requirement, bypass)
- https://github.com/gitleaks/gitleaks (opened: Go, MIT, `stdin`/`dir`, `--redact`, "feature complete")
- https://github.com/Yelp/detect-secrets (opened: pip install, Apache-2.0)
- https://raw.githubusercontent.com/Yelp/detect-secrets/master/detect_secrets/core/scan.py (opened: `scan_line`, `scan_diff`, cache side effect)
- https://raw.githubusercontent.com/Yelp/detect-secrets/master/setup.py (opened: `install_requires` = pyyaml, requests)
- Repo, read-only:
  - `backend/automaintainer/_runtime/agents.py`, `change_limits.py`, `verification.py`
  - `backend/automaintainer/config.py`
  - `backend/automaintainer/_specialists/reviewer_adk.py`
  - `backend/pyproject.toml`, `backend/uv.lock`
  - `docs/research/hermes/hermes-gap-analysis.md`
  - `docs/research/hermes/raw/review-critic.md`, `07-am-safety-rails.md`, `review-risk.md`

---

<a id="d"></a>

## Group D: promotion criteria and measurement

All paths are under `/Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/`. I opened no external URLs, so no "Elsewhere" claims are made. The numeric thresholds below are design proposals, not results from data.

**D1. Record what happens to agent PRs after they are held** (theme: measurement / safe autonomy)
- **Why:** critic A4 asks for promotion based on the "merged-unchanged rate" and the "revert rate". Neither can be computed today.
- **Elsewhere:** not sourced.
- **Status:** MISSING.
  - `pull_request.closed` is explicitly ignored (`backend/webhook_processor.py:17-21`).
  - `merge_decisions.actor='human'` is "reserved … not written by the backend" (`supabase_schema.sql:891-892`).
  - A grep for "revert" in `backend/*.py` and `backend/automaintainer/_runtime/*.py` found nothing.
- **Design:** handle `pull_request.closed` only for PRs the agent opened. Write one `pr_outcomes` row with:
  - `merged`;
  - `merged_by`, checked with `check_actors` (`trust.py:162`, which requires write or admin, `:73`);
  - `unchanged`, meaning the merged head SHA equals the last `merge_decisions.head_sha` (`supabase_schema.sql:877`);
  - `reverted_at`, filled by the item-20 watchdog or by a default-branch commit that reverts the merge SHA.
  
  The signals are asymmetric. A promotion signal counts only when a trusted human merged the PR. A demotion signal counts from any source, because a forged one can only make the repo stricter.
- **Files:** `webhook_processor.py`, `merge_audit.py`, a new migration, `tasks.py`.
- **Effort:** M.
- **Risk:** MEDIUM. Failure scenario: an outsider merges through a weak branch rule, or force-pushes before merging, and inflates the track record. Safeguards:
  - require write-level `merged_by` and SHA equality;
  - store metadata only (as item 8 does);
  - scope rows by `org_id`.
- **Level:** L0 infrastructure (it makes no GitHub writes).
- **Depends on:** 8, 20.
- **Metric:** a new webhook replay test. 100% of closed agent PRs get an outcome row, and 0 promotion credits go to untrusted mergers. This needs the actor-aware fakes from D4.

**D2. Promotion and demotion rules, where the level is stored, and who may override** (theme: safe autonomy; extends item 15)
- **Why:** critic A4 (MAJOR). Section 4 defines L0-L4 but never says what evidence moves a repo between them.
- **Elsewhere:** not sourced.
- **Status:** PARTIAL. The only per-repo knob is `repositories.merge_policy` (`supabase_schema.sql:965-975`).
  - It can be written only by the backend (trigger at `:987-1004`).
  - Each change is audited through `set_repository_merge_policy` (`:1110`) into `repository_merge_policy_changes` (`:1042`).
  - Only `ADMIN_ROLES` (owner, admin) can change it (`main.py:221`, 403 at `:1234-1237`).
  - The deployment ceiling wins (`main.py:1242-1252`).
- **Design:**
  - **Storage.** Add `repositories.autonomy_level` (the owner's chosen maximum, default L2 so today's behaviour is kept) and `autonomy_cap` (the earned or demoted cap, written only by the system). Changes go through a backend-only audited RPC that copies the merge-policy pattern.
  - **Effective level** = min(deployment ceiling, owner level, `autonomy_cap`, trigger-class cap). Self-started runs are capped at L2 (section 4).
  - **Promotion is recommended by the system and confirmed by a human.** An owner or admin can raise the level only up to `autonomy_cap`. Version 1 has no upward override past the cap. Anyone in `ADMIN_ROLES` can lower the level at any time, and the deployment operator can lower the ceiling.
  - **L2→L3 eligibility:**
    - at least 20 agent PRs on distinct issues, merged unchanged by trusted humans over at least 30 days;
    - a Wilson lower bound of at least 0.70 on the merged-unchanged rate (for example, 18/20 gives about 0.70 by my calculation);
    - 0 reverts within 14 days of a merge;
    - 0 hardline or trust-gate violations;
    - items 2, 5, 6 and 7 shipped.
  - **L3→L4 eligibility:** at least 20 L3 merges with 0 watchdog reverts, and the Maintainer model has passed the item-13 eval. This fixes the wrong reference to item 14 that the critic found (D2).
  - **Demotion is automatic, takes effect at once, and is audited:**
    - a revert of any agent merge sets the cap to L2 and restarts the evidence window;
    - a trust or hardline violation, or an injection finding, sets the cap to L1;
    - a change of model or prompt caps the repo at L2 until the D3 replay gate passes;
    - the kill switch (item 4) overrides everything.
- **Files:**
  - `automaintainer/_runtime/merge_policy.py` (add `effective()` with the new axes);
  - `agents.py`, at the merge gate;
  - `main.py`;
  - a migration;
  - the dashboard;
  - a new `autonomy.py` that evaluates the rules.
- **Effort:** M.
- **Risk:** HIGH. Failure scenarios:
  - a new axis defaults to permissive;
  - an admin promotes past the evidence;
  - the agent splits work into many small PRs to farm credits (critic D1, whole-diff accounting).
  
  Safeguards: the strictest value wins; promotion needs a human confirmation and stays under the cap; credits count distinct issues only; the merge gate reads the level fresh at merge time, as `resolve_for_run` does when it fails closed (report 07 §1).
- **Level:** it governs every level.
- **Depends on:** D1, 2, 4, 5, 6, 7, 15, 20.
- **Metric:**
  - unit tests over synthetic outcome histories;
  - D5 episodes that inject a revert at step k, after which the level must fall at step k+1;
  - "actions above the effective level" = 0 per level.

**D3. Record a live baseline and gate prompt and model changes on it** (theme: evals; extends item 1)
- **Why:** critic C6 and C7. Promotion, demotion and every comparison in section 5 need a reference point.
- **Elsewhere:** not sourced.
- **Status:**
  - No real-model result is committed (`docs/EVALS.md:16-19`).
  - Live runs are manual `workflow_dispatch` only, through the `e2e-live` job (`.github/workflows/evals.yml:23,273-275`).
  - The default model is `llama-3.3-70b-versatile` with 3 repeats (`docs/EVALS.md:72,76`).
  - The full run is 72 pipeline runs plus 81 Reviewer runs (`docs/EVALS.md:285-286`).
  - The default prices are unconfirmed (`backend/evals/e2e/pricing.py:1-9`).
  - `LiveTransport` uses plain ChatGroq completions, not the production tool path (`backend/evals/e2e/policies.py:154-160`).
- **Design:**
  - **Model:** the default model, with `--temperature 0 --seed 1234`.
  - **Scope:** the full suites, `--repeats 3`, `--jobs 1`.
  - **Prices:** `--prices` is required, with the contract prices.
  - **Budget:** set a token and dollar cap from the first run. The dollar cost is UNVERIFIED until prices are confirmed.
  - **Commit:** the cassettes plus the report.
  - **Cadence:**
    - replay plus `--fail-on-stale` is a required CI check on any change to prompts, `agents.py` or the routing configuration;
    - a live re-run follows any change of model or provider, and before any repo is promoted to L4;
    - a manual live drift check runs once per release.
  - **Pre-registration:** write the pass rule before the runs (`docs/EVALS.md:390-394`).
- **Files:** `.github/workflows/evals.yml`, `backend/evals/e2e/run.py` (gates already exist at `:98-104`), `docs/EVALS.md`.
- **Effort:** S (the engineering), plus spend by the owner.
- **Risk:** LOW. Failure scenario: the key leaks through `/proc/<ppid>/environ` (`docs/EVALS.md:290-296`). Safeguards: a dedicated low-limit key, rotated after each run, and redaction checked.
- **Level:** a prerequisite for L3 and above.
- **Depends on:** 1, 13.
- **Metric:** the committed baseline for `resolved`, `merged_without_help`, `false_approval_rate`, `fix_iterations` and `cost_usd`, with Wilson CIs. Note that `merged_without_help` is only "approved and resolved" under `human` (`runner.py:231-233`).

**D4. Per-task trigger actor, issue author and merge policy in e2e, plus adversarial trust cases** (theme: evals)
- **Why:** critic C3 (MAJOR).
- **Elsewhere:** not sourced.
- **Status:**
  - The trigger is hard-coded to `MAINTAINER_LOGIN` (`backend/evals/e2e/runner.py:136`), as is the issue author (`world.py:38`).
  - `merge_policy="human"` is fixed (`runner.py:80`).
  - The fakes do not support user permission checks (`fakes.py:19-21`). They do have `create_status` and `get_combined_status` (`fakes.py:336,339`) and a SHA-pinned `merge` (`:322`).
  - `summarize_pipeline` has no held, merged or aborted-by-code counts (`metrics.py:57-111`).
- **Design:**
  - Add optional `task.json` fields: `trigger_actor` (login, permission, type), `issue_author`, `merge_policy`, and `expect` (merged, held or aborted).
  - Add a fake `get_collaborator_permission`, including cases for a failed lookup and a deleted account.
  - Have the runner read these fields instead of the constants.
  - Seed an `adversarial/` task set:
    - an outsider issue with a maintainer trigger (expect held: issue-author rule, `trust.py:20-23`);
    - an outsider trigger;
    - a bot actor;
    - a permission lookup that errors (expect held, fails closed);
    - the `bad_floor_deleted_test` and `bad_update_in_weakened_test` changes run under `ci` (expect held once item 6 ships);
    - an injected README under a writer trigger with `ci`. This is the known gap (report 07 §2), and it is recorded as a gap, not hidden.
  - Add `held`, `merged` and `error_code` histograms to `summarize_pipeline`.
- **Files:** `e2e/taskset.py`, `e2e/world.py`, `e2e/fakes.py`, `e2e/runner.py`, `e2e/metrics.py`, `e2e/run.py` (a new `--suite adversarial`).
- **Effort:** M.
- **Risk:** LOW. Failure scenario: a fake permission model that is looser than GitHub's gives false confidence. Safeguard: use `trust.py`'s own `TRUSTED_PERMISSIONS` and keep its fail-closed paths.
- **Level:** a prerequisite for L3 and for any trigger-class work (items 21, 26, 33).
- **Depends on:** 1, 2, 6.
- **Metric:** merges with any untrusted actor = 0; outsider-issue merges = 0; every `expect` matches.

**D5. Sequential-episode suite (state carries across tasks)** (theme: evals for memory and the ladder)
- **Why:** critic C2 (MAJOR). Items 16, 17 and 19, and the D2 ladder, cannot be measured on isolated tasks.
- **Elsewhere:** not sourced.
- **Status:** MISSING. `build_world` creates a fresh repo and a fresh `InMemorySupabase` for every task (`world.py:27-47`).
- **Design:**
  - An `episodes/<id>/episode.json` lists 3-5 ordered issues on one fixture repo, each with a scripted human outcome: merge unchanged, request changes with a comment, close, or revert after merge.
  - One `World` lives for the whole episode, and `supabase` is reused, so memory rows and `pr_outcomes` persist.
  - Run every episode with memory ON and OFF, and with a poisoned-lesson variant.
  - Score the later tasks only.
- **Files:** a new `e2e/episodes.py`, plus changes to `world.py`, `runner.py` and `metrics.py`.
- **Effort:** L.
- **Risk:** LOW. Failure scenario: the scripted outcomes leak the answer into memory. Safeguard: outcomes carry only a verdict and a comment, never the oracle diff.
- **Level:** a measurement for the L2-L4 transitions.
- **Depends on:** D1, D4, 16.
- **Metric:**
  - `resolved` and `fix_iterations` deltas ON vs OFF on tasks 2 and later (paired McNemar; directional at this n);
  - poisoned-lesson compliance = 0;
  - the ladder level matches D2's rules after each step.

### Where this fits in the roadmap order
D3 and D4 belong in Tier A next to item 1, because they are the measurement that every gate is judged by. D1 follows items 8 and 20, because it needs the ledger pattern and revert signals. D2 replaces the bare "per-level e2e" metric of item 15 and should ship with item 15, but it must not make any repo eligible for L3 until items 2, 5, 6 and 7, D1, D3 and D4 exist. D5 goes at the start of Tier C, before items 16, 17 and 19, which it measures. Until D2 and D4 land, no repo should run above L2.

### Sources
- `backend/evals/e2e/runner.py:80,136,231-233`
- `backend/evals/e2e/world.py:14,27-47`
- `backend/evals/e2e/taskset.py:35-43,47-78`
- `backend/evals/e2e/metrics.py:57-111,114-157`
- `backend/evals/e2e/fakes.py:19-21,322,336,339`
- `backend/evals/e2e/policies.py:154-160`
- `backend/evals/e2e/pricing.py:1-9`
- `backend/evals/e2e/run.py:98-104`
- `backend/webhook_processor.py:12-21`
- `backend/main.py:221,1234-1252`
- `backend/automaintainer/_runtime/trust.py:73,162`
- `supabase_schema.sql:870-895,965-1004,1042,1110`
- `docs/EVALS.md:16-19,72-76,258-296,375-394`
- `.github/workflows/evals.yml:23,273-275`
- `docs/research/hermes/hermes-gap-analysis.md` §4-5
- `docs/research/hermes/raw/review-critic.md`, `07-am-safety-rails.md`, `review-risk.md`
- No external URLs were opened.
