# Autonomy patterns in open-source SWE agents (documented behaviour only)

Scope: OpenHands, SWE-agent, Aider, plus Agentless and AutoCodeRover. Both extras were evaluated on SWE-bench. Every claim below comes from a page I opened. Gaps are marked UNVERIFIED. Benchmark numbers come from each project's own reports. They use different splits, models and dates, so they cannot be compared directly.

## 1. OpenHands (formerly OpenDevin)

- **Long-horizon / architecture:** The agent state holds an event stream, "a chronological collection of past actions and observations". At each step the default CodeActAgent either talks to the user or runs code: bash, IPython or browser actions (arXiv 2407.16741v3, §2.1, §3).
- **Sandbox:** Each session gets "a securely isolated docker container sandbox". Inside it run a bash shell, Jupyter and Playwright Chromium (§2.2).
- **Planning / delegation:** `AgentDelegateAction` hands a subtask to another agent. The paper's example is CodeActAgent delegating browsing to BrowsingAgent (§2.4). The paper describes no explicit planner module.
- **Memory:** A context condenser runs only "when the context reaches a specific size". It keeps recent events and summarises older ones into user goals, progress, remaining work, critical files and failing tests (OpenHands condensation blog). The SDK docs name `LLMSummarizingCondenser` as the default, alongside `NoOpCondenser` and `PipelineCondenser`. Reported result: 54% vs 53% solved on an unspecified subset of SWE-bench Verified, with per-turn cost settling under half the baseline. With no variance reported, the 1-point gap does not show a real difference. Read it as "no loss in accuracy", not "better".
- **Self-correction:** The model reads execution observations and keeps acting. The sources I read document no dedicated retry policy.
- **Human-in-the-loop:** The SDK separates two controls.
  - Confirmation policies: `AlwaysConfirm`, `NeverConfirm` and `ConfirmRisky`. `ConfirmRisky` defaults to threshold HIGH and still asks when the risk is UNKNOWN (`confirm_unknown=True`).
  - Security analyzers: `LLMSecurityAnalyzer`, `PatternSecurityAnalyzer`, `PolicyRailSecurityAnalyzer` and `EnsembleSecurityAnalyzer`.
  - When confirmation is needed, the run pauses in `WAITING_FOR_CONFIRMATION`. `reject_pending_actions(reason)` passes the reason back to the agent so it can try another approach.
  - Limits stated in the docs: the analyzer only assigns a risk level and does not block anything, and `conversation.execute_tool()` bypasses both controls.
  - The paper's UI also lets the user "interrupt the agent at any moment" (App. D).
- **Proactive work:** Search results describe a GitHub resolver triggered by a `fix-me` label or an `@openhands-agent` comment. Older releases opened a draft PR on success and pushed a branch on failure. **UNVERIFIED:** both doc pages returned 404 and the PyPI page did not render. Nothing I read describes unprompted work without a trigger.
- **Benchmarks:**
  - Paper, Table 4, SWE-bench Lite: CodeActAgent v1.8 resolves 26.0% with claude-3-5-sonnet-20240620 and 22.0% with gpt-4o.
  - CodeAct 2.1 blog: 53% on SWE-bench Verified and 41.7% on Lite, using a Claude 3.5 Sonnet model and function calling. The blog does not say whether this is one attempt per issue.

## 2. SWE-agent (Princeton)

- **Core idea:** An agent-computer interface (ACI), meaning commands designed for LMs to edit files, navigate the repo and run tests (arXiv 2405.15793).
- **Self-correction guardrail:** A flake8 linter checks each edit. "Invalid edits are discarded, and the agent is asked to try editing the file again." On Lite with GPT-4 Turbo, removing the linter drops the resolve rate from 18.0% to 15.0%.
- **Bounded tool output:** Search returns at most 50 results. Above that, the agent is asked for a narrower query. Iterative one-result-at-a-time search scored 12.0%, worse than no search tools at 15.7%.
- **Memory:** Observations older than the last 5 are collapsed to a single line, and only the first of repeated error messages is kept. On Lite this scored 18.0%, vs 15.0% with full history.
- **Retry / multi-attempt:** `RetryAgentConfig` is a "meta agent" that "instantiates multiple agents for multiple attempts and then picks the best solution". `max_requeries` (default 3) re-asks the model after format errors, blocked actions or bash syntax errors (agent_config reference). The page I read does not define how the best attempt is chosen (UNVERIFIED).
- **Self-review on submit:** The default config's `review_on_submit_m` checklist tells the agent to rerun the reproduction script, delete it, revert modified tests and resubmit.
- **Failure analysis:**
  - 51.7% of trajectories contain at least one failed edit.
  - After one failed edit, the chance of eventually succeeding falls from 90.5% to 57.2%.
  - Of unresolved Lite runs, 52.0% were incorrect or overly specific implementations and 23.4% were cascading failed edits.
- **Human-in-the-loop:** Only `sweagent sh` is documented, as an "experimental mode for quick & interactive (human-in-the-loop) workflows".
- **Proactive work:** None documented.
- **Benchmarks:** With GPT-4 Turbo, 12.47% on full SWE-bench and 18.00% (54/300) on Lite, at about $1.6 per instance. HumanEvalFix is 87.7% in the abstract and 88.3% in the §5 text, an inconsistency inside the paper.
- **Status:** The docs say SWE-agent is "now in maintenance-only mode" and recommend mini-swe-agent for new work.

## 3. Aider

- **Self-correction:**
  - It lints edited files by default (`--auto-lint`, default True).
  - With `--test-cmd` plus `--auto-test` (default False), it runs tests after every AI edit and "will try and fix any errors if the command returns a non-zero exit code".
  - The docs do not state the maximum number of fix attempts (UNVERIFIED).
- **Memory / context:** A repo map lists files with their key classes and functions. It is ranked by a dependency graph (most-referenced symbols kept) and capped by `--map-tokens` ("defaults to 1k tokens"). It can grow when no files are in the chat. `--restore-chat-history` defaults to False.
- **Planning:** In architect/editor mode, one model proposes a solution and a second model turns it into edit instructions. o1-preview as architect with DeepSeek or o1-mini as editor scored 85.0% on aider's own code-editing benchmark, vs 79.7% for o1-preview alone. That is not SWE-bench.
- **Human-in-the-loop:** Aider asks for confirmation by default, and `--yes-always` approves everything. `--auto-commits` (default True) commits each LLM change, which gives a per-step undo point.
- **Proactive work:** `--watch-files` (default False) reacts to AI comments that the user writes in the code. That is user-triggered, not unprompted.
- **SWE-bench (June 2024 blog):** 18.9% (108/570), pass@1 with no `hints_text`. The harness, not aider itself, does the retrying:
  1. Attempt 1 uses GPT-4o.
  2. If that result is not "plausible", attempt 2 restarts from scratch with Claude 3 Opus.
  3. If neither is plausible, the harness picks the candidate with the fewest outstanding edit, lint or test problems.
  4. "Plausible" means edits applied, lint clean and pre-existing tests not broken.
  5. The hidden acceptance tests were run only afterwards.

## 4. Agentless (UIUC)

- **Design:** A deliberately non-agentic three-phase pipeline: localization, repair, patch validation. The LLM does not choose its next action (arXiv 2407.01489).
- **Repair:** 4 sets of edit locations × 10 patches each (1 greedy, 9 at temperature 0.8) gives 40 candidates per issue. Edits use a search/replace format.
- **Validation:**
  1. The LLM generates 40 reproduction tests. Only tests that print "Issue reproduced" on the original code are kept, and the most frequent normalised test is chosen.
  2. Existing tests that pass on the original code serve as regression tests. The LLM drops those it expects the fix to change legitimately.
  3. Patches are filtered by fewest regression failures, then by passing the reproduction test.
  4. A majority vote over AST-normalised patches picks the final patch.
- **Ablation (Lite):** voting alone 25.67%, plus regression tests 27.00%, plus reproduction tests 32.00%. The best of all 40 candidates would reach 42.0%, so patch selection is the main bottleneck.
- **Benchmarks:** With GPT-4o, 32.00% (96/300) on Lite at $0.70 average cost, and 38.80% (194/500) on Verified.
- **Not documented:** human-in-the-loop controls, memory, proactive work.

## 5. AutoCodeRover (NUS)

- **Approach:** Code search over the AST (classes and methods, not flat files) with iterative context retrieval. When tests are available, spectrum-based fault localization narrows the context (arXiv 2404.05427).
- **Benchmarks:** "19% efficacy" on SWE-bench Lite (300 issues) at about $0.43 per issue. The abstract does not define "efficacy" precisely.
- **Not verified:** the abstract says nothing on retry, memory or HITL (UNVERIFIED beyond the abstract).

## Cross-cutting patterns that can be documented

1. **Execution feedback as the correction signal.** Each project does this differently: SWE-agent with lint-gated edits, Aider with lint/test-then-fix, Agentless with reproduction and regression filtering.
2. **Context bounding.** SWE-agent collapses all but the last 5 observations, OpenHands summarises with an LLM, Aider caps a ranked repo map. In each case where a number was reported, accuracy held or improved while cost fell.
3. **Sample-then-select, not longer single runs.** Examples are SWE-agent's RetryAgent, the Aider harness's two attempts and Agentless's 40 candidates. Agentless shows that the selection step dominates the outcome.
4. **Risk-tiered human gates.** OpenHands' `ConfirmRisky` with a fail-closed UNKNOWN is the most explicit design. Its own docs warn that analyzers do not block execution and that `execute_tool()` bypasses the gate.
5. **Proactivity is trigger-based.** In every source I read, autonomous work starts from a label, a comment or a file comment. No project documented unprompted initiative. Hermes Agent was not part of this research, so nothing here describes it.

## Where AutoMaintainer already stands (from code)

- **Pipeline:** architect → brainstormer → pm → (conditional) implementer → maintainer, looping back on the maintainer's verdict (`backend/automaintainer/_runtime/agents.py:3943-3947`).
- **Iteration loop:** `should_iterate` ends the run on approval or at `config.max_iterations`, falling back to 3 (`agents.py:3835-3845`). The implementer reads the maintainer's review as untrusted data (`agents.py:2948`, `3063-3068`).
- **Test feedback:** Sandbox verification of the PR branch (`_verify_and_report`, `agents.py:2687`) goes into the review (`agents.py:3609`). So test failures reach the implementer only indirectly, through the review text.
- **Malformed model replies:** One corrective retry, then fail closed (`agents.py:1151-1167`).
- **Safety gates:**
  - `MERGE_POLICY` defaults to `human` and fails closed (`merge_policy.py:39-40, 55-64`).
  - Change-size limits: 10 files and 500 lines by default, with a denylist. Changes over the limit become drafts labelled `needs-human` (`change_limits.py:4, 47-52, 77`).
  - Trust gating prevents a run from approving itself into a merge (`trust.py:6-7, 50`).

**Gaps compared with the patterns above, as hypotheses to test with your own evals, not conclusions:**
- No in-node edit→lint→retry loop like SWE-agent's or Aider's. Correction only happens at iteration granularity.
- Single-candidate implementation, with no sample-and-select step like Agentless's or RetryAgent's.
- No reproduction-test-first step.
- I found no context condenser for long runs (not checked exhaustively).

These are the closest documented levers for "more autonomous" behaviour that do not loosen the existing merge gates. Measure each one on `evals/` against the current pipeline as the baseline, tracking resolve rate, cost per run and the rate of bad merges caught by the gates.

## Sources
- https://arxiv.org/abs/2407.16741 and https://arxiv.org/html/2407.16741v3
- https://openhands.dev/blog/openhands-context-condensensation-for-more-efficient-ai-agents
- https://openhands.dev/blog/openhands-codeact-21-an-open-state-of-the-art-software-development-agent
- https://docs.openhands.dev/sdk/guides/security
- https://docs.openhands.dev/usage/configuration-options (says the legacy config docs are archived; it does not list the options I looked for)
- https://arxiv.org/abs/2405.15793 and https://arxiv.org/html/2405.15793
- https://swe-agent.com/latest/config/config/
- https://swe-agent.com/latest/reference/agent_config/
- https://aider.chat/docs/usage/lint-test.html
- https://aider.chat/docs/repomap.html
- https://aider.chat/docs/config/options.html
- https://aider.chat/2024/06/02/main-swe-bench.html
- https://aider.chat/2024/09/26/architect.html
- https://arxiv.org/abs/2407.01489 and https://arxiv.org/html/2407.01489
- https://arxiv.org/abs/2404.05427
- /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/backend/automaintainer/_runtime/agents.py
- /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/backend/automaintainer/_runtime/merge_policy.py
- /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/backend/automaintainer/_runtime/change_limits.py
- /Users/purvanshjoshi/PROJECTS/PxA-Labs /repos/AutoMaintainer/backend/automaintainer/_runtime/trust.py
