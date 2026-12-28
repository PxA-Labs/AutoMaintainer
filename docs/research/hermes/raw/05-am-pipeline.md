## AutoMaintainer agent pipeline map (read-only; all paths are relative to `backend/automaintainer/`)

### 1. The graph: five nodes in a fixed order
- Built by `build_graph()` in `_runtime/agents.py:3912-3950`, with node ids from `GRAPH_NODE_NAMES` (`agents.py:3909`). The entry point is `architect` (`:3942`). The edges are `architect -> brainstormer -> pm` (`:3943-3944`), a conditional edge after `pm` (`should_implement`, `:3945`, `:2673`), `implementer -> maintainer` (`:3946`), and a conditional edge after `maintainer` (`should_iterate`, `:3947`, `:3835`).
- `should_implement` goes to `implementer` only if the PM's JSON verdict is approve. Otherwise the run ends (`:2673-2674`).
- `should_iterate` ends the run on approval. It also ends it when `iteration >= max_iterations`, which is the engine config value or a hard-coded 3 when no engine is active. In every other case it loops back to `implementer` (`:3835-3846`). The counter goes up only on a reject (`:3816-3817`).
- Each node is wrapped by `_stoppable` (`:3868`), so a cancel request is checked before every node starts.
- Display names (ARCHITECTURE.md:208-235): Architect, Visionary (brainstormer), Reviewer/PM, Implementer, Maintainer.

What each node does:
- **architect** (`agents.py:1710`). In targeted mode, the target issue becomes the directive. In autonomous mode, the node reads the file tree and README, syncs the clone, indexes it with GitNexus, and builds a tree-sitter AST map (`_runtime/ast_indexer.py`). It then asks the LLM for a "strict 2-sentence directive" with `file:line` ranges (`:1964-1976`). It emits a `PlanCheckpointEvent` (`:1980ff`). `extract_target_file` (`:338`) has to find exactly one target path, or the run aborts.
- **brainstormer** (`:2281`). In autonomous mode it asks for "one single, highly innovative feature" (`:2341-2352`) and opens a GitHub issue with a hidden run marker. In targeted mode it reuses the target issue. It is also the resume point after a redelivery.
- **pm** (`:2560`). It makes a structured approve/reject decision (`:2601-2626`), optionally with RAG chunks added (`retrieved_context`, `:2527`). It comments on the issue, and closes the issue only if the agent opened it (`:2640-2645`).
- **implementer** (`:2943`). It rewrites **one whole file** (`:3051-3072`). Before committing, it checks the output (`normalize_generated_code` `:566`, `validate_generated_code` `:890`) and the change limits. It then commits to a run branch, opens or reuses the PR, and runs verification (`_verify_and_report`, `:2687`, called at `:3008`).
- **maintainer** (`:3537`). It reviews the diff (at most 20,000 characters, `MAX_REVIEW_DIFF_CHARS` `:3250`), the full changed file and the verification result (`:3600-3609`). After that come the trust gate and the merge policy (≈`:3690-3815`).

### 2. State (`AgentState`, `agents.py:1252-1283`)
`repo_name, repository_id, target_issue, trigger, architect_directive, idea, pm_decision, code, review, issue_number, pr_number, branch_name, target_file_path, iteration, merge_status, verification, change_limit_violations, log_messages` (the last one is `Annotated[list, operator.add]`).
- `pm_decision` and `review` hold validated JSON strings (`:2629`, `:3651`).
- Durable per-run state lives in `runs.checkpoint` (JSONB), written by `_load_checkpoint` / `_save_checkpoint` (`:2082`, `:2103`). The resumable keys are in `_RESUMABLE_STATE_KEYS` (`:2055-2062`).

### 3. Tools available to each node
- Every LLM call from a node goes through `_llm_or_abort` -> `run_llm_with_tools` (`:1624`, `:1474`). That function starts the **GitNexus MCP server** over stdio (`gitnexus mcp`), loads its tools with `load_mcp_tools`, and runs a LangGraph `create_react_agent` (`:1494-1529`). So **all five nodes get the same GitNexus tool set**, and no node has its own tools. I did not enumerate the exact GitNexus tool names; they come from the external server (UNVERIFIED in this repo).
- If the tool path fails, the call falls back to a plain completion (`run_llm`, `:1594-1600`). If that also fails, the node raises `PipelineAbortError("LLM_EXECUTION_FAILED")` (`:1631-1636`).
- With an injected engine `llm`, the tool path is skipped and a plain completion is used (`:1484-1490`).
- Side effects on GitHub (issues, commits, PRs, merges) are plain Python in the nodes. The model never calls them as tools.
- The ADK Reviewer has its own **read-only** tools: `get_diff`, `read_file`, `search_code`, `get_verification_log` (`_specialists/tools.py:104-269`). They run over a shallow checkout, with path confinement and capped output.

### 4. Prompts
- Prompts are inline string constants in each node (Architect `:1964`, Visionary `:2341`, PM `:2601`, Implementer `:3051`, Maintainer `:3611`). There are no prompt files or templates.
- Shared pieces: `PM_DECISION_INSTRUCTIONS` / `MAINTAINER_DECISION_INSTRUCTIONS` (`:960-970`), `DECISION_RETRY_MESSAGE` (`:971`), `UNTRUSTED_DATA_NOTICE` and `untrusted_block()` (`:1214-1234`), and `MAINTAINER_VERIFICATION_INSTRUCTIONS` (`:3483`). All repository, issue and model-derived text is wrapped in `<untrusted-data>`, and spoofed closing tags are escaped.

### 5. Retry and self-correction
- **Decision parsing.** The PM and Maintainer must return pydantic models: `AgentDecision` (`:989`) and `MaintainerDecision` (`:1034`). Duplicate JSON keys are rejected (`:1053`), as is an approval that lists blockers or requested changes. `_llm_decision` (`:1143-1170`) allows one corrective retry, then fails closed to a reject.
- **The self-correction loop.** A Maintainer reject puts its JSON (reasons, blocking_issues, requested_changes) into `state["review"]`. The next Implementer pass gets it as "Maintainer feedback" (`:3059-3069`) and rewrites the file on the PR branch. Test results reach the Maintainer, which is told not to approve failing tests without justification (`:3483-3494`). This is up to 3 Implementer passes in total.
- **Implementer output.** Invalid output (refusal, truncation, broken syntax, a big shrink) **aborts the run** with `INVALID_GENERATED_CODE` (`:3086-3091`). It is not retried.
- **Infrastructure retries.**
  - `RateLimitManager.execute_with_retry` rotates keys and retries 429s (`_runtime/rate_limiter.py:361`).
  - The Celery task retries on transient errors and on a busy repository lock (ARCHITECTURE.md:171-188). Re-runs are idempotent: issue marker, deterministic branch, PR found by branch, commit and merge skipped if already done (ARCHITECTURE.md:468-487).

### 6. Reviewer backends
**Correction to the brief:** the default Reviewer does **not** use LiteLLM.
- **`langgraph` (default).** The Maintainer calls `_llm_decision` through `ChatGroq` (langchain-groq) on the ReAct/GitNexus path (`agents.py:1510-1522`, `:3642-3647`).
- **`adk`.** Selected with `reviewer_backend` / `REVIEWER_BACKEND` (`_specialists/__init__.py:27-42`; switch at `agents.py:3631-3641`). It runs `reviewer_adk.review_pull_request` (`_specialists/reviewer_adk.py:673`), which builds a Google ADK `LlmAgent` (`:400-453`). Its model is `LiteLlm`, with the name prefixed `groq/` unless it already has a provider prefix (`:228-238`).
  - It uses a fresh `InMemorySessionService` for each review (`:447`).
  - Its budget (`ReviewBudget`, `:93-111`) is 8 tool calls, 11 model calls, 60k tokens and 180 s. It fails closed with `SPECIALIST_REVIEW_FAILED`.
  - Both backends return the same `MaintainerDecision`. Everything after the decision is shared.

### 7. Model selection
- **Without an engine:** `llama-3.3-70b-versatile` everywhere, plus a `llama-3.1-8b-instant` fallback through `with_fallbacks` on the tool path (`agents.py:1512-1526`). The plain-completion fallback uses the 70B model only.
- **With an engine:** `ModelRouting` (`config.py:161-184`) sets a model per role (architect, brainstormer, pm, implementer, maintainer, inline_assist), plus an optional fallback. The node's phase maps to a role through `_ROLE_OF_PHASE` and `_routed_model` (`agents.py:1351-1366`).
- **Caveat:** telemetry records the primary model name even when the 8B fallback answered (ARCHITECTURE.md:425-435; `agents.py:1567-1573`). Groq keys rotate across `GROQ_API_KEY`, `_1` to `_19` (`rate_limiter.py:253`). Inconsistency: `agents.get_all_groq_keys` reads only `_1` to `_9` (`agents.py:1237-1249`), and the backend only uses it in tests (`test_engine.py:140`, `test_agents_unit.py:168`).

### 8. How a run ends
- **PM reject:** the run ends, and an agent-opened issue is closed.
- **Abort** (`PipelineAbortError`; codes include `NO_TARGET_FILE`, `TARGET_FILE_TOO_LARGE`, `PROTECTED_PATH`, `INVALID_GENERATED_CODE`, `MERGE_FAILED`): the run is `failed` (ARCHITECTURE.md:452-466).
- **Maintainer reject at the iteration cap:** the graph ends with the PR left open, unmerged.
- **Maintainer approve:** the effective merge policy is the stricter of the deployment ceiling and the repository setting, and is `human` if it cannot be read (`merge_policy.py`; `agents.py:3261`, ≈`:3693`).
  - **`human` (the default):** the PR is held as `awaiting_human_review` and a review is requested.
  - **`ci`:** merges only if the verification commit status and all other checks pass (`_ci_checks_passed`, `:3307`).
  - **`auto`:** merges on the approval alone.
  - **Gates for `ci` and `auto`:** the review comment was posted, the diff was complete, the change is within change limits, and the trigger is trusted (`trust.py`; `:3462`, ≈`:3726-3750`).
  - The merge pins the reviewed head SHA (`_merge_pr`, `:3361`). Every decision is audited in `merge_decisions` (`_record_merge_decision` `:3382`, `merge_audit.py`).
- The `runs.status` value `awaiting_review` exists, but no code sets it (ARCHITECTURE.md:152-158).

### 9. What already resembles memory, planning or skills
- **Planning:** the Architect directive is a 2-sentence plan with `file:line` targets, emitted as `PlanCheckpointEvent` (`events.py:65-71`). It is a single shot: no task decomposition, no plan revision, and only one target file per run.
- **Short-term or episodic memory:** `runs.checkpoint` and the Maintainer review passed back to the Implementer. Both are **per-run only**; nothing carries lessons across runs.
- **Retrieval as code memory:** `code_chunks` pgvector RAG with a `HashingEmbedder`, which is lexical and offline (`retrieval.py`; ARCHITECTURE.md:742-793). It is off by default, and only the PM and ADK `search_code` use it.
- **Structural knowledge:** the GitNexus code graph via MCP and the tree-sitter AST map (`ast_indexer.py`).
- **Skill-like modules:** the `_specialists/` package (a typed request, read-only tools, budgets, fail-closed) is the nearest thing to a pluggable skill. The ADK Reviewer is the only one today (`_specialists/__init__.py:1-16`; docs/design/adk-specialist-agents.md).
- **Not found:**
  - No persistent agent memory store or user/repository profile.
  - No skill library or procedural memory created from successful runs.
  - No reflection step beyond the Maintainer's feedback.
  - No multi-file edits and no tool-calling Implementer. The Implementer's only tools are GitNexus reads; it outputs a whole file.
- **Evaluation:** `backend/evals/` has Implementer evals (30 tasks) and end-to-end evals (24 tasks plus a 27-case Reviewer set) with offline replay (ARCHITECTURE.md:1091-1109). There is no top-level `evals/` directory. I did not open `backend/evals/` itself.

### 10. Notes for the "more autonomous than Hermes" goal (based only on the code above)
- **Hard safety invariants to keep:**
  - The trust gate, the merge-policy ceiling (`human` by default), the change-limit denylist checked before commit, `<untrusted-data>` wrapping, fail-closed JSON verdicts, and specialists that can only read.
  - Any new memory or skills loop would put model-written text into later prompts. That text should be wrapped as untrusted too.
- **Main structural limits on autonomy:**
  - The fixed five-node graph and edges (pinned by `backend/test_build_graph.py`).
  - One file per run, rewritten whole.
  - Invalid code output aborts the run instead of looping back.
  - Nothing is learned across runs.
- I did not do any web research on Hermes Agent for this mapping. Any comparison with it is UNVERIFIED here.

## Sources
- ARCHITECTURE.md (lines 129-466, 468-793, 1091-1109)
- backend/automaintainer/_runtime/agents.py
- backend/automaintainer/_runtime/rate_limiter.py
- backend/automaintainer/_runtime/events.py
- backend/automaintainer/config.py
- backend/automaintainer/_specialists/__init__.py
- backend/automaintainer/_specialists/reviewer_adk.py
- backend/automaintainer/_specialists/tools.py
- docs/design/adk-specialist-agents.md (exists; not read)
