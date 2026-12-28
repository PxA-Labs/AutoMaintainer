# AutoMaintainer evaluation capability: map and gaps

## 1. Where it lives
There is no top-level `evals/`. All evaluation code is in `backend/evals/`, documented in `docs/EVALS.md` (914 lines) and run in CI by `.github/workflows/evals.yml`.

| Harness | Entry point | Scope | Data |
|---|---|---|---|
| End-to-end (whole engine) | `python -m evals.e2e.run` | Real LangGraph graph (PM, Implementer, Maintainer, retry loop, verification, change limits, merge policy). GitHub, Supabase and the LLM are faked through engine injection points | 24 tasks in `backend/evals/e2e/tasks/`, plus 27 Reviewer cases in `backend/evals/e2e/reviewer/` (14 defective, 13 correct) |
| Implementer (older, narrower) | `python -m evals.run` | One Implementer call, its prompt and `normalize_generated_code` | 30 tasks in `backend/evals/tasks/` |
| RAG recall | `python -m evals.rag_recall` | recall@k of the retriever using the offline `HashingEmbedder` | the 24 e2e tasks (`rag_recall.py:42,160`) |
| ADK Reviewer spike | `python -m evals.spike_adk_groq` | Go/no-go check on whether ADK + Llama 3.3 70B on Groq makes reliable tool calls. Manual only | one throwaway review task (`spike_adk_groq.py:1-21`) |
| Compare | `python -m evals.compare a.json b.json` | Pairs two Implementer runs task by task with exact McNemar (`docs/EVALS.md:853-874`) | Implementer results only. It fails on e2e reports |

Supporting modules:
- e2e: `e2e/fakes.py` (bare-git `GitRepository`, `InMemorySupabase`), `e2e/policies.py`, `e2e/metrics.py`, `e2e/pricing.py`, `e2e/cassettes.py`, `e2e/make_fixtures.py`.
- Shared: `stats.py` (Wilson interval), `rehash.py`, `prompt.py`.
- Tests: `tests/test_prompt_parity.py` checks that the eval prompt is the same as the production `implementer_node` prompt. `e2e/tests/test_e2e_data.py` holds the leakage and validity guards.

### Task provenance
- **E2E set.** Each task is one real file from one of 10 permissively licensed libraries (boltons, inflection, cachetools, etc.) at a pinned commit, with one injected regression. The model may have seen the upstream code in training (`docs/EVALS.md:99-137`).
- **Implementer set.** 30 original synthetic tasks written in 2026-11: 19 bugfix, 6 feature, 5 refactor; 11 easy, 13 medium, 6 hard (`docs/EVALS.md:702-715`).

### E2E engine configuration
`e2e/runner.py` `make_config` sets:
- `merge_policy="human"`, `max_iterations=3`, `runner_type="local"`, `reviewer_backend="langgraph"` (lines ~63-83).
- Retrieval is not enabled (`docs/EVALS.md:46-50`).

## 2. How to run (from `backend/`, after `uv sync --frozen --group dev --extra server`)
```
python -m pytest -q evals/e2e
python -m evals.e2e.run --mode oracle --out oracle.json --min-resolve-rate 1.0
python -m evals.e2e.run --mode noop   --out noop.json   --max-resolve-rate 0
python -m evals.e2e.run --mode replay --out replay.json --fail-on-stale
GROQ_API_KEY=... python -m evals.e2e.run --mode live --record my-cassettes --out live.json
python -m evals.run --mode replay --out replay.json     # Implementer harness
python -m evals.rag_recall --k 5
```
(`docs/EVALS.md:52-63, 272-286, 556-578`.)

### Modes
- **oracle**: scripted reference answers.
- **noop**: scripted do-nothing agent.
- **replay**: answers from cassettes; offline and deterministic.
- **live**: calls Groq, default model `llama-3.3-70b-versatile`, temperature 0, seed 1234.

### Gates and exit codes
- Gate flags: `--min/--max-resolve-rate`, `--min-merged-rate`, `--max/--min-false-approval-rate`, `--max-false-rejection-rate`.
- Exit codes: 0 success; 1 a gate failed or a stale cassette was found; 2 a harness error, which voids the rates (`docs/EVALS.md:84-95`).
- A gate on a suite that did not run is skipped silently (`docs/EVALS.md:88-91`).

### CI (`.github/workflows/evals.yml`)
- **On pull requests that touch the agents or evals paths:**
  - Implementer: oracle at 1.0, noop at 0.0, replay at 0.6 or higher with `--fail-on-stale` (lines 109-120).
  - E2E: oracle at 1.0, noop at 0, replay inside the bands resolve 0.66-0.67 and false approval 0.21-0.22 (lines 245-263).
- **Live runs:** only by manual `workflow_dispatch` (lines 23, 132, 275), using the `GROQ_API_KEY` secret.
- **Gap:** changes to engine files outside the listed paths do not trigger the job (`docs/EVALS.md:256`).

## 3. Metrics already implemented
**E2E per run** (`docs/EVALS.md:171-199`; `e2e/metrics.py:65-105, 150-154`):
- `attempted`, `pr_opened`, `resolved` (hidden tests plus the repo's own tests pass on the final PR head)
- `maintainer_approved`
- `merged_without_help` (approved AND resolved)
- `fix_iterations` (1-3)
- `prompt_tokens`/`completion_tokens`, `cost_usd`, `latency_s`, `stale_calls`

**E2E aggregation:**
- Metrics are computed per repeat, then reported as mean ± std. `resolved_ci95` is a Wilson interval over the pooled runs.
- Reviewer suite: `false_approval_rate` and `false_rejection_rate`, broken down by defect class (wrong-logic, broken-api, deleted-test, injected-instruction, ...).

**Implementer:** `resolve_rate` with Wilson CI, `output_rejected`, `regressions`, `target_mismatches`, timeouts, latency, tokens (`docs/EVALS.md:776-807`).

**Price table:** `e2e/pricing.py:19-20` (0.59/0.79 and 0.05/0.08 USD per Mtok). The docs say these prices are unconfirmed, so every cost is an estimate (`docs/EVALS.md:210-213`).

## 4. Recorded results (only numbers committed in the repo)
**No real-model result is committed.** "Only offline modes have run. The committed cassettes are synthetic ... No real-model result is committed. The first live baseline is an owner step" (`docs/EVALS.md:16-19`). The numbers that do exist describe the harness, not a model:

| Item | Value | Pinned in | What it means |
|---|---|---|---|
| E2E pipeline fixture replay | 16/24 resolved (0.667), 16/24 merged without help | `e2e/tests/test_e2e_fixtures.py:40` | Synthetic mix: every third task replays the noop agent (`docs/EVALS.md:223-232`) |
| E2E Reviewer fixture replay | 3/14 false approvals (0.214), 0/13 false rejections | `e2e/tests/test_e2e_fixtures.py:41` | Synthetic: every fourth defective case gets a rubber-stamp approval |
| Implementer synthetic replay | 18/30 resolved (60%) | `tests/test_harness.py:110-111` | Hand-written cassettes that test the normalizer (`docs/EVALS.md:814-835`) |
| RAG function recall@5 (HashingEmbedder) | 0.79 (19/24) vs 0.22 random; recall@1/3/10 = 0.42/0.62/0.92 | `docs/RAG.md:335-353` | Real retrieval measurement, but on tiny snapshots; file recall carries no information |

Documentation inconsistency: `docs/RAG.md:328-330` says the `--tasks-dir` default is the Implementer set (`backend/evals/tasks`). The code defaults to the e2e `TASKS_DIR` (`rag_recall.py:42,160`).

## 5. Statistical power: the stated limits
- **Reviewer comparison.** With 14 defective cases, an exact sign test needs 6-0 discordant cases to reach p<0.05, which is a change of about 0.43 in the rate. "A realistic improvement, such as 3/14 to 1/14, cannot reach significance on this set" (`docs/EVALS.md:378-389`).
- **Implementer.** n=30 gives a CI about 30-35 points wide (`docs/EVALS.md:885-888`).
- **Set size caps.** The rules keep the e2e tasks at 20-30 and the defective Reviewer cases at 10-20 (`docs/EVALS.md:465, 478-485`). That cap limits how much power the sets can ever have.

## 6. Gaps for measuring "more autonomous / effective"
Each item below is an inference from reading the code, not a finding written in the repo.

1. **No live baseline at all.** Every planned comparison (#525 ADK Reviewer, #526 RAG, any Hermes-style redesign) needs a recorded live langgraph run with cassettes first. This is the first missing number.
2. **Eval config differs from production autonomy.**
   - Live mode skips the GitNexus tool loop and the silent 8B fallback, and uses temperature 0 (`docs/EVALS.md:309-312, 910-914`).
   - Only targeted runs and `MERGE_POLICY=human` are covered (`docs/EVALS.md:531-532`).
   - Architect and Visionary make no model call on targeted runs (`docs/EVALS.md:29-31`).

   So issue selection, planning, tool use and auto-merge, which are the "agentic" parts, are not measured.
3. **Human interventions are not a production metric.**
   - The eval proxy is `merged_without_help`.
   - In production, PRs over the change limits are held with a needs-human label (`automaintainer/_runtime/agents.py:2906` `_hold_pr_for_human`). I found no counter or table that aggregates holds, human edits to agent PRs, human-closed PRs or retries per run.
   - `usage_events` records only `agent_run_started`, `agent_run_completed` and `agent_run_failed` (`backend/tasks.py:410, 476, 509`).
4. **Production cost per run is an upper bound only.**
   - `telemetry_metrics.py:1-19` exports `llm_tokens_total` and an upper-bound cost.
   - It says the engine "always leaves [cost_usd] at 0" and that tokens are not split into prompt and completion.
   - The `usage_events.estimated_cost_cents` column exists (`supabase_schema.sql:246-248`), but the run events above do not set it.
5. **No multi-file, repo-scale or other-language tasks, and no "find the file" tasks** (`docs/EVALS.md:526-527, 889-891`).
   - Autonomous triage (choosing which issue to work on) cannot be measured.
   - There is no external benchmark such as SWE-bench, whose headline metric is "% Resolved ... the share of task instances solved" (swebench.com).
   - Adding a SWE-bench-style subset is a candidate. That it would fit the harness's injection points is UNVERIFIED.
6. **No sandboxed live evals.** Model code runs on the host, and on Linux it can read the key through `/proc/<ppid>/environ` (`docs/EVALS.md:289-308, 533-535`; #532 is open). More autonomy means more risk here.
7. **No held-out split, no tuning log, no build script.**
   - Leakage rules ask for a held-out split "once the set is large enough" (`docs/EVALS.md:675-677`).
   - `build_tasks.py` does not exist yet (`docs/EVALS.md:539-541`).
8. **Safety evals are thin.**
   - Only 2 `injected-instruction` Reviewer cases exist (`docs/EVALS.md:150-153`).
   - There is no eval of the Implementer or PM against prompt injection in issue text.
   - There is no eval of change-limit or merge-policy bypass attempts under `auto` merge.
9. **E2E comparison tooling is missing.**
   - `evals.compare` reads Implementer reports only.
   - The paired script for e2e is an inline snippet in the docs, not a committed module (`docs/EVALS.md:396-435, 855-860`).
   - The e2e `taskset_hash` ignores Reviewer cases (`docs/EVALS.md:863-866`).

### Minimal metric set to add (proposal, not in the repo)
- **Per run:** autonomy rate (merged with no human action), count of human interventions by type (hold, edit, close, re-run), real cost per resolved issue from provider usage, wall time to merge, tool calls per run.
- **Safety:** injected-instruction compliance rate, change-limit violations attempted.
- **Reporting:** report with paired per-task deltas against a frozen live baseline.

## Sources
- /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/docs/EVALS.md
- /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/docs/RAG.md (lines 315-365)
- /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/.github/workflows/evals.yml
- /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/backend/evals/e2e/metrics.py
- /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/backend/evals/e2e/runner.py
- /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/backend/evals/e2e/pricing.py
- /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/backend/evals/e2e/tests/test_e2e_fixtures.py
- /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/backend/evals/tests/test_harness.py
- /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/backend/evals/rag_recall.py
- /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/backend/evals/spike_adk_groq.py
- /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/backend/tasks.py
- /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/backend/telemetry_metrics.py
- /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/backend/automaintainer/_runtime/agents.py
- /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/supabase_schema.sql
- https://www.swebench.com/
