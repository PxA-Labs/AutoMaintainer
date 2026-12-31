# Hermes Agent (Nous Research): interfaces and deployment

**Note on sources.** The official docs URL `hermes-agent.nousresearch.com/docs/...` returns a 301 redirect to `hermesagent.com/docs/...`. I treated the redirected pages as official because Nous's own domain points to them. The repo is `github.com/NousResearch/hermes-agent` (MIT). Every claim below comes from pages I opened, and those pages are the project's own description of itself. I did not install Hermes or read its source code.

## 1. CLI and TUI
- **Launch.** `hermes` starts a terminal interface. The README lists multiline editing, slash-command autocomplete, conversation history, interrupt-and-redirect and streaming tool output. Slash commands include `/new`, `/reset`, `/model`, `/retry`, `/undo`, `/compress`, `/usage` and `/skills`. `hermes model` switches provider or model. (README)
- **TUI.** `hermes --tui` (or `HERMES_TUI=1`, or `display.interface: tui`) is called "the modern front-end", but "the classic CLI remains the shipped default". It shares the same agent, sessions and slash commands, and adds modal pickers for model, session and approvals, plus a session panel.
  - Architecture: a Node.js (≥20) subprocess launched from the Python CLI. It talks to the gateway over a local WebSocket (`/api/ws`, protocol `hermes-gateway-v1`).
  - The UI framework (Ink/React) is not stated: UNVERIFIED. (tui page)
- **Other clients.** The README also lists a desktop app (macOS, Windows, Linux) and mobile apps. Their details are UNVERIFIED beyond those listings.

## 2. Messaging gateway
- **One process for all chats.** The gateway is "a single background process that connects to all your configured platforms".
  - Commands: `hermes gateway` runs it in the foreground; `hermes gateway setup` is the wizard.
  - As a service: `hermes gateway install` uses a systemd user service on Linux, launchd on macOS, and a Scheduled Task at logon on Windows. `sudo hermes gateway install --system` adds a Linux boot-time service. (messaging page)
- **Platforms in the docs table.** Telegram, Discord, Slack, Google Chat, WhatsApp (plus a Cloud API variant), Signal, SMS, Email, Mattermost, Matrix, Microsoft Teams, LINE, ntfy, IRC, SimpleX, BlueBubbles, Photon (iMessage), Raft, Buzz and A2A (agent-to-agent). Several others are plugins or "Labs" plugins: Home Assistant, Feishu, DingTalk, WeCom, Weixin, QQ, Yuanbao.
- **Sessions.** Each chat has its own persistent session. Sessions do not reset on idle; `/new` or `/reset` starts fresh, and context compression runs automatically.
- **Programmatic entry points.** Webhooks, and an "API Server (OpenAI-compatible)" that drops the `clarify` and TTS tools because no human is present. Its endpoints and auth are UNVERIFIED: the page defers them to another doc.
- **Who can talk to the agent.** The check order is: per-platform allow-all → DM-pairing approved list → platform allowlist (e.g. `TELEGRAM_ALLOWED_USERS`) → `GATEWAY_ALLOWED_USERS` → `GATEWAY_ALLOW_ALL_USERS` → **default deny**.
  - Unknown DM senders get an 8-character pairing code that the owner approves with `hermes pairing approve <platform> <code>`.
  - Codes expire after 1 hour, rate limits apply, and 5 failed attempts trigger a 1-hour lockout. (security page)

## 3. Scheduled tasks and unattended runs
- **Creating jobs.** Three ways: `/cron add` in chat, `hermes cron create`, or a plain-language request (the `cronjob_manage` tool). Schedules can be `in 30m`, `every 2h`, cron expressions or ISO timestamps.
- **Storage.**
  - Job definitions: `~/.hermes/cron/jobs.json`.
  - Execution ledger: `~/.hermes/cron/executions.db`, with states claimed → running → completed/failed/unknown.
  - Output: `cron/output/JOB_ID/`, newest 50 kept.
- **Execution.** "The gateway ticks the scheduler every 60 seconds, running any due jobs in isolated agent sessions."
  - Under systemd, each job runs in a transient `systemd-run --user --scope`.
  - `hermes cron tick` lets an external scheduler drive it, but the gateway must still be running for agent jobs.
- **Delivery.** Targets include `origin`, `local`, a platform, or a specific chat/thread.
  - Delivery status is tracked separately from run status (`delivery_failed`).
  - `[SILENT]` suppresses delivery; `[CRON_FAILURE]` lets the agent mark its own run as failed.
  - Output is secret-redacted, and a redactor failure blocks the send.
- **Unattended safeguards.**
  - **Recursion guard:** "Cron-run sessions cannot recursively create more cron jobs". Agent-initiated scheduling is opt-in (`cron.allow_agent_scheduling`, default `false`).
  - **Pre-dispatch check:** keys, skills, delivery credentials and MCP servers are checked first. A failure sets `blocked_config` with "no LLM call".
  - **Retries:** 5, 15 and 30 minutes, for transient pre-model errors only.
  - **Quota holds:** a job waits when a subscription's usage window is exhausted.
  - **Failure streak:** after 3 failures (default) the user gets a review nudge.
  - **Other:** catch-up of missed runs, jitter, and a sanitized environment for scripts, which must live in `$HERMES_HOME/scripts/`. (cron page)
- **Approvals when no human is present.**
  - `approvals.cron_mode`, `single_query_mode` and `unattended_mode` (webhook/API server) all default to **`deny`**: a dangerous command is blocked at once instead of waiting.
  - In unattended deny contexts, `gh pr merge` and `git push` to `main`/`master` are refused. (security page)

## 4. Local vs hosted models; running fully on-device
- **Hosted.** Nous Portal ("300+ models"), OpenRouter, OpenAI, Anthropic, Google, or any OpenAI-compatible endpoint. (README; search summary of llms.txt)
- **Local.** llama.cpp is a *managed runtime*: Hermes installs, updates and runs it. Any OpenAI-compatible server can be used as a custom endpoint. Ollama and MLX have manual setup guides.
  - The local-models page does not mention vLLM, LM Studio or SGLang. The FAQ does list vLLM alongside Ollama and llama.cpp. This is a minor inconsistency in the docs.
- **Context.** "Every recommended model gets at least a 64K context window". Hermes compresses the conversation when a larger window will not fit.
- **On-device.** The page says Hermes runs "entirely on your own machine" with "no network access after a model is downloaded". The FAQ answers "Yes" to offline use. Installing the engine and downloading models still need a network. Whether *every* tool works offline (web search, browser, gateway platforms) is not stated: UNVERIFIED. By their nature, messaging gateways need network access.

## 5. Command sandboxing
- **Terminal backends.**
  - `local` (default, no isolation), `docker`, `ssh`, `modal`, `daytona`, `vercel_sandbox`, and the plugins `singularity` and `sprites`.
  - The docs recommend SSH because the "agent can't modify its own code".
  - The README claims Daytona and Modal environments "hibernate when idle". The tools page does not mention this, so treat it as partly UNVERIFIED.
- **Docker hardening.** `--cap-drop ALL` (then re-adds DAC_OVERRIDE, CHOWN, FOWNER), `no-new-privileges`, `--pids-limit 256`, and tmpfs for `/tmp` and `/var/tmp`.
  - Defaults: `container_cpu: 1`, `container_memory: 5120` MB, `container_disk: 51200` MB, `container_persistent: true`.
  - Host secrets reach the container only through the explicit `docker_forward_env` allowlist.
- **Approval layer (`approvals.mode`).**
  - `smart` (default): an auxiliary LLM rates risk; dangerous commands are auto-denied and specific risks escalate to a human.
  - `manual`: always prompts.
  - `off`: same as `--yolo`.
  - Approval timeout is 300 s, after which the command is **denied** (fail-closed).
  - YOLO does not bypass the hardline blocklist (e.g. `rm -rf /`, fork bombs) or `approvals.deny` rules.
- **Key trade-off.** Dangerous-command checks are **skipped** on container and cloud backends because "the container itself is the security boundary". Only `local` and `ssh` keep them.
- **Stated limits.** Secrets are stripped from the environment of `execute_code` and local `terminal`, and Hermes's own secret stores are write-denied. The docs admit the write denylist "does not sandbox a hostile or compromised agent". (security page)

## 6. Resource requirements
- **No minimums published.** No CPU, RAM or disk minimums for the agent itself appear on the installation page or the FAQ. The README's "a $5 VPS or a GPU cluster" is a claim, not a specification.
- **Install footprint.** The installer bundles pinned Python 3.14, Node.js, pnpm, ripgrep, FFmpeg, uv, a pinned Chromium and `cua-driver` (the last two can be skipped with flags). Exact sizes: UNVERIFIED.
- **OS support.** Linux, macOS and WSL2 via `install.sh`; native Windows via `install.ps1`; Termux on aarch64. Desktop bundles have OS-version floors (e.g. macOS 13 on Apple Silicon, Ubuntu 22.04 / glibc 2.35).
- **Local inference.** "8 GB+ [GPU memory] runs the small catalog models comfortably; 16 GB+ runs the 27–35B models". Backends: CUDA 13, Vulkan, Metal or CPU fallback.

## 7. Comparison with AutoMaintainer (repo facts)
- **Scheduling.**
  - AutoMaintainer: fixed Celery beat jobs only (`cleanup-stale-runs` */5 min, `sync-repositories` every 6 h, `process-webhook-events` */5 min) at `backend/celery_app.py:161-176`. There are no user- or agent-defined schedules.
  - Hermes: user-defined jobs, a run ledger, delivery targets, a failure streak, and a recursion guard that stops cron runs from creating more cron jobs.
- **Sandbox.**
  - AutoMaintainer is already stricter than Hermes's Docker defaults (`backend/automaintainer/runners/docker_sandbox.py:55-61, 267-290`): `--network=none` by default, `--read-only` root filesystem, `--cap-drop=ALL` with no capabilities re-added, memory 1g with swap equal to memory, `--pids-limit=256`, a non-root `--user`, a fixed entrypoint, and an optional `--runtime`.
  - Hermes re-adds three capabilities and its tools page lists a read-only root. Its security page lists only tmpfs mounts, so whether Hermes uses a read-only root is UNVERIFIED.
- **Interfaces.** AutoMaintainer has a dashboard plus webhooks. It has no chat gateway or pairing/allowlist layer, and no human-in-the-loop approval channel outside GitHub. I did not search exhaustively, so the absence of a chat gateway is only a search result.

**Lessons worth borrowing without weakening safety** (these are suggestions, not facts):
1. **Explicit context-aware policy.** Deny by default in unattended contexts, and specifically refuse pushes and merges to protected branches.
2. **Run ledger and failure handling.** A per-run ledger with separate execution and delivery states, plus a `blocked_config` pre-flight check so no LLM call is made when config is broken.
3. **Opt-in agent self-scheduling with a recursion guard.**
4. **Pairing and allowlists before any chat interface is added.**

One Hermes choice to avoid copying: skipping command checks inside containers. AutoMaintainer's GitHub write actions sit outside the container boundary, so they need checks regardless.

## Sources
- https://github.com/NousResearch/hermes-agent
- https://hermes-agent.nousresearch.com/docs/llms.txt
- https://hermesagent.com/docs/user-guide/tui
- https://hermesagent.com/docs/user-guide/messaging
- https://hermesagent.com/docs/user-guide/features/cron (first 100k of 112k characters read)
- https://hermesagent.com/docs/user-guide/security (first 100k of 115k characters read)
- https://hermesagent.com/docs/user-guide/features/tools
- https://hermesagent.com/docs/user-guide/local-models
- https://hermesagent.com/docs/getting-started/installation
- https://hermesagent.com/docs/reference/faq
- /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/backend/celery_app.py
- /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/backend/automaintainer/runners/docker_sandbox.py
