## Completeness critique of the Hermes-style autonomy roadmap

**Scope.** This was a read-only check. I re-checked a handful of eval and runtime facts in the repo; the lines I read are cited below. I opened no external URLs, so every external claim here is as the roadmap relays it. Each finding gives its severity, then one follow-up that would resolve it.

### A. Aspects no lane covers

1. **Acting on human review of the agent's own PRs.** MAJOR. A Hermes-like maintainer should revise its PR when a human asks for changes. The roadmap only learns preferences from reviews (item 19) and offers ChatOps commands (item 33). It has no "address review comments on PR #N" loop. `pull_request.*` events are ignored (`backend/webhook_processor.py:7-21`). This is probably the most-used autonomy capability that is missing.
   *Follow-up:* scope one item: "revise an agent-owned PR from review comments by write-level reviewers". Gate it with `check_actors`, wrap the comments as untrusted, end it held at L2, and measure it with a new e2e task class.

2. **Base-branch drift and merge conflicts.** MAJOR for L3/L4 and for item 28. A grep for `rebase|mergeable|merge conflict` in `backend/automaintainer/_runtime/*.py` returned nothing. No item covers:
   - rebasing a held PR when its base moves;
   - re-running verification after a rebase;
   - two runs on the same repo or file at once (duplicate PRs).

   *Follow-up:* a short design note covering stale-base detection, re-verification on the new head SHA, and per-repo/file run locking. It should link to item 7 (receipts on the same SHA).

3. **Secret content in agent diffs and in logs sent to the LLM.** MAJOR. Item 5 blocks secret *paths* only. Nothing scans diff *content*, test output (item 10) or CI logs (item 21) for credentials before they are pushed or sent to the model provider.
   *Follow-up:* add a secret-content scan to the hardline item: on the diff before push, and on tool output before the prompt.

4. **Criteria for moving a repo up a level.** MAJOR. Section 4 defines L0-L4 but never says what evidence moves a repo from L2 to L3 or L4, or what demotes it (for example a bad merge or a revert from item 20).
   *Follow-up:* add promotion and demotion rules to item 15, using the per-repo merged-unchanged rate and the watchdog revert rate.

5. **Operating autonomous runs.** MINOR. `backend/observability.py` appears in the Sources list, but no item covers tracing, alerting on anomalies (spend spikes, bursts of holds), or on-call runbooks.
   *Follow-up:* fold an alerting criterion into item 8 (the ledger).

6. **Prompt and model regression gating in CI.** MINOR. Item 1 records a baseline but does not make replay evals a required CI check on prompt or model changes.
   *Follow-up:* add "replay e2e plus reviewer suite as a CI gate" to item 1's acceptance.

7. **Retention and deletion for ledgers and lessons.** MINOR. This exists only as open question 6.
   *Follow-up:* add a TTL and deletion requirement to items 8 and 16.

8. **New dependencies the agent introduces.** MINOR. Imports of new packages are not addressed, and lockfiles are denied (`change_limits.py:77-125`, per the roadmap).
   *Follow-up:* one hardline or hold rule for manifest changes.

### B. Claims stated as fact but not verified

These are all MINOR.

- **Item 13: "Ollama has no `tool_choice`."** It is stated as fact. The accuracy review marks the LiteLLM/Ollama details UNCHECKED. *Follow-up:* label it UNCHECKED, or re-open docs.ollama.com.
- **Item 6: SWE-agent `review_on_submit` "reruns the reproduction".** Item 2: OpenHands `ConfirmRisky` fails closed on UNKNOWN risk. Item 10: Aider lint/test loop. Item 8: Hermes cron execution ledger. Item 3: Hermes `IterationBudget` plus a grace call. All are relayed from reports and none was re-opened. Only some of them carry a "not re-opened" tag in the item text. *Follow-up:* tag each one consistently, or have one fetcher re-open those 5 URLs.
- **Item 20: "none documented (reports 01-04)".** This is a negative claim that rests on four reports' coverage. *Follow-up:* soften it to "not found in reports 01-04".
- **"#487" and "#480 class"** (section 6, risk review). These are bare issue numbers with no link or description. *Follow-up:* cite the issue URLs.
- **Spot-check line `agents.py:3017`.** The accuracy review puts the verification store at `:3018`. *Follow-up:* reconcile the line.
- **`config.py:289`.** The roadmap is correct: I confirmed `llm_provider: Literal["groq"]` at `backend/automaintainer/config.py:289`. The accuracy review's "288" is the error. No action needed beyond noting it.

### C. Metrics that `backend/evals/` cannot compute today

There is no top-level `evals/` (`ls evals` fails). Everything below refers to `backend/evals/`.

1. **Item 13 per-provider e2e (and item 14).** MAJOR.
   - `LiveTransport` is ChatGroq only (`backend/evals/e2e/policies.py`, LiveTransport docstring around line 154).
   - The e2e engine runs with an injected `llm`. Per the accuracy review (`agents.py:1480-1490`), that path skips provider construction and the GitNexus tool loop.
   - So e2e never exercises the provider code it is meant to measure.

   *Follow-up:* add a LiteLLM-backed transport, plus one e2e mode that does not inject `llm`.

2. **Items 16, 17, 19: the sequential-episode suite.** MAJOR. Each task builds an isolated world (`build_world`, `e2e/world.py:27`, per the accuracy review). Nothing carries state across tasks. The roadmap calls the suite "new", but its effort is not counted in any item.
   *Follow-up:* a design spike that lists the sequential fixtures and how memory persists between tasks.

3. **Outsider and trust-bypass adversarial cases (item 1, items 26 and 33).** MAJOR. Every e2e run is triggered as the maintainer: `trigger={"source": "api", "login": MAINTAINER_LOGIN, ...}` (`e2e/runner.py:136`). Every run also uses `merge_policy="human"` (`:80`). So "outsider-issue selections = 0", "refused-commenter count" and trust-gate bypass cannot be measured yet.
   *Follow-up:* make the trigger actor and the policy per-task fields in `e2e/taskset.py`.

4. **Item 8: "fake-GitHub write count equals ledger rows".** MINOR. `e2e/fakes.py` has no central write log; the only `calls` list I found is installation lookups at `:509`. *Follow-up:* add a write recorder to `FakeRepoAPI` and `FakePullRequest`.

5. **Item 9 abort rate by code, item 13 `output_rejected` and `LLM_EXECUTION_FAILED` rate, item 6 held-PR rate.** MINOR. Records carry `error_code` (`runner.py:148,168`), but `summarize_pipeline` aggregates none of these, nor a held count (`e2e/metrics.py:57-112`). *Follow-up:* extend `summarize_pipeline`.

6. **Items 1 and 25: pipeline `false_approval_rate`.** MINOR. It exists only in `summarize_reviewer` (`metrics.py:114-150`), not in pipeline runs. Item 25's "false-approval rate on the bug-fix subset" has no harness. *Follow-up:* specify that item 25 uses the reviewer harness, or add a pipeline-level oracle.

7. **Cost metrics (items 3, 22, 24).** MINOR. The default price table in `e2e/pricing.py:1-9` is unconfirmed ("Contact sales"), so `cost_usd` is an estimate unless `--prices` is passed. *Follow-up:* require a `--prices` file for the committed baseline.

8. **Item 4: zero merges by an in-flight run after a pause.** MINOR. The e2e harness has no hook to inject a pause in the middle of a node. *Follow-up:* write this as a unit or integration test, not an e2e metric.

9. **Item 23 (time from held to human action) and item 26 (agreement with maintainer choices).** MINOR. Both need production telemetry or human labels, and none are collected. *Follow-up:* name the data source and labelling protocol, or move both to "post-launch metrics".

10. **Test-weakening cases already exist and the roadmap misses them.** MINOR. The reviewer set already has `bad_floor_deleted_test` and `bad_update_in_weakened_test` (`backend/evals/e2e/reviewer/`). The roadmap counts only the 2 `injected_instruction` cases. *Follow-up:* credit these in item 1 and reuse them for item 6.

### D. Contradictions with the skeptic reviews

1. **Whole-diff accounting has no roadmap item.** MAJOR. The risk review's required order makes "whole-diff limits" step 3, before memory and self-started triggers. The roadmap mentions it only in section 6 as the unblock condition for multi-file plans. Item 28 (durable goals across runs) is in Tier E without it, yet the risk review says "a goal must not merge piecewise without a human". *Follow-up:* add a Tier A/B item that aggregates `find_violations` per run and per goal, and make item 28 depend on it.

2. **The "passed evals" gate points to the wrong item.** MINOR. L4 requires "a Maintainer model that has passed evals (item 14)", but that eval gate is in item 13; item 14 is routing and fallback. *Follow-up:* fix the reference.

3. **S7 is undefined in the risk review.** MINOR. The risk review's BLOCKER condition cites "S1-S4, S7", but no S7 appears in its table. The roadmap silently maps it to "items 2-6 and 16". *Follow-up:* ask the risk reviewer what S7 was.

4. **Lessons from `ci`/`auto` merges.** MINOR. M1 says learn only from merges or closes by a trusted human. Item 16 matches that, but its metric does not test the exclusion. *Follow-up:* add "lessons from non-human merges = 0".

### E. Missing autonomy capabilities (beyond A1)

- **Clarifying questions on underspecified issues.** MAJOR. There is no L1 action to ask a clarifying question and wait for a trusted reply before acting. An agent that works on its own needs this.
  *Follow-up:* fold it into item 33 or item 28 as a "waiting for writer reply" goal state.
- **Self-correction after a failed run (re-plan or a different target file).** MINOR. `extract_target_file` fixes one file per run (`agents.py:338`). Item 9 only retries invalid output.
  *Follow-up:* scope a bounded "re-plan once on verification failure" variant of item 10.
- **Closing or abandoning stale agent PRs.** MINOR. There is no item for cleaning up the agent's own held PRs that nobody acts on.
  *Follow-up:* add it to item 23 (digest).

### Sources
- /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/backend/evals/e2e/metrics.py (57-112, 114-154)
- /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/backend/evals/e2e/runner.py (39, 80-81, 96-157, 168, 276-283)
- /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/backend/evals/e2e/policies.py (module docstring; LiveTransport around 154)
- /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/backend/evals/e2e/pricing.py (1-25)
- /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/backend/evals/e2e/fakes.py (class and def list; 509)
- /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/backend/evals/e2e/reviewer/ (directory listing)
- /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/backend/evals/e2e/tasks/ (24 entries)
- /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/backend/automaintainer/config.py (289, 470)
- /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/backend/automaintainer/_runtime/ (grep for rebase/mergeable: no hits)
- /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/backend/observability.py
- /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/scripts/ (compose-smoke.sh and db-migrate exist)
- The roadmap, the accuracy review and the risk review, as provided in the task
