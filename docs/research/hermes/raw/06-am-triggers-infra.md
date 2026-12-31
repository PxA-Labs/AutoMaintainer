# AutoMaintainer: triggers and infrastructure map

## 1. How runs start

AutoMaintainer has exactly two ways to create a run. Both insert a `runs` row and enqueue the same Celery task, `tasks.run_agent_loop_task`.

**A. Dashboard / API: `POST /start`** (`backend/main.py:784-922`)
- The dashboard calls it from `dashboard/src/lib/hooks/use-agent-run.ts:271`.
- The request body is `StartRequest{repo_name, target_issue?, mode="autonomous"}` (`main.py:106-109`). Valid modes in the schema are `autonomous | targeted_issue | code_review | refactor` (`supabase_schema.sql:152`).
- Gates, in order:
  1. `require_write_role`
  2. `validate_repo_access`
  3. `agent_worker_available()`, which returns 503 `AGENT_WORKER_UNAVAILABLE` if no worker is up.
  4. The `runs` insert. It returns 409 `RUN_ALREADY_ACTIVE` when the `runs_one_active_per_issue` unique index fires (`main.py:855-868`).
- It then calls `apply_async(..., queue="agent_runs")` with `trigger_source="api"` and the caller's `github_id`/`github_login`, and stores `celery_task_id` (`main.py:874-897`).

**B. GitHub label: webhook** (`main.py:687-725` → `webhook_processor.py`)
- `POST /webhooks/github` checks the HMAC signature (401 if bad) and stores the delivery in `webhook_events` as `pending`. It then schedules processing (`main.py:719-723`).
- `_handle` (`webhook_processor.py:434-472`) acts on four kinds of event:
  - `installation` deleted/suspend sets `suspended_at` and invalidates tokens.
  - `installation` unsuspend re-syncs repositories.
  - `installation_repositories` added/removed re-syncs repositories.
  - `issues.labeled` calls `_start_label_run` (`:248`).
  - Everything else is marked `ignored`. That includes `issues.opened` and all `pull_request.*` events (docstring `:17-21`; `docs/DEPLOYMENT.md` "Webhook events").
- The label must match `AUTOMAINTAINER_TRIGGER_LABEL`, compared case-insensitively. If the variable is unset, the trigger is off (`:121`, `:173-176`).
- A label event is refused in these cases:
  - the label was added by a bot;
  - the issue's own author added it without OWNER/MEMBER/COLLABORATOR association (#411, against issue templates that pre-apply the label);
  - the repository is not registered, or its installation is suspended;
  - an active run already exists for that issue;
  - no worker is available.

  A label that arrives while no worker is up is **not remembered** (docstring `:35-70`).
- The run is attributed to the org's first owner. The person who added the label is recorded in the `trigger_*` columns with `trigger_source="label"` (`:50-58`, `_queue_run` `:347-430`, `apply_async` `:397`).
- Idempotency: a row moves `pending → processing` through a conditional update (`_claim` `:475-484`). Failures retry up to `max_retries`, default 3 (`:491-525`). A row left in `processing` by a dead worker needs manual requeueing (docstring `:95-96`).

**There is no scheduled or self-initiated run trigger.** Beat (section 2) never enqueues `run_agent_loop_task`. "Autonomous mode" means a run picks its *own task* (architect → brainstormer invents a feature and opens an issue; `ARCHITECTURE.md:252-253`), but a human still has to start that run.

**Merge gate:** `MERGE_POLICY` is `human | ci | auto`. An unknown value falls back to `human` (`backend/automaintainer/_runtime/merge_policy.py:55-64`). The trusted-trigger rule means a PR is auto-merged only if both the trigger user and the issue author can write to the repository (`webhook_processor.py:29-33`).

## 2. Celery queues, routing, workers, beat (`backend/celery_app.py`)

- **Broker and result backend:** Redis (`REDIS_URL`). TLS is used only for `rediss://` (`:79-107`). If `REDIS_URL` is unset, `redis_configured()` is false and `start_agent_task` runs inline as a single-process dev fallback (`:83-93`; `tasks.py:831`).
- **Queues** (`:142-147`): `agent_runs`, `maintenance`, `github_sync`, `default`.
- **Routes** (`:135-140`) and task definitions:

  | Task | Queue | Limits / notes |
  |---|---|---|
  | `tasks.run_agent_loop_task` (`tasks.py:256-306`) | `agent_runs` | soft 1800 s, hard 1920 s |
  | `tasks.cancel_run_task` (`tasks.py:746`) | `agent_runs` | |
  | `tasks.cleanup_stale_runs` (`tasks.py:576-670`) | `maintenance` | |
  | `tasks.sync_repositories` (`tasks.py:673-743`) | `github_sync` | |
  | `webhook_processor.process_webhook_events` (`webhook_processor.py:553`) | `github_sync` | |
  | `rag_tasks.index_repository_task` (`rag_tasks.py:340`) | `maintenance` | |
  | `rag_tasks.ensure_repository_indexed_task` (`rag_tasks.py:570`) | `maintenance` | |

- **Worker settings** (`:149-159`):
  - `prefetch_multiplier=1`, `max_tasks_per_child=10`, `max_memory_per_child≈512 MB`
  - `acks_late` with `reject_on_worker_lost`, so delivery is at-least-once
  - results expire after 24 h and are gzip-compressed
- **Beat schedule** (`:161-177`). These are the only periodic tasks:
  1. `cleanup-stale-runs`: every 5 min.
  2. `sync-repositories`: `crontab(minute=0, hour="*/6")`.
  3. `process-webhook-events`: a sweep of pending webhook rows every 5 min.
- **Deployment topology** (`docs/DEPLOYMENT.md` "Topology"; `ARCHITECTURE.md:88,109`):
  - the API;
  - an agent worker on `-Q agent_runs`;
  - a maintenance worker plus beat on `maintenance,github_sync`;
  - Redis.

  Exactly one beat process may run. The API and every `agent_runs` worker must share `AUTOMAINTAINER_WORKSPACE_DIR`. Redis is the only channel between the API and the workers.
- **Run execution, `_execute_agent_run`** (`tasks.py:309-573`):
  - **Phase 1:** skip runs already in a terminal state, then acquire the Redis repo lock. If the lock is busy, retry every 30 s up to 60 times (`LOCK_WAIT_*`) and keep a heartbeat alive while waiting. Only transient infrastructure errors are retried, and only before any side effect.
  - **Phase 2:** start a heartbeat thread that writes every 20 s. Then `update_run_status("running")`, a `usage_events` row, a `logs` row, `run_agent_loop(...)` with a `MetricsEmitter`, the final status and GitHub artifact columns, and release of the lock.
- **Reaper** (`tasks.py:582-670`): a run is reaped only if its `updated_at` is more than 10 min old **and** its Redis heartbeat has expired. The reaper revokes the Celery task, marks the run failed and releases the lock.
- **Redis keys** (`_runtime/redis_locks.py`):
  - `automaintainer:repo-lock:<repository_id>` (`:44`)
  - `automaintainer:heartbeat:<run_id>` (`:107`)
  - `automaintainer:rag-index-lock:<repository_id>` (`docs/RAG.md` "The indexing task")
  - Redis also holds inline-assist quotas and index-request dedup keys (`ARCHITECTURE.md:89`).

## 3. Agent graph (where triggers land)

- `build_graph` (`backend/automaintainer/_runtime/agents.py:3938-3948`) wires: architect → brainstormer → pm → (conditional `should_implement`, `:2673`) → implementer → maintainer → (conditional `should_iterate`).
- The loop is capped by `config.max_iterations` (`:3840-3841`). It is compiled **without a LangGraph checkpointer**. Resumability comes from a custom JSONB checkpoint instead (section 7).

## 4. GitNexus usage

- **API process:** `main.py` starts `gitnexus serve`, described in the log line as port 4747, as a child process at startup and reaps it on shutdown (`main.py:509-591`). If the binary is missing, "code-graph tools are disabled".
- **Agent worker:** the architect clones or syncs the repository, then runs `gitnexus analyze` and `gitnexus index` in the clone if `.gitnexus/` is absent (`agents.py:1839-1862`). On failure it cleans up the partial cache and continues with raw LLM context (`:1863-1896`).
- **Tool calls:** `run_llm_with_tools` (`agents.py:1474+`) spawns `gitnexus mcp` over stdio, loads the MCP tools through `langchain_mcp_adapters`, and runs a LangGraph `create_react_agent` with Groq models (llama-3.3-70b, falling back to 3.1-8b, or the engine's routing). Each tool call is streamed to the log as "GitNexus: Searched code graph...".
- If an engine injects an LLM transport, the tool path is skipped (`:1483-1489`).
- The `.gitnexus/` index lives inside the shared clone and is deliberately kept as an untracked file (`_runtime/workspace.py:380`).

## 5. RAG indexing and retrieval (`backend/rag_tasks.py`, `_runtime/retrieval.py`, `docs/RAG.md`)

- **Indexing trigger:** a Celery `task_prerun` hook (`rag_tasks.py:444`) fires when a `run_agent_loop_task` starts. If `RAG_INDEXING_ENABLED` is on, it enqueues `ensure_repository_indexed_task`, at most once per repository every 10 min (`request_index`, `:416`).
- **Freshness check** (`ensure_repository_indexed`, `:528`): `git ls-remote` reads the default-branch head. If the index already holds that commit, the result is `fresh`. Otherwise the task makes a shallow throwaway clone and runs `index_repository` (`:199`).
- **Index properties:**
  - incremental, reusing embeddings by `content_sha`;
  - idempotent upserts;
  - one commit per repository, so older commits' rows are deleted;
  - skipped entirely above `RAG_MAX_CHUNKS` (default 20000).
- **Storage:** the `code_chunks` table with pgvector `vector(768)` and an HNSW cosine index, with RLS on (`supabase_schema.sql:1308-1335`).
- **Retrieval:** only when `rag_retrieval_enabled` / `RAG_RETRIEVAL_ENABLED` is on. `resolve_retriever` (`agents.py:2509`) prefers an engine-injected factory, otherwise `PgvectorRetriever` + `HashingEmbedder` (`:2475-2506`).
  - The PM prompt gets the top-k chunks for the issue text, capped at 12,000 chars, with a 10 s timeout (`:2451-2458`).
  - The ADK Reviewer also uses retrieval but mostly falls back to ripgrep, because PR heads are not indexed (`docs/RAG.md` "Known limitations").

## 6. IDE and terminal

- **Repository routes** (`main.py:1689-1852`, `2665-2800`): tree, file, search, working-changes, file create/delete, and `propose-changes`. They read the worker's clone through per-user git worktrees (`docs/DEPLOYMENT.md` "Topology"). The API never clones on its own, so it returns 404 until an agent run has created the clone.
- **`/assist/inline`** (`main.py:1389`): quota-limited inline LLM assist.
- **`/api/terminal/ws`** (`main.py:2464+`): an interactive bash shell running as the API's OS user. Before the handshake it checks:
  - an exact `Origin` match;
  - a Supabase token;
  - `ENABLE_TERMINAL=true`;
  - membership in `TERMINAL_ADMIN_USER_IDS`;
  - that the repository belongs to the caller's org.

  The agents do not use the terminal.

## 7. Supabase tables relevant to runs, logs and memory

| Table | Written by | Contents |
|---|---|---|
| `runs` (`schema:142-195`) | `/start`, label trigger, `tasks.update_run_status` | status, trigger_*, iteration, GitHub artifacts, `result_summary`, `error_message`, **`checkpoint JSONB`** (`:187-190`) |
| `logs` (`:201-217`) | `tasks.log_run_event` (`tasks.py:132`), `broadcast_log` | per-run messages; `log_type` ∈ message/ui_update/tool_call/tool_result/error/metric; `metadata` JSONB holds structured **agent decisions** (`_record_decision`, `agents.py:1173-1214`) |
| `usage_events` (`:224+`) | `tasks.record_usage_event` (`tasks.py:163`) | started/completed/failed and token events, `provider` hard-coded `"groq"` |
| `webhook_events` (`:285`) | webhook route / processor | delivery queue with retry state |
| `verification_results` (`:792-830`) | verification | per-PR test run: status, command, exit code, `output_tail` (≤4000 chars) |
| `merge_decisions` (`:870+`) | maintainer / policy | policy, decision (merged/held/not_merged), actor, reasons |
| `repository_merge_policy_changes` (`:1042`) | `PUT /repositories/{id}/merge-policy` | audit trail |
| `code_chunks` (`:1308`) | RAG indexing | embeddings |
| `ide_sessions` (`:319-340`) | **no non-test writer found** (grep of `backend/` and `dashboard/` hits only `tests/rls`) | appears unused |

The `awaiting_review` status exists in the CHECK constraint and in the active-run index (`webhook_processor.py:124`), but this pass found no code that sets it. Treat that as UNVERIFIED.

## 8. Existing persistence that could hold agent memory

Today nothing persists *across* runs as memory. These are the candidates:

1. **`runs.checkpoint` (JSONB).** This is per-run resume state only: issue/branch/PR numbers, `reviewed_iteration`, `review`, `merge_status`. It is read and written by `_load_checkpoint` / `_save_checkpoint` (`agents.py:2082-2129`) and safe because the repo lock allows one writer. It is a template for structured state, but it is scoped to a single run.
2. **`logs.metadata` decisions, `merge_decisions`, `verification_results`.** Together these form an outcome history per repository and PR (what was proposed, the verdict, whether tests passed, whether it merged). This is the natural raw material for episodic or "lessons" memory. It is already org-scoped with RLS.
3. **`code_chunks` + pgvector + `HashingEmbedder`.** This is ready vector infrastructure. A separate memory table could reuse the same retriever pattern and the `untrusted_block` / `format_untrusted_chunks` prompt fencing. It should be its own table, because indexing deletes non-current commits.
4. **Redis.** Ephemeral only (locks, heartbeats, quotas, 24 h results). It is not suitable for memory.
5. **The `.gitnexus/` index in the shared workspace.** A per-clone code graph that survives across runs on the same host.

## 9. Gaps relevant to a "Hermes-like but more autonomous" design

Hermes Agent's README advertises:
- "Agent-curated memory with periodic nudges";
- "FTS5 session search with LLM summarization";
- "Autonomous skill creation after complex tasks";
- "Cron Scheduling (Scheduled tasks with platform delivery)";
- a messaging gateway (Telegram, Discord, Slack, and others).

These are claims from github.com/NousResearch/hermes-agent and were not checked against its code.

Gaps in AutoMaintainer, from the code above:
- **No scheduled agent runs.** Beat schedule edits are deployment-wide, and nothing stores per-repository schedules.
- **No event triggers beyond the label.** `issues.opened`, PR events, CI failures (`check_run`) and comments are all ignored.
- **No cross-run memory store, and no reflection step after a run.**
- **A label dropped while no worker is up is lost**, and a webhook row stuck in `processing` needs a manual fix. Both block reliable autonomy.
- **A safety constraint any new trigger must keep:** the trusted-trigger merge gate and `MERGE_POLICY` ceiling. An automatically started run has no human trigger id, so under the current `trust.py` rule it could never auto-merge. Whether that should change is a design choice; changing it would weaken safety.

## Sources
- /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/backend/celery_app.py
- /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/backend/tasks.py
- /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/backend/webhook_processor.py
- /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/backend/rag_tasks.py
- /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/backend/main.py
- /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/backend/automaintainer/_runtime/agents.py
- /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/backend/automaintainer/_runtime/redis_locks.py
- /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/backend/automaintainer/_runtime/merge_policy.py
- /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/supabase_schema.sql
- /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/docs/DEPLOYMENT.md
- /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/docs/RAG.md
- /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/ARCHITECTURE.md
- /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/dashboard/src/lib/hooks/use-agent-run.ts
- https://github.com/NousResearch/hermes-agent
