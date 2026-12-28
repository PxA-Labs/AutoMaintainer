## Accuracy check of four gap analyses

**Method.** I re-read every load-bearing repo citation (read-only; no files changed, no state-changing git commands). I opened 7 external URLs (listed in Sources). Line numbers are those in the current `research/hermes-agent-gap-analysis` checkout, and paths are relative to `backend/` unless noted.

### Cross-cutting verdicts

| Claim | Verdict | Evidence |
|---|---|---|
| `auto` merges without a verification gate | CONFIRMED | `agents.py:3710` `should_merge, reason = policy == "auto", ...`. Only `ci` calls `_ci_checks_passed` (~3717). Between 3640 and 3800, `state.get("verification")` appears only at 3706 and 3759, and both are audit-record arguments, not gates. README.md:245 says auto merges "without running any tests". |
| No spend cap; `estimated_cost_cents` is unset | CONFIRMED (upgrade autonomy #9 from UNVERIFIED) | `config.py:255-257` docstring: "A cost ceiling: ... not a cost meter." `tasks.py:170` has default `estimated_cost_cents: int = 0`, and the schema has `DEFAULT 0` (supabase_schema.sql:247). `max_cost_limit` exists only as a rejected extra input in tests (`tests/test_engine_config.py:482,531`). Only the ADK Reviewer has `ReviewBudget` (`reviewer_adk.py:93-111`). |
| No memory or notes table | CONFIRMED | 13 `CREATE TABLE` in supabase_schema.sql (53–1308). The 8 files in `supabase/migrations` create the same 13 tables and no others. |
| Webhooks: only `installation*` and `issues.labeled` are handled; `pull_request.*` is ignored | CONFIRMED | `webhook_processor.py:7-21` docstring; `_handle` at :434. |
| Trust: no bot allowlist; self-started runs cannot auto-merge | CONFIRMED | `trust.py` docstring ~50-52; `check_actors` at :162; trust gate runs last at `agents.py:3743-3746`. |
| Cancel takes effect only at node boundaries | CONFIRMED | `_stoppable` `agents.py:3868`; docstring 4269-4273: "without interrupting a node in flight". |
| No org-wide or repo-wide pause | CONFIRMED | A grep for pause/kill_switch in main.py, tasks.py, webhook_processor.py and automaintainer/ finds only an unrelated "database might be paused" message (main.py:578). |
| No AGENTS.md or CONTRIBUTING read; README capped at 1000 characters | CONFIRMED | `agents.py:1971`; a grep for AGENTS.md/CONTRIBUTING in automaintainer/ returns nothing. |

### gaps-memory-learning
- Building blocks: CONFIRMED. `RetrievalScope` retrieval.py:541, `HashingEmbedder` :443, `PgvectorRetriever` :571, `format_untrusted_chunks` :702, `untrusted_block` agents.py:1226, `InMemorySessionService` reviewer_adk.py:403/447, resume keys agents.py:2057-2064, `_record_decision` :1173, `_record_merge_decision` :3382, `.automaintainer.yml` read from the base branch (change_limits.py:16-21,45). A reusable base-branch reader already exists: `_read_base_file` (agents.py, right after `_verification_state` at :2780). This supports the S effort for #3.
- #7 risk text (`test_command` protected only through `.automaintainer.yml`): CORRECTED, wording only. change_limits.py:71-74 says no default protects a custom `test_command`. `.automaintainer.yml` itself is unconditionally PROTECTED (:127, checked first in `denied_by` :287-293). The entry point a custom command runs is denied only if the repo adds it under `change_limits.deny`.
- Hermes memory claims (2,200/1,375 chars, snapshot frozen per session, `write_approval` default false = "write freely", background review writes memory, FTS5 search returning raw messages with no LLM): CONFIRMED (memory page). The report's "README contradicts this, UNVERIFIED" can stay as is; the docs page supports "raw messages".
- Curator (stale 14 d, archive 30 d, consolidation OFF by default, 5 MB JSONL ledger, rollback, `created_by` "policy flag"): CONFIRMED, including the 30/90-day contradiction inside the page.
- `memory.nudge_interval: 10`, `skills.creation_nudge_interval: 15`: CONFIRMED (cli-config.yaml.example).
- "Hermes approval gates that file/terminal tools can bypass": UNCHECKED.
- "RAG index keeps one commit, deletes older rows": CONFIRMED in substance (rag_tasks.py docstring lines 3-22: it writes new rows, then deletes the old commit's rows).
- Eval claims: CONFIRMED. `world.py:27` `build_world`; `run.py:77` `--repeats`; metrics `resolved_rate`/`fix_iterations`/`cost_usd`/`merged_without_help_rate` at metrics.py:64-92; exactly 2 `injected_instruction` Reviewer cases; EVALS.md:16-19 (no live baseline) and :378-389 (power limit). `compare.py:40-41` reads a top-level `tasks` key, which only the Implementer harness writes (`evals/run.py:186`); e2e reports use `runs` (`e2e/report.py:16-21`). So "compare is Implementer-only" is CONFIRMED.
- Effort estimates: plausible. #4 at M–L is fair, given that PR events are fully ignored today.

### gaps-autonomy
- #1 PARTIAL: CONFIRMED with a nuance. Verification is stored at :3018 and shown to the Maintainer at :3609. The Implementer prompt (:3055-3072) has no raw test output. Test results reach it only indirectly, through whatever the Maintainer's review quotes.
- #2: CONFIRMED (`agents.py:3083-3094`, `INVALID_GENERATED_CODE`). SWE-agent `max_requeries: int = 3` ("requery the model after an error") is CONFIRMED.
- #3 and #4: CONFIRMED. Beat has only cleanup, sync and the webhook sweep (celery_app.py:161-177). `get_check_runs` is used only in the pre-merge CI check (agents.py:3321).
- #5: CORRECTED, attribution only. The "one single, highly innovative feature" prompt is the **Visionary/Brainstormer** node (agents.py:2344-2347), not the Architect.
- #6: Agentless 32.00% / $0.70 is CONFIRMED (abstract). "40 candidates" and "42.0% oracle" are UNCHECKED: they are not in the abstract.
- #8: CONFIRMED. `extract_target_file` at :338; `build_graph` at :3912; `MAX_REVIEW_DIFF_CHARS = 20000` at :3250; `_review_diff_incomplete` at :3295; `find_violations` at change_limits.py:322 takes a `Sequence`.
- #9: iteration cap CONFIRMED at agents.py:3837-3847. Upgrade "no token/dollar cap" from UNVERIFIED to CONFIRMED (see the cross-cutting table).
- #10: Hermes `checks` receipts (`exit_code`, `passed` null for complex shell, `current`) are CONFIRMED (delegation.md). `_specialists` read-only and one-member: CONFIRMED (`_specialists/__init__.py:1-16`).
- #11: heartbeat and reaper CONFIRMED (`cleanup_stale_runs` tasks.py:582; heartbeat thread :376-383).
- #7: "Test files are not denied" CONFIRMED (change_limits.py:65-66).

### gaps-interfaces-local
- #1: CONFIRMED. `llm_provider: Literal["groq"]` is at config.py:288 (cited 289, off by one). Groq-key validation is at :470. `ChatGroq` is built at agents.py:1514-1522. The ADK Reviewer turns a prefix-free name into `groq/...` (reviewer_adk.py:236-237) and passes no `api_base`. With an injected `llm`, calls take the plain completion path (agents.py:1480-1490). `usage_events` provider is hard-coded `"groq"` (tasks.py:190). Default 30 RPM / 6000 TPM: CONFIRMED (rate_limiter.py:229-231).
- #2: CONFIRMED. `ModelRouting` at config.py:161-184; the fallback is a Groq model (agents.py:1514-1515).
- #3: CONFIRMED. backend/pyproject.toml has no `[project.scripts]`. `NullEmitter` "silent CLI mode" (events.py:147); `StreamingEmitter` (:160); README SDK section ~166-182.
- #5: `CompositeEmitter` with `child_timeout=10.0` CONFIRMED (events.py:299-308).
- #6: CORRECTED. README.md:115-117 names the Supabase CLI **or** `DATABASE_URL=... scripts/db-migrate up`, so it is not "only the Supabase CLI". `tasks.py:98-101` requiring `SUPABASE_URL`: CONFIRMED.
- #7: recall@5 = 0.79 CONFIRMED (docs/RAG.md:341,349). README:291 "local semantic embedder" CONFIRMED.
- #8: CONFIRMED and wider than stated. Beyond github_app.py:59/571/631, the httpx clients at :254 and :795 also use `GITHUB_API_URL`. The sandbox path is `automaintainer/runners/docker_sandbox.py` (`DEFAULT_NETWORK = "none"` at :56, flag at :273).
- #9: Hermes approvals deny by default with a 300 s timeout: CONFIRMED (security page).
- LiteLLM and Ollama doc claims: UNCHECKED in this pass.

### gaps-safe-autonomy
- #1: CONFIRMED (see the cross-cutting table). Hermes cron and unattended modes refuse `gh pr merge` and `git push` to main/master: CONFIRMED.
- #2: CONFIRMED. MCP `spend_limit` "still asks" under YOLO: CONFIRMED. Hermes `max_turns` default unlimited: CONFIRMED (cli-config.yaml.example).
- #3: CONFIRMED. `/stop` main.py:1302 calls `cancel_run_task` (:1346); env check at webhook_processor.py:175. `orchestrator_enabled: false` as a global kill switch for delegation: CONFIRMED.
- #4: CONFIRMED. `PROTECTED` at :127; `denied_by` :287-293; closing only agent-opened issues at agents.py:2642-2645. `HARDLINE_PATTERNS` "the floor below `--yolo`", no override flag: CONFIRMED.
- #5: CONFIRMED (merge_policy.py:38-66; 422 path in main.py ~1245).
- #7: the report's UNVERIFIED item, whether Hermes scans memory writes, is resolved as CONFIRMED. The memory page says entries "are scanned for injection and exfiltration patterns" and that invisible Unicode is blocked. The security page (first 100k characters) does not mention it.
- "Hermes skips checks inside containers": CONFIRMED ("the container itself is the security boundary"; only deny rules apply).
- `e2e/runner.py` pins `merge_policy="human"`: CONFIRMED (:80).
- Report 07's VERIFICATION.md:342-351 and RLS coverage: UNCHECKED.

### Summary
No claim was REFUTED. The corrections are minor:
- autonomy #5 is the Visionary node, not the Architect;
- config.py:289 should be 288;
- README:117 also documents a non-CLI migration script;
- the memory #7 wording about `test_command`.

Two items rated UNVERIFIED in the reports are now CONFIRMED: the missing cost cap and Hermes memory-write scanning. Still unchecked: the Agentless 40-candidate and 42% oracle figures, the LiteLLM/Ollama tool-calling details, `fallback_providers`, and the Hermes "file/terminal tools bypass the approval gate" claim. All effort estimates look plausible. The one that may be underestimated is autonomy #3 at M, because it needs new webhook handling, dedup or backoff, and a schema change.

### Sources
- https://hermesagent.com/docs/user-guide/features/memory
- https://hermesagent.com/docs/user-guide/features/curator
- https://hermesagent.com/docs/user-guide/security (characters 0-100000)
- https://raw.githubusercontent.com/NousResearch/hermes-agent/main/cli-config.yaml.example (characters 0-100000)
- https://raw.githubusercontent.com/NousResearch/hermes-agent/main/apps/docs/content/en/user-guide/features/delegation.md
- https://swe-agent.com/latest/reference/agent_config/
- https://arxiv.org/abs/2407.01489
- Repo files (/Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/):
  - backend/automaintainer/_runtime/agents.py
  - backend/automaintainer/_runtime/change_limits.py
  - backend/automaintainer/_runtime/merge_policy.py
  - backend/automaintainer/_runtime/trust.py
  - backend/automaintainer/_runtime/retrieval.py
  - backend/automaintainer/_runtime/events.py
  - backend/automaintainer/_runtime/github_app.py
  - backend/automaintainer/_runtime/rate_limiter.py
  - backend/automaintainer/_specialists/__init__.py
  - backend/automaintainer/_specialists/reviewer_adk.py
  - backend/automaintainer/runners/docker_sandbox.py
  - backend/automaintainer/config.py
  - backend/automaintainer/engine.py
  - backend/webhook_processor.py
  - backend/celery_app.py
  - backend/tasks.py
  - backend/main.py
  - backend/rag_tasks.py
  - backend/observability.py
  - backend/pyproject.toml
  - backend/evals/compare.py
  - backend/evals/run.py
  - backend/evals/e2e/world.py
  - backend/evals/e2e/run.py
  - backend/evals/e2e/runner.py
  - backend/evals/e2e/metrics.py
  - backend/evals/e2e/report.py
  - supabase_schema.sql
  - supabase/migrations/
  - README.md
  - docs/EVALS.md
  - docs/RAG.md
