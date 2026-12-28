## Risk review of the gap-analysis candidates

**Method.** This was a read-only check. I took report 07 (safety rails) as ground truth and re-read these code paths myself:
- the merge gate (`backend/automaintainer/_runtime/agents.py:3708-3750`)
- `_ci_checks_passed` (`agents.py:3307-3320`)
- `untrusted_block` (`agents.py:1209-1234`)
- `trust.py:38-56`
- the denylist and `denied_by` (`change_limits.py:60-127, 287-296`)
- where `test_command` is loaded (`verification.py:295-306`)
- the `webhook_processor.py` docstring and `INSIDER_ASSOCIATIONS` (:130, :274)
- the "no cost ceiling" docstring (`config.py:250-258`)

I opened no external URLs, so any Hermes claim depends on the reports it came from.

### Facts from the code that change several verdicts
1. **Under `auto`, a merge still has to pass the trust gate.** `should_merge = policy == "auto"` (agents.py:3710). Every later gate still runs: comment posted, diff complete, change limits, and `_trigger_trust` last (:3723-3750). The gap under `auto` is that verification is not checked. The trust check is not skipped.
2. **The verification signal is not independent of the agent.** The agent may edit test files: the denylist leaves them out on purpose (change_limits.py:65-67). Tests run on the agent's own head, and the `automaintainer/verification` status is what `ci` requires (agents.py:3317). So any loop that pushes toward a "green" result can get there by weakening tests.
3. **Content a writer merges becomes trusted input.** The trust gate "vouches for the run, not for the repository content it reads" (trust.py:54-55). If the agent writes text that is later read back as context (AGENTS.md, notes, lessons), a merged agent PR can steer future runs. That closes a self-poisoning loop.
4. **The test command is configuration.** `test_command` comes from `.automaintainer.yml` (verification.py:295), which is the one unconditionally protected path (change_limits.py:127, checked first at :289-291).
5. **No cost cap exists.** The code says so itself (config.py:255-257).

### Verdicts

**Safe-autonomy items** (these are safeguards themselves; the rating covers the risk of building them badly)

| # | Candidate | Verdict | Failure scenario | Minimum safeguard |
|---|---|---|---|---|
| S1 | Verification gates `auto` | LOW | It checks a status for a different SHA, or treats a missing status as a pass | Reuse `_ci_checks_passed` against the pinned `head_sha`. A missing status counts as a fail, as at :3317 |
| S2 | Per-run/org spend cap | LOW | The cap is counted per process, or fails open when Redis is down. The assist quotas do this already (report 07 §6) | Fail closed and hold the PR. Use atomic shared counters |
| S3 | Kill switch | LOW | Cancel only takes effect at node boundaries (`_stoppable`, agents.py:3868), so a run already in a node merges after the pause | Check the pause flag right before every GitHub write, and always before `pr.merge` |
| S4 | Hardline floor | LOW | — | A code tuple next to `PROTECTED` that `allow` cannot override |
| S5 | Autonomy matrix | MEDIUM | A new axis defaults to permissive, or the repo setting overrides the deployment ceiling | Stricter value wins on every axis, the default is strictest, and every change is audited as in main.py:1242-1266 |
| S6 | Action ledger | LOW | The ledger stores diffs or secrets, which then appear in the dashboard | Store metadata and links only. Scope by `org_id` |
| S8 | Post-merge watchdog / auto-revert | MEDIUM | Flapping CI causes repeated reverts, or a red check from an attacker triggers one | Default-branch `check_run` only. At most one revert per merge. Revert PRs are held for a human |
| S9 | Trust path for self-started runs | **BLOCKER** (for now) | A scheduled or CI-triggered run has no human actor. A "pre-authorised trigger class" lets content a prompt-injected run read (an issue, CI logs, an advisory) merge with no writer involved. This undoes #487 | Keep these runs as held PRs until S1-S4, S7 and adversarial evals exist. Any future path needs a per-repo record that is owner-signed and audited |
| S10 | Evidence receipts | LOW | — | Store the receipt with its SHA in `merge_decisions` |

**Autonomy items**

| # | Candidate | Verdict | Failure scenario | Minimum safeguard |
|---|---|---|---|---|
| A1 | Test output fed to the Implementer | MEDIUM | (a) Repo-controlled test output carries injected text. (b) The Implementer "fixes" a failure by deleting or weakening the assertion, and `ci` then merges on its own green status (fact 2) | Wrap the output with `untrusted_block`. Hold for a human any PR that changes or deletes test files or removes assertions, or count such changes as a change-limit violation |
| A2 | Bounded retry on invalid output | LOW | An unbounded retry burns budget | 1-2 retries counted against S2. The validator stays the gate |
| A3 | CI-failure trigger | MEDIUM | (a) A fork PR's failing `check_run` starts runs, letting an outsider spend LLM budget. (b) CI log text is an injection channel | Default-branch head only. Dedup with backoff. Logs wrapped as untrusted. The run ends held (trust.py:50-52) |
| A4 | Scheduled discovery | MEDIUM | Runaway spend. Lockfile bumps collide with the denylist (change_limits.py:81-91), and someone "fixes" that by widening the global `allow` | Per-repo schedule, off by default. Deterministic detection before any LLM call. Narrow per-repo `allow` only. Held PRs. Needs S2 first |
| A5 | Agent picks issues from the backlog | HIGH | An outsider files an issue written to rank first and carry an injection. The agent spends budget on it and opens a PR. The issue-author check (trust.py:20-23) only blocks the merge, not the spend or the PR | Only consider issues by `INSIDER_ASSOCIATIONS` authors (webhook_processor.py:130) or labelled by a writer. Scoring is advisory. Spend capped |
| A6 | Sample-then-select | MEDIUM | N× spend. Selection favours the candidate that passes agent-written tests | S2 first. Rank on pre-existing tests only |
| A7 | Reproduction test first | HIGH | The agent writes a weak repro test. That test becomes the merge evidence, because test files are not denied | Keep repro tests out of the merge evidence, or hold any PR whose only passing evidence is a test it added |
| A8 | Multi-file / multi-PR plans | **BLOCKER** until whole-diff accounting exists | Limits are checked per rewritten file (change_limits.py:49-50), so one plan split across files or PRs gets past the 10-file / 500-line totals | Aggregate diff limits per run and per goal through `find_violations` (:322). Keep `_review_diff_incomplete`. A goal must not merge piecewise without a human |
| A9 | Spend cap | LOW | See S2 | See S2 |
| A10 | Sub-agents | MEDIUM | A child with write or exec tools acts outside the deterministic gates, or reads `.env`/tenant clones | Children read-only. Writes only in node code. Run in the sandbox (report 07 §5 gap). Depth, concurrency and budget limits |
| A11 | Durable goals | MEDIUM | Goal state keeps untrusted text that steers later runs | Wrap goal text as untrusted. Goals created only by writers |
| A12 | Post-run reflection | see M1/M2 | — | — |

**Memory items**

| # | Candidate | Verdict | Failure scenario | Minimum safeguard |
|---|---|---|---|---|
| M1 | Outcome-grounded lessons | MEDIUM | Lessons drawn from `ci`/`auto` merges of runs that were injected under a writer trigger. Wrong generalisation | Learn only from merges or closes by a trusted human. Store evidence links. Wrap as untrusted |
| M2 | Per-repo notes | HIGH | A persistent injection survives across runs and across issues | Approval on by default and impossible to skip on any route. Per-repo/org scope with RLS. Wrapped as untrusted. Notes can never touch policy, trust, limits or verification |
| M3 | Read AGENTS.md / CONTRIBUTING | MEDIUM (the report said low-medium) | The agent edits AGENTS.md in a PR. Once it merges, every later run follows it (fact 3). Neither file is on the denylist | Read from the base branch only, wrapped as untrusted. Add both files to `DEFAULT_DENYLIST` (or hold PRs that touch them) |
| M4 | Learn from PR outcomes and reviews | HIGH | Review comments from outsiders on a public repo become "maintainer preferences" | Check each comment author with `check_actors` at write/admin level. Ingest staged, not live |
| M5 | Retrieve prior fixes | MEDIUM | Fork-contributed diffs carry injected text. A wrong `repository_id` leaks code across tenants | `RetrievalScope`-style keys (retrieval.py:541). Wrapped as untrusted. A cross-tenant test |
| M6 | Commit-anchored invalidation | LOW | — | — |
| M7 | Procedural recipes | **BLOCKER** if a recipe can set commands or execute; otherwise HIGH | A recipe changes how tests run, which fakes the merge evidence (#480 class) | Recipes are prompt data only. `test_command` stays solely in protected `.automaintainer.yml` |
| M8 | Memory ledger with rollback | LOW | — | — |
| M9 | Reflection cadence | LOW | Every run adds a reflection call that the cap does not count | Count it under S2 |

**Interface items**

| # | Candidate | Verdict | Failure scenario | Minimum safeguard |
|---|---|---|---|---|
| I1 | Any provider / Ollama | MEDIUM | (a) An `api_base` set per org sends private code and prompts to an arbitrary endpoint. (b) A weaker model raises false approvals under `ci`/`auto` | Set `api_base` at deployment level only. Pin the Maintainer to a model that passed evals, or force `human` for unevaluated models |
| I2 | Cross-provider fallback | MEDIUM | On a 429 the Maintainer silently falls back to a weaker model or a different data processor | No fallback for the Maintainer, or a fallback forces a hold. Record which model answered. Org opt-in for each provider |
| I3 | CLI | MEDIUM | A PAT with the caller's rights is used with `supabase=None`, so there may be no `merge_decisions` audit. How `resolve_for_run` behaves without Supabase is UNVERIFIED | Default to `human`. Refuse `ci`/`auto` without an audit sink. The CLI flag cannot exceed `MERGE_POLICY` |
| I4 | ChatOps through comments | HIGH | Anyone can comment on a public repo. `retry`/`fix` spends budget, and comment text becomes Implementer feedback (an injection). The `COLLABORATOR` association can include users without write | Gate the spend on the commenter's `author_association`, and gate any merge on `check_actors` with the commenter added as an actor. Wrap comments as untrusted. Rate-limit per user |
| I5 | Notifications | MEDIUM | A per-org webhook URL lets the worker make requests to internal addresses (SSRF). Diffs or secrets leak to third-party chat | Send links and status only. Validate URLs (no private ranges). A failing sink never blocks a run, and never acts as an approval |
| I6 | Single-machine mode | MEDIUM | Multi-org use without RLS. The Docker daemon is root-equivalent on the shared host (docker_sandbox.py:29-31) | Enforce a single tenant. Document the daemon risk. Keep the terminal off |
| I7 | Local embeddings | LOW | — | Migration for the vector dimension |
| I8 | GHES | MEDIUM | A per-tenant base URL receives installation tokens | Set the base URL at deployment level only. Test that no token goes to an unconfigured host |
| I9 | Approve from chat | **BLOCKER** | Identity spoofing, and merges outside the audit trail | Do not build it. Deep links only |
| I10 | TUI / ACP agent | HIGH | Widens the shell surface that can already read every tenant's clone and `.env` (main.py:2302-2307) | Out of scope for multi-tenant deployments |

### Required order (gates before autonomy)
1. S1, S2, S3, S4.
2. Hold PRs that change or delete tests (covers A1 and A7).
3. Whole-diff limits (unblocks A8).
4. Add AGENTS.md, CONTRIBUTING and memory sources to the denylist.
5. Only then: memory with approval on by default (M2), then self-started triggers (A3, A4), which end as held PRs.

Each step needs an adversarial eval set that covers injection, test-weakening, a denylist bypass, a budget overrun and writes after a pause. Each needs a recorded live baseline too; none exists (docs/EVALS.md:16-19, per the reports).

### Sources
- backend/automaintainer/_runtime/agents.py (660-675, 1209-1234, 2636-2648, 3307-3320, 3361-3366, 3455-3480, 3700-3750, 3868)
- backend/automaintainer/_runtime/trust.py (20-23, 38-56, 202-240)
- backend/automaintainer/_runtime/change_limits.py (49-50, 60-127, 284-296, 322)
- backend/automaintainer/_runtime/verification.py (290-310)
- backend/automaintainer/config.py (250-258)
- backend/webhook_processor.py (1-25, 45-46, 129-130, 274)
- Report 07 and the four gap analyses (as relayed). I opened no external URLs, and Hermes claims are not re-verified.
