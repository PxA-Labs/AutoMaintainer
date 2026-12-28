# Hermes-style autonomy for AutoMaintainer: research

Research run 2026-12-29. It asks how AutoMaintainer can become like Hermes
Agent (Nous Research), but more autonomous, without weakening its safety
rails. Read-only: no code was changed.

**Start with [hermes-gap-analysis.md](hermes-gap-analysis.md)**, the ranked
roadmap with autonomy levels (L0-L4), open questions and draft issues, then
[hermes-gap-addendum.md](hermes-gap-addendum.md), which covers the gaps the
completeness check found.

## Method

Sixteen agents in four stages, plus a four-agent follow-up round. Every code claim cites `file:line` and every
external claim cites a URL; what could not be checked is marked UNVERIFIED.

| Stage | Reports (`raw/`) |
|---|---|
| Research: Hermes Agent | `01-hermes-agent-loop`, `02-hermes-memory-skills`, `03-hermes-interfaces-local` |
| Research: other agents | `04-autonomy-patterns-other-agents` (OpenHands, SWE-agent, Aider and others) |
| Research: AutoMaintainer today | `05-am-pipeline`, `06-am-triggers-infra`, `07-am-safety-rails`, `08-am-evals-baseline` |
| Gap analysis by theme | `gaps-memory-learning`, `gaps-autonomy`, `gaps-interfaces-local`, `gaps-safe-autonomy` |
| Verification | `review-accuracy` (refutes wrong claims), `review-risk` (safety verdicts) |
| Synthesis | `hermes-gap-analysis.md`, then `review-critic` (completeness check) |
| Follow-up | `hermes-gap-addendum.md` (four agents, one per gap group) |

External links are collected in [sources.md](sources.md). Hermes Agent was
read from its GitHub repository (`NousResearch/hermes-agent`, commit
`c59b0e6`); its documentation site redirected to another domain and was not
used.

## Known gaps (from the completeness check)

The completeness check ([raw/review-critic.md](raw/review-critic.md)) found
these major gaps in the roadmap. A follow-up round turned them into items
A1-D5 in [hermes-gap-addendum.md](hermes-gap-addendum.md):

- Revising the agent's own PR when a human requests changes
  (`pull_request` review events are currently ignored).
- Base-branch drift and merge conflicts on open agent PRs.
- Scanning diff content, test output and CI logs for secrets before they are
  pushed or sent to the model provider.
- Criteria for moving a repository up or down an autonomy level.
- Asking a clarifying question on an underspecified issue before acting.
- Whole-run diff accounting (change limits across a run or goal, not per
  commit).
- Eval gaps: no live baseline, no outsider or trust-bypass cases, no
  sequential-episode suite for memory and learning.

## Limits

- Model output, verified by model reviewers; spot-check before acting. One
  safety finding was re-checked by hand: under `MERGE_POLICY=auto` the merge
  is not gated on sandbox verification (`backend/automaintainer/_runtime/agents.py:3710`).
  This matches the documented behaviour of `auto` ("not recommended").
- No live evaluation was run; every success metric needs the baseline from
  roadmap item 1.
