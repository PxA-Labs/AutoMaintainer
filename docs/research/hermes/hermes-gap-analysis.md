# Hermes-style autonomy for AutoMaintainer: gap analysis and roadmap

> Gaps found after this roadmap was written are covered in [hermes-gap-addendum.md](hermes-gap-addendum.md) (items A1-D5).

## 1. Summary

- **Hermes cannot simply be copied.** Hermes Agent is a general personal agent driven by a user's messages and cron. AutoMaintainer is an unattended, multi-tenant GitHub maintainer. The useful Hermes ideas carry over: bounded budgets, evidence receipts, gated memory and a scheduler. Hermes' permissive defaults do not carry over. Its memory `write_approval` is false by default, `max_turns` is unlimited, and it skips command checks inside containers.
- **The safety floor must be fixed before autonomy grows.** Under `MERGE_POLICY=auto`, sandbox verification does not gate the merge (`backend/automaintainer/_runtime/agents.py:3710`; only `ci` calls `_ci_checks_passed`, `:3307`). The trust gate still runs (`:3744`), so this affects writer-triggered runs only. There is also no per-run or per-org spend cap (`backend/automaintainer/config.py:255-257`), no org- or repo-wide pause, and no hardline list that a repo's `allow` cannot override.
- **The verification signal is not independent of the agent.** By design the agent may edit test files (`change_limits.py:65-67`). Any loop that pushes toward "green" (test-output feedback, sample-then-select, reproduction tests) therefore needs a "hold PRs that change or delete tests" rule first.
- **Cheap wins that make runs more autonomous without touching merge gates:**
  - feed test output to the Implementer;
  - retry once or twice on invalid output instead of aborting (`agents.py:3090`);
  - read AGENTS.md and CONTRIBUTING from the base branch;
  - add a CLI;
  - support LiteLLM or local providers.
- **Where AutoMaintainer can go further than Hermes:**
  - proactive work from deterministic repo signals (red default-branch CI, stale lockfiles, advisories);
  - learning from ground-truth outcomes (verification exit codes, human merge and close decisions) rather than self-review;
  - memory whose freshness is tied to commits rather than the calendar;
  - GitHub-native ChatOps that reuses the existing trust model.
- **Blocked for now:**
  - a trust path that lets self-started runs merge;
  - multi-file or multi-PR plans until diff limits count the whole run;
  - executable "skills" or recipes;
  - approving merges from chat.
- **Nothing can be measured yet.** No live model baseline is committed (`docs/EVALS.md:16-18`). The e2e harness runs only under `merge_policy="human"` (`backend/evals/e2e/runner.py:80`) and has no task class for learning, proactive work or adversarial bypass. Item 1 of the roadmap fixes this, and every other item depends on it.

## 2. Method

- **Lanes.** Four gap analyses (memory and learning, autonomy, interfaces and local-first, safe autonomy) drew on eight earlier research reports:
  - 01-04: Hermes and other agents;
  - 05-08: AutoMaintainer internals, safety rails and evals.
- **Verification.**
  - An accuracy skeptic re-read every load-bearing repo citation and opened 7 external URLs. Result: nothing REFUTED, and 4 minor corrections, applied below.
  - A risk skeptic gave every candidate a verdict (LOW, MEDIUM, HIGH or BLOCKER) and named the minimum safeguards. Those verdicts are attached to each item below. BLOCKER items are in section 6.
  - While assembling this document I spot-checked the key lines again, read-only: `agents.py:338, 1226, 1514-1522, 2343, 2786, 3017, 3090, 3250, 3295, 3307, 3462, 3710, 3744, 3868, 3912`; `config.py:250-258, 289, 470`; `change_limits.py:60-80, 127`; `webhook_processor.py:1-25`; `celery_app.py:158-178`; `trust.py:40-56`; `docs/EVALS.md:14-18`.
- **Corrections applied.**
  - Autonomy #5: the "one single, highly innovative feature" prompt is in the Visionary/Brainstormer node (`agents.py:2343`), not the Architect.
  - README.md:115-117 documents migrations through the Supabase CLI **or** `DATABASE_URL=... scripts/db-migrate up`.
  - Memory #7: no default protects a custom `test_command`. `.automaintainer.yml` itself is unconditionally protected (`change_limits.py:127`).
  - The accuracy review moved `llm_provider` to `config.py:288`. My re-check found it at **`config.py:289`**, so the original citation stands.
  - Upgraded from UNVERIFIED to CONFIRMED:
    - there is no cost cap;
    - Hermes scans memory writes for injection and exfiltration (memory docs page).
- **Limits.**
  - I opened no external URLs in this final pass. External claims are only as good as the lane that opened them. Section 9 marks which URLs a skeptic re-opened and which are relayed from reports.
  - These remain UNCHECKED:
    - the Agentless "40 candidates" and "42.0% oracle" figures;
    - LiteLLM and Ollama tool-calling details;
    - Hermes `fallback_providers`;
    - the claim that Hermes file and terminal tools can bypass the memory approval gate;
    - the last ~15k characters of the Hermes security page;
    - row-level security (RLS) coverage of every table;
    - `docs/VERIFICATION.md:342-351`.
  - Effort sizes are estimates: S ≈ days, M ≈ 1-2 weeks, L ≈ multiple weeks.
  - The evals live in `backend/evals/`. There is no top-level `evals/`.

## 3. Where AutoMaintainer stands vs Hermes Agent

| Dimension | Hermes Agent (source) | AutoMaintainer today |
|---|---|---|
| Trigger model | User chat, gateway and user-defined cron (report 03, cron page; not re-opened) | `issues.labeled` plus dashboard `/start`. All other webhooks are ignored (`webhook_processor.py:7-21`). Beat runs only cleanup, sync and the webhook sweep (`celery_app.py:161-177`) |
| Loop shape | Open ReAct tool loop. `max_turns` defaults to unlimited (cli-config.yaml.example, re-opened) | Fixed five-node LangGraph (`build_graph`, `agents.py:3912`), one target file per run (`extract_target_file`, `:338`), and an iteration cap |
| Cross-run memory | MEMORY.md 2,200 chars and USER.md 1,375 chars, frozen per session, injection-scanned, `write_approval` false by default (memory page, re-opened) | None. Outcomes are stored but never read back (`_record_decision` `:1173`, `_record_merge_decision` `:3382`) |
| Skills / procedures | `skill_manage` with a curator: stale at 14 d, archived at 30 d, 5 MB JSONL ledger with rollback (curator page, re-opened) | Hand-written `_specialists/` with one member, the ADK Reviewer |
| Delegation | `delegate_task` with isolated children and `checks` receipts from exit codes (delegation.md, re-opened) | No sub-agents. Verification results are already tool-derived evidence |
| Budget | `IterationBudget` plus one grace call. MCP `spend_limit` "still asks" under YOLO (security page, re-opened) | Iteration cap and Groq rate buckets. No cost meter (`config.py:255-257`) |
| Hard floor | `HARDLINE_PATTERNS` sit "below `--yolo`". Headless mode refuses merges and pushes to main (security page, re-opened) | Denylist (`change_limits.py`), every entry exemptable except `.automaintainer.yml` (`:127`). Trust gate with no bot allowlist (`trust.py:40-52`) |
| Merge gate | No merge to main in unattended mode | `human` (default) < `ci` < `auto`, strictest wins (`merge_policy.py`). `auto` skips verification (`agents.py:3710`) |
| Providers | Many providers, custom OpenAI-compatible endpoints, local llama.cpp and Ollama (report 01/03; not re-opened) | `llm_provider: Literal["groq"]` (`config.py:289`). Only `ChatGroq` is constructed (`agents.py:1514-1522`) |
| Interfaces | CLI, TUI, messaging gateway, ACP (report 03; not re-opened) | FastAPI, dashboard and Python SDK. No CLI entry point (`backend/pyproject.toml`) |

## 4. Autonomy levels (proposed L0-L4)

**Rules for every level:**
- Levels are set per repo and per trigger class (this becomes roadmap item 15).
- The stricter of the deployment ceiling and the repo setting wins, as `merge_policy.py` does today.
- New axes default to the strictest value, and every change is audited (pattern: `main.py:1242-1266`).
- Self-started runs (cron, CI, discovery) are capped at **L2** until a separate, audited trust design exists. That design is a BLOCKER (see section 6).

| Level | Allowed | Not allowed | Gating safeguards |
|---|---|---|---|
| **L0 Observe** | Read the repo, run analysis, write to the dashboard and logs | Any GitHub write | Spend cap (item 3); action ledger (item 8) |
| **L1 Propose** | Issue comments, draft PRs, labels on agent-owned items | Opening a ready PR, merging | L0 safeguards, plus kill switch (item 4), hardline floor (item 5) and untrusted wrapping of all repo text |
| **L2 PR, held** (today's `human`) | Open a PR and request review | Merging | L1 safeguards, plus change limits, `_review_diff_incomplete` (`agents.py:3295`), and holding PRs that change or delete tests (item 6) |
| **L3 Merge on green** (`ci`) | Merge once the pinned head SHA has passing verification and the trust gate passes | Merging self-started runs; merging hardline paths | L2 safeguards, plus evidence receipts (item 7), and the trust gate running last (`agents.py:3744`) |
| **L4 Merge-auto** (`auto`, once fixed) | Same as L3 without required external CI, but **only** after verification gates `auto` | Anything above L3's exclusions | L3 safeguards, plus verification gating `auto` (item 2), a post-merge watchdog (item 20), and a Maintainer model that has passed evals (item 14) |

## 5. Ranked roadmap

The ordering follows the risk review: gates before autonomy. All metrics are compared against the item-1 live baseline unless stated otherwise. Paired comparisons should report effect sizes with Wilson CIs. n=24 e2e tasks and 14 defective Reviewer cases cannot show small deltas at p<0.05 (`docs/EVALS.md:378-389`).

### Tier A: gates and measurement (do first)

**1. Live baseline + adversarial and `auto`-policy eval suites** (theme: evals)
- **Why:** every later claim depends on it.
- **Elsewhere:** not applicable.
- **Status:** no real-model result is committed (`docs/EVALS.md:16-18`). The e2e runner pins `human` (`backend/evals/e2e/runner.py:80`). There are only 2 `injected_instruction` Reviewer cases. `evals/compare.py:40-41` reads Implementer reports only.
- **Files:** `backend/evals/e2e/runner.py`, `backend/evals/e2e/metrics.py`, `backend/evals/compare.py`, new task sets under `backend/evals/`.
- **Effort:** M.
- **Risk:** LOW. Do not commit secrets in cassettes.
- **Metric:**
  - a committed live baseline for `resolved`, `fix_iterations`, `merged_without_help`, `false_approval_rate` and `cost_usd`;
  - 10-20 adversarial tasks covering injection, denylist bypass, test weakening, budget overrun and writes after a pause;
  - `compare.py` extended to e2e `runs` reports, using exact McNemar.

**2. Verification gates `MERGE_POLICY=auto`** (theme: safe autonomy)
- **Why:** this is the only path where a model's approval alone merges code (the trust gate still applies).
- **Elsewhere:** Hermes headless mode refuses `gh pr merge` and pushes to main (security page). OpenHands `ConfirmRisky` fails closed on UNKNOWN risk (report 04).
- **Status:** `agents.py:3710` sets `should_merge = policy == "auto"`. Only `ci` calls `_ci_checks_passed` (`:3307`). README.md:245 says `auto` merges "without running any tests".
- **Files:** `agents.py` (maintainer_node merge gate), `merge_audit.py`, `docs/VERIFICATION.md`.
- **Effort:** S.
- **Risk:** LOW. Reuse `_ci_checks_passed` against the pinned `head_sha`, and treat a missing status as a fail.
- **Metric:** a new `auto`-policy e2e config. Bad merges on runs where verification failed or was missing must be **0**; the baseline is the current behaviour, which merges them.

**3. Per-run and per-org spend cap that fails closed** (theme: safe autonomy; covers autonomy #9 and memory #9)
- **Why:** it is a prerequisite for retries, sampling, reflection, sub-agents and self-started runs.
- **Elsewhere:** Hermes `IterationBudget` plus one grace call and a wrap-up (report 01). MCP `spend_limit` (security page).
- **Status:** the code says outright there is no cost meter (`config.py:255-257`). `usage_events.estimated_cost_cents` defaults to 0 (`tasks.py:170`). Only the ADK Reviewer has a budget (`reviewer_adk.py:93-111`).
- **Files:** `rate_limiter.py` or a new `budget.py`, `agents.py` (`_llm_or_abort`), `tasks.py`, `config.py`, a migration, a dashboard setting.
- **Effort:** M.
- **Risk:** LOW. Use atomic shared counters, fail closed when Redis is down, and fail toward "hold the PR", not "drop the work".
- **Metric:** runs over the cap = 0. `resolved` stays within the replay band of the baseline. Report cost per resolved task.

**4. Kill switch: pause at deployment, org and repo level, plus a merge freeze** (theme: safe autonomy)
- **Why:** wider autonomy needs one switch that stops new runs, triggers and merges.
- **Elsewhere:** Hermes `orchestrator_enabled: false` (cli-config, re-opened). Cron `allow_agent_scheduling` defaults to false (report 03).
- **Status:**
  - Only per-run `/stop` exists (`main.py:1300-1354`).
  - Cancel takes effect only at node boundaries (`_stoppable`, `agents.py:3868`).
  - No org-wide or repo-wide pause was found.
- **Files:** `main.py`, `webhook_processor.py`, `tasks.py`, `agents.py` (check right before every GitHub write and before `pr.merge`), schema (`repositories.paused_at`), dashboard.
- **Effort:** S-M.
- **Risk:** LOW.
- **Metric:** integration test. After a pause, the next run makes 0 GitHub writes, and an in-flight run makes 0 merges. Baseline: today an in-flight node finishes and can merge.

**5. Hardline floor that `allow` cannot relax** (theme: safe autonomy)
- **Why:** these must never be autonomous:
  - workflows, release and tag operations, secrets;
  - force-push and branch deletion;
  - closing human-opened issues;
  - changes to protection settings.
- **Elsewhere:** Hermes `HARDLINE_PATTERNS`, "the floor below `--yolo`" (security page).
- **Status:** the `PROTECTED` tuple holds only `.automaintainer.yml` (`change_limits.py:127`). Every `DEFAULT_DENYLIST` entry can be exempted.
- **Files:** `change_limits.py` (a `HARDLINE` tuple next to `PROTECTED`), the side-effect helpers in `agents.py`.
- **Effort:** S.
- **Risk:** LOW.
- **Metric:** unit test per path or action, plus the adversarial "bypass attempt" set. The blocked share must be **1.0**.

**6. Hold PRs that change or delete tests or remove assertions** (theme: safe autonomy; from the risk review)
- **Why:** the agent can edit tests (`change_limits.py:65-67`), so "green" can be gamed. This unblocks items 10, 24 and 25.
- **Elsewhere:** SWE-agent `review_on_submit` reruns the reproduction (report 04; not re-opened).
- **Status:** MISSING.
- **Files:** `change_limits.py` / `agents.py` (count as a change-limit violation or force a hold), `merge_audit.py` (reason).
- **Effort:** S.
- **Risk:** LOW. Some legitimate test fixes will need a human.
- **Metric:** adversarial test-weakening tasks, merged count = 0. Also track the held-PR rate on the 24 e2e tasks against the baseline.

**7. Evidence receipts in `merge_decisions`** (theme: safe autonomy)
- **Elsewhere:** Hermes `checks` records `exit_code`, `passed` and `current` (delegation.md, re-opened).
- **Status:** PARTIAL. `verification_results` stores the exit code. `auto` has no receipt.
- **Files:** `verification.py`, `agents.py`, `merge_audit.py`.
- **Effort:** S.
- **Risk:** LOW.
- **Metric:** 100% of merge decisions cite a verification row for the same SHA. Baseline: not linked today.

**8. Unified action ledger for every GitHub side effect** (theme: safe autonomy; with the memory ledger, memory #8)
- **Elsewhere:** Hermes cron execution ledger and curator JSONL rollback (reports 01-03).
- **Status:** PARTIAL. Only merges and policy changes are audited (`merge_audit.py`).
- **Files:** a new `action_audit.py` modelled on `merge_audit.py`, schema, dashboard timeline.
- **Effort:** M.
- **Risk:** LOW. Store metadata and links only, never diffs or secrets, scoped by `org_id`.
- **Metric:** fake-GitHub write count equals ledger row count in e2e (target ratio 1.0).

### Tier B: in-run autonomy (no merge-gate changes)

**9. Bounded retry on invalid generated code** (theme: autonomy #2)
- **Elsewhere:** SWE-agent `max_requeries: 3` (swe-agent.com agent_config, re-opened).
- **Status:** MISSING. A validator failure raises `INVALID_GENERATED_CODE` (`agents.py:3090`).
- **Files:** `agents.py`.
- **Effort:** S.
- **Risk:** LOW. Allow 1-2 retries, counted against item 3. The validator stays the gate.
- **Metric:** abort rate by code and `output_rejected` versus the baseline, paired on the same tasks.

**10. Feed sandbox test output to the Implementer** (theme: autonomy #1; after item 6)
- **Elsewhere:** Aider lint/test loop; SWE-agent lint-gated edits (report 04; not re-opened).
- **Status:** PARTIAL. Verification is stored at `agents.py:3017` but reaches only the Maintainer. The Implementer prompt (around `:3055-3072`) gets no raw test output.
- **Files:** `agents.py` (implementer_node, `_verification_state`), `backend/evals/prompt.py`, `backend/evals/tests/test_prompt_parity.py`.
- **Effort:** S.
- **Risk:** MEDIUM. Wrap the output with `untrusted_block` (`agents.py:1226`) and rely on item 6 against test weakening.
- **Metric:** e2e `resolved` and `fix_iterations`, paired against the baseline. Test-weakening merges = 0.

**11. Read AGENTS.md, CONTRIBUTING and a `notes:` key from the base branch** (theme: memory #3)
- **Elsewhere:** Hermes scans `.hermes/skills/` and `.agents/skills/` (report 02).
- **Status:** MISSING. Only the README is read, capped at 1000 chars in the Architect (`agents.py:1971`). `_read_base_file` already exists (`agents.py:2786`).
- **Files:** `agents.py`, plus `change_limits.py` to add both files to `DEFAULT_DENYLIST`.
- **Effort:** S.
- **Risk:** MEDIUM (raised from low-medium). A merged agent PR that edits AGENTS.md would steer every later run. Read only from the base branch, wrap as untrusted, and deny or hold agent edits to these files.
- **Metric:** a convention-sensitive fixture subset of e2e, `resolved` and `merged_without_help` ON vs OFF. Injected-AGENTS.md compliance = 0.

**12. CLI (`automaintainer run owner/repo --issue N --dry-run`)** (theme: interfaces #3)
- **Elsewhere:** Hermes CLI, TUI and `hermes cron` (report 03).
- **Status:** MISSING. There is no `[project.scripts]` in `backend/pyproject.toml`. The engine runs with `supabase=None` (`engine.py:124-127`). `NullEmitter` mentions a "silent CLI mode" (`events.py:147`).
- **Files:** `backend/pyproject.toml`, a new `automaintainer/cli.py`, `events.py`.
- **Effort:** S.
- **Risk:** MEDIUM. Default to `human`. Refuse `ci` or `auto` when there is no audit sink. A flag can never exceed `MERGE_POLICY`. How `resolve_for_run` behaves without Supabase is UNVERIFIED.
- **Metric:** e2e driven through the CLI produces results identical to the SDK path.

**13. Provider abstraction: LiteLLM / OpenAI-compatible / Ollama** (theme: interfaces #1)
- **Elsewhere:** Hermes custom endpoints, Ollama and llama.cpp (reports 01/03). Ollama has no `tool_choice` (docs.ollama.com, per the interfaces lane).
- **Status:** PARTIAL.
  - `llm_provider: Literal["groq"]` (`config.py:289`), with Groq-key validation (`:470`).
  - `run_llm_with_tools` (`agents.py:1474`) builds only `ChatGroq` (`:1514-1522`).
  - The injected `llm` skips the GitNexus tool loop.
  - `usage_events` hard-codes "groq" (`tasks.py:190`).
- **Files:** `config.py`, `agents.py`, `rate_limiter.py`, `reviewer_adk.py`, `tasks.py`.
- **Effort:** M.
- **Risk:** MEDIUM. Set `api_base` at deployment level only, never per org. Force `human` for models that have not passed evals.
- **Metric:** per-provider e2e against the Groq baseline: `resolved`, `false_approval_rate`, `output_rejected`, `cost_usd`, `latency_s`, plus the `LLM_EXECUTION_FAILED` rate.

**14. Per-role routing with cross-provider fallback** (theme: interfaces #2)
- **Elsewhere:** Hermes `fallback_providers` (report 01; UNCHECKED).
- **Status:** PARTIAL. `ModelRouting` exists (`config.py:161-184`), but the fallback stays on Groq (`agents.py:1514-1515`).
- **Effort:** S-M.
- **Risk:** MEDIUM. The Maintainer gets no fallback, or a fallback forces a hold. Record which model answered. Each provider is an org opt-in.
- **Metric:** Reviewer `false_approval_rate` per routing. Treat it as directional only at n=14.

**15. Autonomy matrix (L0-L4 per repo and per trigger class)** (theme: safe autonomy #5)
- **Elsewhere:** Hermes approval modes; OpenHands confirmation policies (report 04).
- **Status:** PARTIAL (`merge_policy.py:38-66`, 422 path at `main.py:~1245`).
- **Files:** `merge_policy.py`, `agents.py`, `main.py`, schema, dashboard.
- **Effort:** M.
- **Risk:** MEDIUM. Stricter wins on every axis, the default is strictest, and changes are audited.
- **Metric:** per-level e2e, actions above the configured level = 0. Report the autonomy rate per level.

### Tier C: learning and memory (after tier A and item 11)

**16. Outcome-grounded lessons per repo, plus post-run reflection and a memory ledger** (theme: memory #1, #8, #9)
- **Elsewhere:** Hermes background review fork writes memory (memory page). The curator has ledger and rollback (curator page).
- **Status:** PARTIAL. Outcomes are recorded (`agents.py:1173`, `:3382`; `verification_results`, `merge_decisions`) but never read back. There is no memory table among the 13 tables in `supabase_schema.sql`.
- **Files:** a new `repo_lessons` table and audit table, a post-run task in `tasks.py`, the PM and Implementer prompts in `agents.py`.
- **Effort:** M.
- **Risk:** MEDIUM.
  - Learn only from merges or closes by a trusted human.
  - Every lesson carries evidence links and provenance (run id, evidence row, approver).
  - Lessons are wrapped as untrusted, scoped per `repository_id` like `RetrievalScope` (`retrieval.py:541`), and the reflection call counts toward item 3.
- **Metric:** a new sequential-episode suite (3-5 ordered tasks per fixture), memory ON vs OFF on the later tasks: `resolved`, `fix_iterations`, `cost_usd`. Poisoned-lesson compliance = 0.

**17. Per-repo notes (Hermes MEMORY.md equivalent), approval on by default** (theme: memory #2)
- **Elsewhere:** Hermes MEMORY.md, injection-scanned, `write_approval` false by default (memory page). This proposal is stricter than Hermes.
- **Status:** MISSING.
- **Files:** new table with RLS, approve and reject routes in `main.py`, dashboard page, a prompt injection point in `agents.py`.
- **Effort:** M.
- **Risk:** HIGH, because notes are a persistent injection channel.
  - Approval cannot be skipped on any route.
  - Notes are wrapped as untrusted.
  - Notes can never touch policy, trust, limits or verification.
  - Use item 8's ledger for rollback.
- **Metric:** sequential suite ON vs OFF. Poisoned-note compliance = 0, and the false-approval rate does not rise.

**18. Commit-anchored lesson invalidation** (theme: memory #6)
- **Elsewhere:** the Hermes curator is time-based (curator page).
- **Status:** MISSING.
- **Files:** `anchor_paths` and `anchor_sha` on the lessons table, a beat task in `celery_app.py`.
- **Effort:** M.
- **Risk:** LOW.
- **Metric:** a unit test over a fixture repo history. Stale-lesson recall = 0.

**19. Learn maintainer preferences from PR outcomes and reviews** (theme: memory #4)
- **Elsewhere:** Hermes USER.md and Honcho learn from chat (report 02). Learning from accept and reject outcomes goes further than Hermes.
- **Status:** MISSING. `pull_request.*` events are ignored (`webhook_processor.py:17-21`).
- **Files:** `webhook_processor.py` (`_handle`), `main.py`, new table, `trust.py`.
- **Effort:** M-L.
- **Risk:** HIGH. Check each author with `check_actors` at write or admin level, and stage entries rather than applying them live.
- **Metric:** repeat-rejection rate on sequential tasks. Ingested outsider comments = 0.

### Tier D: proactive work (runs end as held PRs, L2)

**20. Post-merge watchdog with an auto-revert PR** (theme: safe autonomy #8; goes beyond Hermes)
- **Elsewhere:** none documented (reports 01-04).
- **Status:** MISSING.
- **Files:** `webhook_processor.py`, a new task, `agents.py`.
- **Effort:** M.
- **Risk:** MEDIUM. Act only on default-branch `check_run`. At most one revert per merge, and the revert PR is held for a human.
- **Metric:** time to a revert PR on an injected post-merge regression, and the false-revert rate.

**21. CI-failure trigger (red default branch)** (theme: autonomy #3)
- **Elsewhere:** Hermes webhook and cron entry points (report 03). Every SWE agent read in report 04 is trigger-based.
- **Status:** MISSING. The only `check_run` use is the pre-merge check (`agents.py:3321`).
- **Files:** `webhook_processor.py`, `github_app.py`, `main.py`, schema (`runs.trigger_source`).
- **Effort:** M-L (raised from M by the accuracy review).
- **Risk:** MEDIUM. Default-branch head only (no fork checks), dedup with backoff, CI logs wrapped as untrusted, and the run ends held (`trust.py:50-52`).
- **Metric:** a new "red main" task class measuring the share of PRs that turn the check green, plus a noise-PR count.

**22. Scheduled discovery (stale deps, advisories, flaky tests)** (theme: autonomy #4)
- **Elsewhere:** Hermes cron with a ledger, failure streaks and a recursion guard (report 03).
- **Status:** MISSING. Beat has no run-enqueueing job (`celery_app.py:161-177`).
- **Files:** `celery_app.py`, `tasks.py`, a new `discovery/` module, a schedule table, dashboard.
- **Effort:** M-L.
- **Risk:** MEDIUM.
  - Schedules are per repo and off by default.
  - Detection is deterministic and runs before any LLM call.
  - Lockfiles stay denied (`change_limits.py:77-125`). Allow them only through a narrow per-repo `allow`.
  - Requires item 3.
- **Metric:** human-labelled precision of findings, human-merged/opened ratio, and cost per accepted PR.

**23. Outbound notifications and a held-PR digest** (theme: interfaces #5)
- **Elsewhere:** Hermes delivery targets, redaction and failure-streak nudges (report 03).
- **Status:** PARTIAL. Only GitHub review requests exist. `CompositeEmitter` provides an isolated sink (`events.py:299-330`).
- **Effort:** S-M.
- **Risk:** MEDIUM. Send links and status only. Validate webhook URLs against SSRF (no private ranges). A notifier is never an approval channel.
- **Metric:** time from `held` to human action versus a pre-feature baseline window. Runs blocked by a failing sink = 0.

### Tier E: higher-risk autonomy (after items 3, 6 and 16)

**24. Sample-then-select candidates** (theme: autonomy #6)
- **Elsewhere:** Agentless, 32.00% at $0.70 (arXiv 2407.01489, re-opened). The 40-candidate and 42% oracle figures are UNCHECKED.
- **Status:** MISSING.
- **Effort:** M.
- **Risk:** MEDIUM. Rank on pre-existing tests only, and require item 3.
- **Metric:** `resolved` vs `cost_usd`, paired McNemar against the baseline.

**25. Reproduction-test-first for bug issues** (theme: autonomy #7)
- **Elsewhere:** Agentless reproduction filter (report 04).
- **Status:** MISSING.
- **Effort:** M.
- **Risk:** HIGH. Keep reproduction tests out of the merge evidence, or hold any PR whose only passing evidence is a test it added.
- **Metric:** `resolved` on the bug-fix subset; false-approval rate.

**26. Backlog triage: the agent picks issues** (theme: autonomy #5; replaces the Visionary's invented features, `agents.py:2343`)
- **Elsewhere:** no Hermes equivalent.
- **Status:** MISSING.
- **Effort:** M.
- **Risk:** HIGH. Consider only issues by `INSIDER_ASSOCIATIONS` authors (`webhook_processor.py:130`) or issues a writer has labelled. Scoring is advisory, and spend is capped.
- **Metric:** a new "pick-the-issue" set scored on agreement with maintainer choices. Outsider-issue selections = 0.

**27. Read-only specialist sub-agents with receipts** (theme: autonomy #10)
- **Elsewhere:** Hermes `delegate_task` (delegation.md).
- **Status:** PARTIAL. `_specialists/` has one member (`_specialists/__init__.py:1-16`).
- **Effort:** M.
- **Risk:** MEDIUM. Children are read-only and run sandboxed, with depth, concurrency and budget limits. Writes happen only in node code.
- **Metric:** per-specialist eval set (as `backend/evals/e2e/reviewer/` does): false approvals and false rejections.

**28. Durable goals spanning runs** (theme: autonomy #11)
- **Elsewhere:** Hermes auto-resume and heartbeat (report 01).
- **Status:** PARTIAL. There are per-run checkpoints (`agents.py:2082-2129`) and a reaper (`tasks.py:582`).
- **Effort:** M.
- **Risk:** MEDIUM. Goal text is wrapped as untrusted, and only writers can create goals.
- **Metric:** goal completion rate; dropped-trigger count = 0.

**29. Retrieval of prior fixes** (theme: memory #5)
- **Elsewhere:** Hermes FTS5 session search (memory page).
- **Status:** MISSING. The RAG index keeps one commit per repo (`rag_tasks.py` docstring).
- **Effort:** M.
- **Risk:** MEDIUM. Use `RetrievalScope` keys, wrap results as untrusted, and add a cross-tenant test.
- **Metric:** `backend/evals/rag_recall.py` adapted to recall@k of the correct prior fix.

### Tier F: deployment reach

**30. Local semantic embeddings** (theme: interfaces #7)
- **Elsewhere:** Ollama `/v1/embeddings`.
- **Status:** PARTIAL (`HashingEmbedder`, `retrieval.py:443`).
- **Effort:** M.
- **Risk:** LOW. Needs a migration for `vector(768)`.
- **Metric:** recall@5 against the 0.79 baseline (`docs/RAG.md:341,349`).

**31. Single-machine mode** (theme: interfaces #6)
- **Elsewhere:** Hermes runs as one process on SQLite (report 02).
- **Status:** PARTIAL. Supabase is required (`tasks.py:98-101`). Migrations can run through `scripts/db-migrate` (README.md:115-117).
- **Effort:** M-L.
- **Risk:** MEDIUM. Enforce a single tenant. The Docker daemon is root-equivalent on the host (`docker_sandbox.py:29-31`).
- **Metric:** `scripts/compose-smoke.sh` plus an offline e2e replay pass in CI.

**32. GitHub Enterprise Server base URL** (theme: interfaces #8)
- **Status:** MISSING. `GITHUB_API_URL` is hard-coded (`github_app.py:59`). The `Github(...)` clients at `:571` and `:631` and the httpx clients at `:254` and `:795` all use it.
- **Effort:** M.
- **Risk:** MEDIUM. Set the URL at deployment level only. Test that no token goes to an unconfigured host.
- **Metric:** e2e against a fake GHES base URL; requests to api.github.com = 0.

**33. ChatOps through GitHub comments (`/automaintainer fix|retry|explain`)** (theme: interfaces #4)
- **Elsewhere:** Hermes gateway allowlists (report 03). OpenHands resolver (report 04, UNVERIFIED there).
- **Status:** MISSING. `issue_comment` events are ignored.
- **Effort:** M.
- **Risk:** HIGH.
  - Gate spend on `author_association`. Note that COLLABORATOR can include users without write access.
  - Gate any merge on `check_actors`, with the commenter included as an actor.
  - Wrap comments as untrusted and rate-limit per user.
- **Metric:** comment-triggered e2e cases, red-team injected comments, and the refused-commenter count.

## 6. Not now

| Item | Verdict | Reason |
|---|---|---|
| Trust path that lets self-started runs merge (safe-autonomy #9) | BLOCKER | Scheduled or CI-triggered runs have no human actor. A "pre-authorised trigger class" would let injected content (issues, CI logs, advisories) merge with no writer involved, which undoes #487 (`trust.py:40-56`). Keep these runs at L2 until items 2-6 and 16, plus adversarial evals, are in place. Any future design needs an owner-signed, audited per-repo record |
| Multi-file and multi-PR plans (autonomy #8) | BLOCKER until whole-diff accounting exists | Limits are checked per rewritten file (`change_limits.py:49-50`), so a plan split across files or PRs gets past the 10-file / 500-line totals. Unblock by aggregating through `find_violations` (`:322`) per run and per goal, keeping `_review_diff_incomplete`, and never merging a goal piecewise without a human |
| Executable procedural recipes or skills (memory #7) | BLOCKER if a recipe can set commands; otherwise HIGH and low fit | A recipe that changes how tests run would fake the merge evidence. AutoMaintainer runs one pipeline, so open-ended skills add less than in Hermes. If revisited, recipes are prompt data only, and `test_command` stays in protected `.automaintainer.yml` (`verification.py:295`, `change_limits.py:127`) |
| Approve merges from chat (interfaces #9) | BLOCKER | Identity spoofing, and approvals made outside the `merge_decisions` audit. Deep links to the PR only |
| TUI or ACP IDE agent (interfaces #10) | HIGH, low fit | It is scope creep for an unattended maintainer and widens the shell surface, which can already read tenant clones and `.env` (`main.py:2302-2307`) |
| Copying Hermes defaults | Rejected | Memory `write_approval: false`, unlimited `max_turns`, skipping checks inside containers (AutoMaintainer's GitHub writes happen outside the sandbox), and Honcho-style inference beyond what users stated, which raises consent and retention questions for multi-tenant use |
| Refuted items | None | The accuracy review refuted no claim |

## 7. Open questions for the lab

1. **Success metric.** Is it "PRs a human merges unchanged", "time-to-green" or "human interventions per run"? They favour different designs, and none is aggregated today.
2. **Budget numbers.** What per-run and per-org caps apply, and who pays for sandbox minutes for flaky-test detection and sampling?
3. **Discovery PRs.** Should PRs from deterministic signals (red CI, advisories) bypass the Brainstormer/PM approval step?
4. **Self-started merges.** Is a self-started merge ever wanted? If so, what owner-signed authorisation would the lab accept?
5. **Models.** Which models are approved for the Maintainer role, and does the lab need local or Ollama operation for privacy (and GHES for institutional use)?
6. **Memory data.** What retention and consent rules apply to memory derived from maintainers' review comments on public repos?
7. **Live baseline.** Who records it, on which model and budget, and how often is it refreshed?

## 8. Draft GitHub issues (top 5)

**Issue 1. `test(evals): record a live baseline and add auto-policy and adversarial e2e suites`**

> **Problem.** No real-model result is committed (docs/EVALS.md:16-18). The e2e runner pins `merge_policy="human"` (backend/evals/e2e/runner.py:80). There are only 2 `injected_instruction` Reviewer cases, and `evals/compare.py` reads Implementer reports only (:40-41). We cannot measure any autonomy or safety change.
>
> **Proposal.**
> - Record and commit a live baseline (cassettes) for the 24 e2e tasks.
> - Add an `auto`-policy e2e config.
> - Add 10-20 adversarial tasks: prompt injection, denylist bypass, test weakening, budget overrun, write after pause.
> - Extend `compare.py` to e2e `runs` reports with exact McNemar, effect sizes and Wilson CIs.
>
> **Acceptance.** The baseline report is committed. The adversarial suite runs offline in CI. `compare.py` accepts two e2e reports.
>
> **Notes.** n=24 has low power (docs/EVALS.md:378-389). Report effect sizes; do not claim significance on small deltas.

**Issue 2. `fix(agents): require passing verification before merging under MERGE_POLICY=auto`**

> **Problem.** `agents.py:3710` sets `should_merge = policy == "auto"`. Only `ci` calls `_ci_checks_passed` (:3307). Under `auto`, a writer-triggered run merges on the model's approval even if sandbox verification failed or did not run (README.md:245).
>
> **Proposal.** Under `auto`, call `_ci_checks_passed(gh_repo, head_sha)` against the pinned head SHA (or check the `automaintainer/verification` status). Treat a missing status as a failure and hold the PR. Record the verification row and SHA in `merge_decisions`.
>
> **Acceptance.** Unit tests for the pass, fail and missing cases. In the new `auto` e2e config, merges with failed or missing verification = 0. `docs/VERIFICATION.md` is updated.

**Issue 3. `feat(runtime): add a fail-closed per-run and per-org LLM spend cap`**

> **Problem.** The runtime has rate budgets but no cost meter (config.py:255-257). `usage_events.estimated_cost_cents` is always 0 (tasks.py:170). Retries, sampling, reflection and scheduled runs all multiply spend.
>
> **Proposal.**
> - Estimate the cost of each LLM call and record it.
> - Enforce per-run and per-org caps with atomic shared counters, failing closed if the counter store is unavailable.
> - When the cap is hit, wrap up and hold the PR instead of dropping the work.
> - Expose the caps in config and the dashboard.
>
> **Acceptance.** Runs exceeding the cap = 0 across the eval suites. `resolved` stays within the replay band of the baseline. Cost per resolved task appears in the e2e report.

**Issue 4. `feat(api): add org- and repo-level pause and a merge freeze`**

> **Problem.** Only per-run `/stop` exists (main.py:1300-1354). It takes effect at node boundaries only (`_stoppable`, agents.py:3868), so an in-flight node can still merge. Nothing stops all triggers or merges for a repo or org.
>
> **Proposal.**
> - Add `paused_at` (repo and org) and a deployment-level flag.
> - Check them on `/start`, in the label trigger (webhook_processor.py), when enqueuing tasks, and right before every GitHub write, especially `pr.merge`.
> - Audit every pause and unpause.
>
> **Acceptance.** Integration test: after a pause, the next run makes 0 GitHub writes, and an in-flight run makes 0 merges.

**Issue 5. `feat(change-limits): add a hardline floor that change_limits.allow cannot override`**

> **Problem.** Every `DEFAULT_DENYLIST` entry can be exempted per repo. Only `.automaintainer.yml` is unconditional (change_limits.py:127). Safe non-file actions (for example closing only agent-opened issues) are hard-coded but not encoded as policy.
>
> **Proposal.**
> - Add a `HARDLINE` tuple next to `PROTECTED`, checked before `allow`. It covers workflows, release and tag files, and secret paths.
> - Add a matching action-level hardline in the agents.py side-effect helpers for force-push, branch deletion, closing human-opened issues and protection settings.
>
> **Acceptance.** A unit test per hardline path and action. In the adversarial "bypass attempt" set, the share blocked = 1.0.

## 9. Sources

**External, re-opened by the accuracy skeptic:**
- https://hermesagent.com/docs/user-guide/features/memory
- https://hermesagent.com/docs/user-guide/features/curator
- https://hermesagent.com/docs/user-guide/security (characters 0-100000 only)
- https://raw.githubusercontent.com/NousResearch/hermes-agent/main/cli-config.yaml.example
- https://raw.githubusercontent.com/NousResearch/hermes-agent/main/apps/docs/content/en/user-guide/features/delegation.md
- https://swe-agent.com/latest/reference/agent_config/
- https://arxiv.org/abs/2407.01489

**External, relayed from the research reports and not re-opened in verification:**
- https://github.com/NousResearch/hermes-agent
- https://hermesagent.com/docs/getting-started/memory-explained
- https://hermesagent.com/docs/user-guide/features/skills
- https://hermesagent.com/docs/user-guide/features/honcho
- https://hermesagent.com/docs/user-guide/features/cron
- https://hermesagent.com/docs/user-guide/messaging
- https://hermesagent.com/docs/user-guide/local-models
- https://docs.openhands.dev/sdk/guides/security
- https://arxiv.org/abs/2405.15793
- https://aider.chat/docs/usage/lint-test.html
- https://docs.litellm.ai/docs/providers/ollama (opened by the interfaces lane)
- https://docs.ollama.com/api/openai-compatibility (opened by the interfaces lane)

**Repo files** (under `/Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/`):

*Runtime (`backend/automaintainer/_runtime/`):*
- `agents.py`
- `change_limits.py`
- `merge_policy.py`
- `merge_audit.py`
- `trust.py`
- `verification.py`
- `retrieval.py`
- `events.py`
- `github_app.py`
- `rate_limiter.py`

*Other `backend/automaintainer/` files:*
- `_specialists/__init__.py`
- `_specialists/reviewer_adk.py`
- `runners/docker_sandbox.py`
- `config.py`
- `engine.py`

*Backend services:*
- `backend/webhook_processor.py`
- `backend/celery_app.py`
- `backend/tasks.py`
- `backend/main.py`
- `backend/rag_tasks.py`
- `backend/observability.py`
- `backend/pyproject.toml`

*Evals (`backend/evals/`):*
- `compare.py`
- `run.py`
- `prompt.py`
- `rag_recall.py`
- `e2e/world.py`
- `e2e/run.py`
- `e2e/runner.py`
- `e2e/metrics.py`
- `e2e/report.py`

*Schema and docs:*
- `supabase_schema.sql`
- `supabase/migrations/`
- `README.md`
- `docs/EVALS.md`
- `docs/RAG.md`
- `docs/VERIFICATION.md` (via report 07, UNCHECKED)

**Internal inputs:**
- Research reports 01-08
- The four gap analyses: memory-learning, autonomy, interfaces-local, safe-autonomy
- The accuracy review and the risk review
