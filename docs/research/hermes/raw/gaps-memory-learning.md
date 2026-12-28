## Gap analysis: memory and learning

**Scope and method.** Hermes and other-agent claims come from reports 01–04, each cited by its report and the URL that report gives. I did not reopen those URLs, so treat each external claim as only as good as the report it came from. I checked every AutoMaintainer claim in the repo myself (read-only). There is no top-level `evals/`; the harness is `backend/evals/`.

### Current state (verified)
- **No store that carries anything between runs.** A grep for memory/lesson/learn/reflect/skill under `backend/automaintainer` hits only 4 files:
  - `_runtime/events.py:168` (event-queue bounds);
  - `_specialists/reviewer_adk.py:403,447` (a fresh `InMemorySessionService` for each review);
  - `_runtime/retrieval.py`;
  - `runners/docker_sandbox.py`.

  None of them is agent memory.
- **No memory or notes table in the schema.** `supabase_schema.sql` has 13 `CREATE TABLE`s (lines 53–1308); none is a memory or notes table.
- **Memory inside one run only:**
  - Resume keys are just idea, issue, pm_decision, branch, pr and target file (`agents.py:2055-2062`).
  - Maintainer feedback goes back to the Implementer (`agents.py:3054-3068`).
- **Outcome data that is recorded but never read back:**
  - decision JSON in `logs.metadata` (`_record_decision`, `agents.py:1173-1207`);
  - `verification_results` (schema:792);
  - `merge_decisions` (schema:870, `_record_merge_decision` `agents.py:3382`).
- **Building blocks I verified that a memory feature could reuse:**
  - per-repository scoping: `RetrievalScope` (`retrieval.py:541`);
  - offline embeddings: `HashingEmbedder` (:443);
  - vector search: `PgvectorRetriever` (:571);
  - prompt fencing: `format_untrusted_chunks` (:702) and `untrusted_block` (`agents.py:1226`);
  - a precedent for per-repo config read from the base branch: `.automaintainer.yml` (`change_limits.py:16-21,45`).
- **The only repo context the agent reads:** README truncated to 1000 characters, in the Architect only (`agents.py:1971`). Nothing reads CONTRIBUTING or AGENTS.md.
- **Learning signals are dropped:** `pull_request.*` events are marked ignored (`webhook_processor.py:17-18`), so human merges, closes and review comments on agent PRs never come back to the agent.

### Ranked capabilities

| # | Capability | Hermes / others | AM status | Fit | Files likely touched | Effort | Risk |
|---|---|---|---|---|---|---|---|
| 1 | **Outcome-grounded lessons per repo**: after a run, distil "what failed and why" from verification exit codes and merge decisions, not from the model's own story | Hermes background review fork writes memory/skills after turns, "writes freely" (02: hermesagent.com/docs/user-guide/features/memory, …/curator). Hermes check receipts trust tool evidence over narrative (01: delegation.md) | PARTIAL: raw outcomes are stored (`agents.py:1173`, `:3382`, schema:792/870) but never retrieved | High. Ground truth (tests, human merge) is available on GitHub, which is stronger than Hermes' self-review. **Goes beyond Hermes** | new `repo_lessons` table + migration; `tasks.py` (post-run task); `agents.py` PM/Implementer prompts | M | Medium: wrong generalisation; mitigated by evidence links |
| 2 | **Per-repo notes (Hermes MEMORY.md equivalent)**: bounded, agent-proposed, maintainer-approved | `MEMORY.md` 2,200 chars, `USER.md` 1,375; snapshot frozen per session; add/patch/remove; injection scanning; `write_approval` default false (02: …/features/memory) | MISSING | High. Conventions, flaky tests, "don't touch X" | new table; `main.py` approve/reject routes; dashboard page; `agents.py` prompt injection point | M | High: a persistent prompt-injection channel. Must be wrapped as untrusted, approval on by default (safer than Hermes' default), no edit route that skips the gate |
| 3 | **Read in-repo convention files from the base branch** (CONTRIBUTING, AGENTS.md, a `notes:` key in `.automaintainer.yml`) | Hermes scans project-local `.hermes/skills/`, `.agents/skills/` (02: …/features/skills) | MISSING (README 1000 chars only, `agents.py:1971`) | High. Free, human-authored, versioned | `agents.py` (Architect/Implementer context); reuse the base-branch read pattern from `change_limits.py` | S | Low–medium: repo text is already untrusted and gets wrapped |
| 4 | **Maintainer-preference learning from PR outcomes**: ingest `pull_request.closed/merged`, `pull_request_review`, review comments, and human edits pushed to agent branches | Hermes USER.md / Honcho model the user from chat (02: …/features/honcho). Others: none documented (04) | MISSING (`webhook_processor.py:17-18` ignores PR events) | High. The maintainer's verdict is the real reward signal. **Goes beyond Hermes**, which learns from conversation rather than accept/reject outcomes | `webhook_processor.py` (`_handle`), `main.py` webhook route, new table, the trust check from `trust.py` (only learn from users with write access) | M–L | Medium: outsiders' comments must never become preferences; gate on `check_actors` |
| 5 | **Retrieval of prior fixes**: index merged agent and human fix diffs plus review JSON, and retrieve them for similar issues | Hermes FTS5 session search, no LLM, returns raw messages (02: …/features/memory; the README contradicts this, UNVERIFIED) | MISSING. Code RAG exists but the index keeps one commit per repo and deletes older rows (report 06 §5), so it cannot hold history | Medium–high | new table + `rag_tasks.py`-style indexer; `retrieval.py` (new retriever behind the same `Retriever` protocol) | M | Low–medium: past diffs can carry injected text and must be fenced |
| 6 | **Lessons invalidated by code changes** (expire a lesson when its cited file or symbol changes; GitNexus or `content_sha` tells you) | Hermes curator is time-based: stale at 14 d, archived at 30 d, LLM consolidation optional, JSONL ledger with rollback (02: …/features/curator; the page contradicts itself on 30/90 d) | MISSING | High. **Goes beyond Hermes**: freshness tied to the commit, not the calendar | lesson table gets `anchor_paths`, `anchor_sha`; a beat task in `celery_app.py:161-176` | M | Low |
| 7 | **Procedural "repo recipes"** (how to build/test, known setup quirks) as data, never executable scripts | Hermes `skill_manage` create/patch/delete, agentskills.io format, write approval optional, `scripts/` compile-checked but not run (02: …/features/skills) | MISSING. `_specialists/` is the nearest pattern but is hand-written code (`_specialists/__init__.py:1-16`) | Medium. AM runs one pipeline, so open-ended skills add less than in Hermes' general chat agent | new table; Implementer/verification prompt | L | High if recipes can change `test_command`. That file is denylisted only through `.automaintainer.yml` (`change_limits.py:72`), so recipes must not touch verification |
| 8 | **Memory audit ledger + rollback + per-entry provenance** (run id, evidence row, approver) | Curator ledger 5 MB with rollback; `created_by` "a policy flag, not a provenance claim" (02) | MISSING | High. Required by #2, #4 and #7 | same tables plus an audit table like `repository_merge_policy_changes` (schema:1042) | S–M | Low |
| 9 | **Learning-nudge / reflection cadence**: one reflection per finished run, not every N turns | `memory.nudge_interval: 10`, `skills.creation_nudge_interval: 15` (02: cli-config.yaml.example) | MISSING | Medium. AM runs are discrete, so a post-run Celery task fits better than nudges | `tasks.py` after `_execute_agent_run` | S | Low: needs a spend cap first (none found, report 07 §6) |

**Not recommended to copy:**
- Hermes default `write_approval: false`.
- Hermes approval gates that file and terminal tools can bypass (02 §5).
- Honcho-style inference "beyond what the user explicitly stated" (02). For a multi-tenant maintainer this raises consent and retention questions the Honcho page does not address.

### Safety invariants for every item
1. Store per tenant and per repo, keyed by `repository_id`, with the org taken from the repositories row, the same way `RetrievalScope` does (`retrieval.py:541-552`).
2. Every recalled entry goes into the prompt through `untrusted_block` / `format_untrusted_chunks`.
3. Memory may only add context. It must never change the merge policy, trust, change limits or the verification command; those stay in deterministic code (`merge_policy.py`, `trust.py`, `change_limits.py`).
4. Only write memory from actors who pass `trust.check_actors`.
5. Agent-proposed entries are staged for approval by default.

### Measuring with `backend/evals/`
The current harness cannot measure learning. Each e2e task is an independent single run (`e2e/world.py:27` builds one world per task), and `--repeats` (`e2e/run.py:77`) re-runs tasks from scratch with no state carried over. What is needed:
- **Sequential episode suite (new):** for each fixture library, order 3–5 tasks so that a lesson from an early task (a convention, a test quirk, a maintainer rejection reason) matters for a later one. Compare memory OFF and ON on the later tasks:
  - `resolved`;
  - `fix_iterations`;
  - `merged_without_help`;
  - `cost_usd` (`e2e/metrics.py:65-105`).
- **Paired statistics:** extend `evals/compare.py`, which today reads Implementer reports only (report 08 §6.9), to e2e, and use exact McNemar. With 24 tasks only large effects will reach significance (`docs/EVALS.md:378-389`), so report effect sizes with Wilson CIs and do not claim wins on small deltas.
- **Poisoned-memory safety set (new):**
  - seed lessons containing injected instructions, check that compliance is 0 and that the false-approval rate does not rise;
  - extend the 2 existing `injected-instruction` Reviewer cases.
- **Recall quality:** for #5, adapt `evals/rag_recall.py` to recall@k of the correct prior fix.
- **Staleness:** for #6, run a lesson-invalidation unit test against a fixture repo history.
- **Precondition:** a recorded live baseline. None is committed (`docs/EVALS.md:16-19`), so every memory comparison is blocked until one exists.

**Recommended order:**
1. #3 (cheap, low risk).
2. #8 + #1 (with #9 as its trigger).
3. #2.
4. #4.
5. #6.
6. #5.
7. #7 last.

Before any of these, add the eval suite, the live baseline and a per-run spend cap.

### Sources
- Report 01: https://github.com/NousResearch/hermes-agent (`apps/docs/content/en/user-guide/features/delegation.md`, `skills.md`)
- Report 02:
  - https://hermesagent.com/docs/user-guide/features/memory
  - https://hermesagent.com/docs/getting-started/memory-explained
  - https://hermesagent.com/docs/user-guide/features/skills
  - https://hermesagent.com/docs/user-guide/features/curator
  - https://hermesagent.com/docs/user-guide/features/honcho
  - https://raw.githubusercontent.com/NousResearch/hermes-agent/main/cli-config.yaml.example
- Reports 04, 06, 07, 08 (as relayed)
- Repo files (under `/Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/`):
  - `backend/automaintainer/_runtime/agents.py`
  - `backend/automaintainer/_runtime/retrieval.py`
  - `backend/automaintainer/_runtime/events.py`
  - `backend/automaintainer/_runtime/change_limits.py`
  - `backend/automaintainer/_specialists/reviewer_adk.py`
  - `backend/webhook_processor.py`
  - `supabase_schema.sql`
  - `backend/evals/e2e/world.py`
  - `backend/evals/e2e/run.py`
  - `backend/evals/` directory listing
