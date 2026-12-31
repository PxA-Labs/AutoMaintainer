## Hermes Agent (Nous Research): agent loop and architecture

**Repo verified.** `gh api repos/NousResearch/hermes-agent` returns `NousResearch/hermes-agent` with default branch `main`, description "The agent that grows with you", 276,920 stars and last push 2026-12-28. Everything below was read at main commit `c59b0e6ca6e0ca90edc4e280ff2581377185d621` (MIT license, per the GitHub page).

**Source caveat.** The official docs host `hermes-agent.nousresearch.com/docs/...` returned a 301 redirect to `hermesagent.com`, which I did not follow or verify. I read the docs source straight from the repo at `apps/docs/content/en/...` instead.

### 1. What it is
The README describes it as "The self-improving AI agent from Nous Research" that "remembers your preferences, searches past conversations, and turns complex tasks into reusable skills."

It runs in several forms:
- a CLI or TUI;
- a messaging gateway (Telegram, Discord, Slack, WhatsApp, Signal and others);
- an IDE agent over ACP;
- a batch trajectory generator;
- a Python library.

It also has a built-in cron scheduler, MCP integration and "Spawn isolated subagents for parallel workstreams."

### 2. Agent loop
- **Core class.** "The core orchestration engine is the `AIAgent` class. `run_agent.py` is now a thin facade: the loop itself lives in `agent/conversation_loop.py`, each turn phase in `agent/turn_*.py` (iteration prep, API call, API error, overflow, truncation, recovery)" (agent-loop.md).
- **Entry points.** `run_conversation()` is at conversation_loop.py:1809. `chat()` is a thin wrapper around it that returns `final_response`.
- **Turn lifecycle** (agent-loop.md, abridged):
  1. Append the user message.
  2. Build the system prompt, or reuse the cached one.
  3. Run preflight compression if the history is over 50% of the context window.
  4. Build the API messages for the current API mode.
  5. "Inject ephemeral prompt layers (budget warnings, context pressure)."
  6. Add Anthropic cache markers when relevant.
  7. Make an `_interruptible_api_call`.
  8. "If tool_calls: execute them, append results, loop back… If text response: persist session, flush memory if needed, return."
- **Planning.** No separate planner node is documented. Planning happens inside the model's ReAct-style tool loop, helped by an agent-level `todo` tool ("Reads/writes agent-local task state"). Two other mechanisms support it: ephemeral budget and pressure layers, and a "run budget wrap-up" injection (`_maybe_inject_run_budget_wrapup`, conversation_loop.py:138). I found no explicit plan-then-execute stage documented (UNVERIFIED beyond the docs I read).
- **Message invariants.** Internally all messages use the OpenAI format. Role alternation is strict: "Only `tool` role can have consecutive entries."
- **Interruptibility.** The HTTP call runs on a background thread. If the user interrupts, "The API thread is abandoned… No partial response is injected into conversation history."
- **Iteration budget.** `IterationBudget` in `agent/iteration_budget.py` is a "Thread-safe iteration counter; `execute_code` (programmatic tool calling) iterations are refunded."
  - The default is unlimited (`agent.max_turns: null`).
  - `allows_another_model_call` permits one "grace call after the budget ran out" (iteration_budget.py:59-63).
  - "At 100%, the agent stops and returns a summary of work done."

### 3. Tool calling
- **Registry.** "Each tool file self-registers at import time" through `registry.register(..., check_fn=...)` in `tools/registry.py` (tools-runtime.md).
  - `check_fn` gates whether a tool is available. "Exceptions in `check_fn()` are treated as 'unavailable' (fail-safe)."
  - The architecture doc claims "70+ registered tools across ~28 toolsets." The README says "40+ tools," so the docs disagree with each other.
- **Toolsets.** "Every tool belongs to exactly one toolset." Toolsets come in three kinds: core, composite (for example `coding` = file + terminal + search + web + skills + browser + todo + memory + session_search + clarify + code_execution + delegation + vision) and platform (for example `hermes-cli`). They are set with `--toolsets`, in config.yaml, or with `/tools enable|disable` (toolsets-reference.md).
- **Per-call flow.**
  1. Resolve the handler.
  2. Run the `pre_tool_call` plugin hook.
  3. Run the dangerous-command check (`approval/gate.py`) and, if flagged, the approval callback.
  4. Execute the handler.
  5. Run the `post_tool_call` hook.
  6. Append the `tool` message.
- **Agent-level tools.** `todo`, `memory`, `session_search` and `delegate_task` are intercepted in `agent/tool_executor.py` before registry dispatch, because they change agent state.
- **Parallel tool calls.**
  - "Multiple tool calls → executed concurrently via `ThreadPoolExecutor`." Interactive tools such as `clarify` force sequential execution.
  - `_MAX_TOOL_WORKERS = 8` (tool_executor.py:151), and a per-batch deadline comes from `timeouts.tools.concurrent_batch` (tool_executor.py:205).
  - `agent/tool_dispatch_helpers.py::_plan_tool_batch_segments` splits a batch into parallel and sequential runs. Its reason codes include `overlapping_writer`, `interactive_barrier`, `unknown_scope` and `not_parallel_safe` (tools-runtime.md).
  - Results are put back in call order. Each one is written to the session DB as soon as it finishes, "so a crash mid-batch keeps every finished result."
- **Programmatic tool calling.** `execute_code` runs Python scripts that call Hermes tools over RPC (`tools/code_execution_rpc.py`). The README says this "collapses multi-step pipelines" into turns that add no context cost.

### 4. Error handling
- **Tool errors** become data, not exceptions. `registry.dispatch()` returns `{"error": "Tool execution failed: ..."}` and `handle_function_call()` adds a second wrapper (tools-runtime.md).
- **Malformed tool calls** are judged per call id. If a sibling call may have a side effect, "the whole answer is retried, so nothing runs from it." After two recovery rounds ("nine responses") the turn ends with `failure_reason: malformed_tool_call`.
- **Retry receipts.** Each recovery episode is recorded with `cause` (`invalid_tool_args`, `invalid_tool_name` or `provider_delay`), `attempts`, `waited_s` and `resolution` (`repaired`, `exhausted` or `stopped`).
- **Provider fallback.** On 429, 5xx or 401/403 (with a credential refresh tried first), the agent walks the `fallback_providers` chain. `_try_activate_fallback` swaps model, provider, client and api_mode in place and "Sets `_fallback_activated = True` — prevents firing again" (provider-runtime.md). The doc also notes: "subagents inherit the parent's provider but not the fallback config."
- **Context overflow.** Preflight compression runs at 50% of the window and gateway compression at 85%.
  1. Memory is flushed first.
  2. Middle turns are summarized.
  3. The last N messages are kept (`protect_last_n`, default 20).
  4. Tool call/result pairs are never split.
  5. A child session lineage ID is created.

### 5. Sub-agents and parallel work (`delegate_task`)
- **Isolation.** "spawns child AIAgent instances with isolated context… only its final summary enters the parent" (delegation.md). Runtime code is in `agent/subagents/` (28 files, including `spawn.py`, `batch.py`, `worktree.py`, `effect_fence.py`, `auto_resume.py`, `receipts.py`).
- **Batches.** `delegate_task(tasks=[...])` runs up to 10 children at once by default (`delegation.max_concurrent_children`). Batches over the limit "return a tool error rather than being silently truncated."
- **Background runs.** Top-level delegations return a handle immediately, and the result arrives later as a new message.
- **Depth.** Delegation is flat by default (`max_spawn_depth: 1`). Setting 2 or more makes children orchestrators, and `orchestrator_enabled: false` is a kill switch.
- **Leaf restrictions.** Leaf children "cannot call: `delegate_task`, `clarify`, `memory`, `send_message`, `cronjob_manage`, `desktop_project`."
- **Check receipts.** Next to the child's own summary, Hermes builds a `checks` record from the child's tool results: test, lint and build commands with `exit_code`, `passed` and `current` (whether the check ran after the last file edit), plus `files_changed`. `passed` is true only for plain `&&` chains, because "a pipe (`pytest | tail`), `|| true`… is reported" as not passed. This is the most transferable idea here: the parent trusts verified evidence, not the child's narrative.
- **Liveness.**
  - There is no wall-clock timeout by default. A heartbeat staleness monitor detects stuck children instead.
  - `child_timeout_seconds` is an opt-in inactivity cap.
  - Children get a `[delegation budget warning]` at about 80% of the idle window.
  - Failures are explicit (`status` is `failed`, `error` or `timeout`).
- **Auto-resume** (opt-in) is limited to 2 attempts. A resumed child whose last tool call has an unknown outcome "must not repeat it and must finish with a result that starts with `BLOCKE[D]`."
- **Cost strategy.** The docs recommend a "frontier planner, inexpensive workers" setup through a global delegation model pin.

### 6. Safety
security.md describes "defense-in-depth":
- **Approval modes.** `approvals.mode` is `smart` (default: an auxiliary LLM assesses risk), `manual` or `off`.
- **Headless sessions default to deny.** `cron_mode`, `single_query_mode` and `unattended_mode` all default to `deny`.
- **Floor below YOLO.** A code-shipped hardline blocklist (`approval/detection/patterns.py::HARDLINE_PATTERNS`) and user `approvals.deny` globs apply "before `--yolo`… and `approvals.mode: off` are consulted."
- **Other layers:** container backends, MCP credential filtering, and DM pairing and allowlists.
- **Background children** with no approval channel get the command refused, "never reported as pending."
- **Skill writes** can be gated with `skills.write_approval`.

### 7. Self-improvement and memory
- **Skills.** The agent creates, updates and deletes skills through `skill_manage`, which the docs call "procedural memory." A "curator" maintains skills, and an advisory linter runs on writes.
- **Memory.** It lives in `MEMORY.md` and `USER.md`. Session search uses SQLite FTS5, and pluggable memory providers include Honcho and mem0.

### 8. Configuration and model providers
- **Config files.** `~/.hermes/config.yaml` and `.env`, managed with `hermes setup`, `hermes config set|get` and `hermes model`.
- **Five API modes:** `chat_completions`, `codex_responses`, `anthropic_messages`, `bedrock_converse` and `codex_app_server`. The architecture diagram still says "3 API Modes," so that doc is stale.
- **Mode resolution order:** explicit argument, then provider, then base-URL heuristic, then `chat_completions`.
- **Providers** (provider-runtime.md) include OpenRouter, Nous Portal, Anthropic, Gemini, DeepSeek, xAI, Bedrock, Azure Foundry, NVIDIA NIM, Hugging Face, LM Studio, Ollama Cloud, Vercel AI Gateway and others, plus any OpenAI-compatible `custom` endpoint. Groq is not named in the list I read (UNVERIFIED whether it is supported by name; a custom endpoint would cover it).
- **Auxiliary tasks** (vision, compression, titles) have their own fallback chains.

### 9. Code layout (architecture.md, plus a tree listing)
| Path | Role |
|---|---|
| `run_agent.py` | `AIAgent` facade |
| `agent/conversation_loop.py`, `agent/turn_*.py` | The loop and its turn phases |
| `agent/tool_executor.py` | Tool execution and agent-level tool interception |
| `agent/prompt_builder.py` | System prompt assembly |
| `agent/context_compressor.py` | Default compression engine |
| `agent/subagents/` | Delegation runtime |
| `tools/` | Tools, `registry.py`, `delegate_task_tool.py` |
| `approval/` | Dangerous-command gate |
| `terminal_backends/` | local, docker, ssh, modal, daytona, vercel_sandbox |
| `gateway/` | Messaging platforms |
| `cron/` | Scheduler |
| `persistence/` | SQLite session store |
| `hermes_cli/` | Config, auth, `runtime_provider.py` |
| `plugins/` | Platform, memory and model-provider plugins |
| `skills/`, `optional-skills/` | Bundled skills |
| `acp_adapter/` | IDE integration |
| `batch_runner.py` | Batch trajectory generation |
| `tests/` | "~70,000 tests" (per the doc) |

Design principles quoted from the doc include "Prompt stability", "Interruptible", "Platform-agnostic core" and "Agent isolation."

### Takeaways for AutoMaintainer (no repo claims made)
Hermes features worth comparing against AutoMaintainer's fixed five-node LangGraph pipeline:
1. A model-driven open tool loop with a budget plus grace call.
2. Parallel-safe batch planning for tool calls.
3. `delegate_task` with bounded depth and concurrency.
4. Tool-derived check receipts in place of self-reported success.
5. Headless deny-by-default approvals with a non-bypassable blocklist.
6. Explicit fallback provider chains and retry receipts.
7. Agent-written skills behind a write-approval gate.

These are design options. None has been checked against AutoMaintainer's code in this report.

## Sources
- https://github.com/NousResearch/hermes-agent (README; repo metadata through the GitHub API, commit c59b0e6)
- apps/docs/content/en/developer-guide/agent-loop.md (repo)
- apps/docs/content/en/developer-guide/architecture.md (repo)
- apps/docs/content/en/developer-guide/tools-runtime.md (repo)
- apps/docs/content/en/developer-guide/provider-runtime.md (repo)
- apps/docs/content/en/user-guide/features/delegation.md (repo)
- apps/docs/content/en/user-guide/security.md (repo)
- apps/docs/content/en/user-guide/features/skills.md (repo)
- apps/docs/content/en/reference/toolsets-reference.md (repo)
- agent/iteration_budget.py, agent/tool_executor.py, agent/conversation_loop.py (repo source)
- Local copies in /private/tmp/claude-501/s/093862028279/scratchpad/hdocs/ and /private/tmp/claude-501/s/093862028279/scratchpad/hsrc/
