## Hermes Agent (Nous Research): memory and self-improvement

Scope: Nous Research's official README, the official docs, and the official example config. `hermes-agent.nousresearch.com/docs/...` returns a 301 to `hermesagent.com/docs/...`, and the README links to the same domain, so I treated `hermesagent.com` as the official docs site. The docs page "Official Domains & Phishing Safety" exists, but I did not open it, so this domain mapping is UNVERIFIED beyond the redirect and the README links. I read docs and config only, not Hermes source code. The behaviour below is what the docs claim, not what I saw in code.

### 1. What persists across sessions

| Layer | What it is | Where it lives | Limit |
|---|---|---|---|
| `MEMORY.md` | The agent's own notes: environment facts, conventions, lessons | `~/.hermes/memories/` (named profiles use `~/.hermes/profiles/<name>/memories/`) | 2,200 chars (~800 tokens), `memory.memory_char_limit` |
| `USER.md` | User profile: preferences, communication style | same folder | 1,375 chars (~500 tokens), `memory.user_char_limit` |
| Session history | Every past message | SQLite `~/.hermes/state.db` with FTS5 full-text search | none documented |
| Skills (procedural memory) | `SKILL.md` folders | `~/.hermes/skills/` | advisory lint at ~24k-char body and >60 reference files |
| Optional external user model | Honcho, Mem0, Supermemory, Hindsight, OpenViking, Holographic (plugins) | provider-side | external recall returns up to 100,000 chars by default |

Memory is per profile. Profiles do not share notes. `.env` holds credentials and settings, and the docs say it is not memory.

### 2. How memory is stored and retrieved
- **Frozen snapshot.** Both memory files are rendered into the system prompt once, at session start. The docs say this snapshot "is captured once at session start and never changes mid-session", to protect the prefix cache. Writes made during a session go to disk immediately but only reach the prompt on `/new`, on compaction (`/compress`), or after `hermes sessions refresh-prompts`.
- **Memory tool.** Actions are `add`, `patch` and `remove`. There is no `read` action, and `replace` now returns an error pointing to `patch`. Each call needs `target: "memory" | "user"`. `patch` needs a span that occurs exactly once. `remove` matches substrings. Exact duplicates are rejected.
- **Capacity.** The tool never compacts or drops entries on its own. A write that would exceed the limit is refused and the file stays unchanged, so the agent has to remove or shorten entries itself.
- **What gets saved.** The agent is told to save without being asked: preferences, environment facts, corrections, conventions, completed work. It is told to skip trivia, anything easy to look up again, raw dumps, and session-only details. The "Memory explained" page puts the test as facts that "will still matter next month".
- **Write scanning.** Memory entries are checked for prompt injection, credential exfiltration, SSH-backdoor patterns and invisible Unicode, and matching content is blocked.
- **Write approval.** `memory.write_approval` defaults to `false`. When it is `true`, writes are staged and handled with `/memory pending`, `/memory approve <id>` and `/memory reject <id>`.
- **Session search.** Search is SQLite FTS5 and returns the actual messages. The memory page says there is "no LLM summarization, no truncation" and no LLM calls. **The sources disagree here:** the README describes "FTS5 session search with LLM summarization". I could not tell which is current, so this is UNVERIFIED.
- **Honcho, optional.** It is turned on with `memory.provider: honcho` and adds to the built-in memory rather than replacing it. It keeps a server-side "running model of who the user is": peer cards, a user representation and "conclusions". It derives these through 1 to 3 "dialectic" passes (a cold or warm prompt, a self-audit, then a pass that reconciles contradictions). The page says its insights can go "beyond what the user explicitly stated". Agent tools: `honcho_profile`, `honcho_search`, `honcho_context`, `honcho_reasoning`, `honcho_conclude`. Recall modes: `hybrid`, `context`, `tools`. It runs in the cloud (`HONCHO_API_KEY`) or self-hosted.

### 3. Skills: create, refine, reuse
- **Format.** Skills follow the agentskills.io standard: a `SKILL.md` with YAML frontmatter plus optional `references/`, `templates/`, `scripts/`, `examples/` and `assets/`. Project-local `.hermes/skills/` and `.agents/skills/` folders are also scanned.
- **Progressive disclosure (reuse).** Three levels: `skills_list()` (name, description, category, "~3k tokens"), then `skill_view(name)`, then `skill_view(name, path)` for one file. In the docs' words: "The agent only loads the full skill content when it actually needs it."
- **When skills are created.** The system prompt asks the agent to save non-trivial workflows. Triggers: a repeatable multi-step workflow, a working path found after errors or dead ends, or a user correction. Skills should hold "lessons, not logs", with no PR or issue numbers, dates or quoted chat.
- **`skill_manage` actions.** `create`, `patch` (preferred: `old_string`/`new_string`; with `content` it does a full rewrite), `delete`, `write_file`, `remove_file`. A batch with a misplaced parameter is rejected before any operation runs. An advisory linter (`incident-log-shape`, `references-sprawl`, `oversized-body`) warns but never blocks. Python under `scripts/` is compile-checked but never executed.
- **Write approval for skills.** `skills.write_approval: true` stages writes in `~/.hermes/pending/skills/`, handled with `/skills pending|diff|approve|reject`.
- **Hub trust tiers.** `builtin`, `official`, `trusted` and `community`. A `dangerous` scan verdict blocks an install even with `--force`, and a revocation list blocks listed skills.

### 4. The learning loop
1. **Nudges** (example config): `memory.nudge_interval: 10` ("Nudge every 10 user turns") and `skills.creation_nudge_interval: 15` ("Every N tool-calling iterations, remind the model to consider saving a skill"). Setting either to 0 disables it.
2. **Background review fork.** `auxiliary.background_review` is a "Post-turn memory/skill self-improvement review fork" that runs when a nudge interval fires. It is on by default (`enabled: true`), and `/refine` works by hand. The curator page says it runs about every 10 agent turns and "can patch any skill it learns from, not only agent-created ones". Its writes are recorded in a ledger. The memory page says it "writes freely", and `max_input_tokens` caps its cost.
3. **Curator, slow cycle.** It is not cron. It runs when `interval_hours` (168) has passed and the agent has been idle for `min_idle_hours` (2).
   - **Phase 1** is deterministic and uses no LLM. Agent-created skills unused for 14 days become `stale`. Skills unused for 30 days move to `~/.hermes/skills/.archive/`. Pinned skills and skills referenced by cron jobs are skipped. The same page also says "(30d unused) stale → (90d unused) archived", which contradicts these defaults.
   - **Phase 2** is LLM consolidation, opt-in (`consolidate: false`). It can merge skills into "class-level umbrellas", and a sweep is "typically 50–100 API calls". It takes a tar.gz snapshot first.
   - It never deletes anything automatically. Archiving can be undone (`hermes curator restore`, `rollback`). There is a JSONL ledger at `~/.hermes/skills/.curator_ledger.jsonl` (5 MB cap) that supports per-entry rollback.
   - Controls: `pin` blocks archive and delete. `lock` blocks all agent writes "even under `--yolo`".
4. **Trajectories.** The README mentions "batch trajectory generation" and trajectory compression for training models. How that data is handled is UNVERIFIED.

### 5. Limits and risks the docs state
- **Concurrent writers.** Two processes on one Hermes home "compound each other's entries". Several serve processes can also race the curator's interval check.
- **Approval gates can be bypassed.** Both `write_approval` gates leave out the generic file tools and the terminal, which can still edit `MEMORY.md`, `USER.md` and skills. The lock check is "a policy check, not a sandbox", and `execute_code` is not inspected. "External dirs are not a write-protection boundary."
- **Weak models.** Models under ~30B parameters may claim a save without making the tool call.
- **Stale prompt and cost.** Because of the frozen snapshot, a session never sees its own new memories. Sessions that run for weeks get "expensive".
- **Provenance.** `created_by` is "a policy flag, not a provenance claim". If `.usage.json` is damaged, background passes refuse all `skill_manage` changes.
- **Scanners.** They are heuristic, and the Tier-1 SkillEvaluator is "advisory only". If a revoked skill ran, treat the machine as compromised.
- **Honcho.** It infers facts beyond what the user said. The page does not cover retention, residency or consent. It can block startup if the server is down, and peer-pinning changes leave memory under the old peer.

### 6. What AutoMaintainer has today (read-only check)
- I found no memory store across runs and no skill store. `grep` for memory, lesson, skill, learn and reflect under `backend/automaintainer` found only `_runtime/events.py`, `_runtime/retrieval.py`, `_specialists/reviewer_adk.py` and `runners/docker_sandbox.py`. In the two I opened (`retrieval.py` and the `agents.py` matches), the hits were about code retrieval and maintainer feedback, not stored memory. I did not open `events.py`, `reviewer_adk.py` or `docker_sandbox.py`, so a memory feature in those is not fully ruled out.
- What it does have:
  - **Per-run checkpoint** (`runs.checkpoint`, tested in `backend/test_agent_idempotency.py:434-457`). This supports idempotent resume within a run, not learning.
  - **RAG over the target repo's code only.** See `backend/automaintainer/_runtime/retrieval.py:1-29`: `HashingEmbedder` at :443, `PgvectorRetriever` at :571, tenant scope fixed when the retriever is built. Retrieved chunks are wrapped with `untrusted_block`.
  - **Maintainer feedback within a run.** It goes into the next Implementer iteration (`_runtime/agents.py:3054-3068`, `:3644`).
- **Mapping to Hermes (my inference, not from Hermes docs):**
  - A per-repo `MEMORY.md` equivalent: conventions, flaky tests, maintainer preferences.
  - An FTS index over past runs, PR reviews and rejections.
  - Skills learned from merged or rejected PRs.
  - Curator-style staleness tracking.
- **Safety lessons from Hermes' own gaps:**
  - Memory and skills learned from untrusted issue or PR text are a persistent prompt-injection channel. Use the same untrusted wrapping and scanning as the RAG chunks.
  - Default to staged approval. Hermes defaults to `write_approval: false`.
  - Do not leave terminal or file-tool routes around the gate.
  - Keep an audit ledger with rollback.
  - Scope every store per tenant and per repo, as `RetrievalScope` already does.

## Sources
- https://github.com/NousResearch/hermes-agent (README)
- https://hermesagent.com/docs/user-guide/features/memory
- https://hermesagent.com/docs/getting-started/memory-explained
- https://hermesagent.com/docs/user-guide/features/skills
- https://hermesagent.com/docs/user-guide/features/curator
- https://hermesagent.com/docs/user-guide/features/honcho
- https://hermesagent.com/docs/llms.txt
- https://raw.githubusercontent.com/NousResearch/hermes-agent/main/cli-config.yaml.example (read to 100k of ~136k chars)
- Redirect observed: https://hermes-agent.nousresearch.com/docs/user-guide/features/memory → hermesagent.com (301)
- /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/backend/automaintainer/_runtime/retrieval.py
- /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/backend/automaintainer/_runtime/agents.py
- /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/backend/test_agent_idempotency.py
