# Changelog

All notable changes to the AutoMaintainer autonomous AI software engineering platform will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [Unreleased]

### Documentation & Blueprints

- **adr**: 0001 move the database to RDS for PostgreSQL and sign-in to Cognito ([#666](https://github.com/PxA-Labs/AutoMaintainer/pull/666)) - @purvanshjoshi
### Features

- **db**: A psycopg2 data-access module for the login roles ([#760](https://github.com/PxA-Labs/AutoMaintainer/pull/760)) - @purvanshjoshi
- **db**: Bootstrap plain PostgreSQL for the migrations, and test RLS on it ([#759](https://github.com/PxA-Labs/AutoMaintainer/pull/759)) - @purvanshjoshi
- **github-app**: Read the GitHub App panel's data from the API ([#758](https://github.com/PxA-Labs/AutoMaintainer/pull/758)) - @purvanshjoshi
- **logs**: Poll live run logs from the API instead of Supabase Realtime ([#757](https://github.com/PxA-Labs/AutoMaintainer/pull/757)) (closes [#755](https://github.com/PxA-Labs/AutoMaintainer/issues/755)) - @purvanshjoshi
### Bug Fixes

- **redis**: Time out the API's Redis and Celery calls instead of hanging on a stuck Redis ([#751](https://github.com/PxA-Labs/AutoMaintainer/pull/751)) (closes [#742](https://github.com/PxA-Labs/AutoMaintainer/issues/742)) - @purvanshjoshi
- **celery**: Give RAG indexing its own queue so it can't fill the maintenance worker ([#744](https://github.com/PxA-Labs/AutoMaintainer/pull/744)) (closes [#743](https://github.com/PxA-Labs/AutoMaintainer/issues/743)) - @purvanshjoshi
- **celery**: Count transient retries apart from lock waits, and give webhooks and cleanup their own worker ([#739](https://github.com/PxA-Labs/AutoMaintainer/pull/739)) (closes [#721](https://github.com/PxA-Labs/AutoMaintainer/issues/721), [#722](https://github.com/PxA-Labs/AutoMaintainer/issues/722)) - @purvanshjoshi
- **agents**: Stop the run when the issue can't be created, charge every tool retry, and fall back from draft PRs ([#738](https://github.com/PxA-Labs/AutoMaintainer/pull/738)) (closes [#717](https://github.com/PxA-Labs/AutoMaintainer/issues/717), [#718](https://github.com/PxA-Labs/AutoMaintainer/issues/718), [#728](https://github.com/PxA-Labs/AutoMaintainer/issues/728)) - @purvanshjoshi
- **api**: Ignore unregistered-installation webhooks, take Celery calls off the event loop, stop IDE search at 100 matches ([#737](https://github.com/PxA-Labs/AutoMaintainer/pull/737)) (closes [#719](https://github.com/PxA-Labs/AutoMaintainer/issues/719), [#727](https://github.com/PxA-Labs/AutoMaintainer/issues/727), [#730](https://github.com/PxA-Labs/AutoMaintainer/issues/730)) - @purvanshjoshi
- **admin**: Count org_health rows once and chart usage per day ([#736](https://github.com/PxA-Labs/AutoMaintainer/pull/736)) (closes [#723](https://github.com/PxA-Labs/AutoMaintainer/issues/723), [#724](https://github.com/PxA-Labs/AutoMaintainer/issues/724)) - @purvanshjoshi
- **runtime**: Detect JS tests/ folders as npm, match 'vendor/' deny globs, refuse SANDBOX_USER=00 ([#735](https://github.com/PxA-Labs/AutoMaintainer/pull/735)) (closes [#720](https://github.com/PxA-Labs/AutoMaintainer/issues/720), [#729](https://github.com/PxA-Labs/AutoMaintainer/issues/729)) - @purvanshjoshi
- **dashboard**: Stage every IDE delete and load complete run log history ([#734](https://github.com/PxA-Labs/AutoMaintainer/pull/734)) (closes [#725](https://github.com/PxA-Labs/AutoMaintainer/issues/725), [#726](https://github.com/PxA-Labs/AutoMaintainer/issues/726)) - @purvanshjoshi
- **tasks**: Don't reap queued runs as stale while they wait for a worker slot ([#733](https://github.com/PxA-Labs/AutoMaintainer/pull/733)) (closes [#716](https://github.com/PxA-Labs/AutoMaintainer/issues/716)) - @purvanshjoshi
### CI/CD & Infrastructure

- **deps**: Stop Dependabot proposing httpx 0.29 ([#741](https://github.com/PxA-Labs/AutoMaintainer/pull/741)) - @purvanshjoshi
- **db**: Also run the contract and RLS tests on pushes to main ([#732](https://github.com/PxA-Labs/AutoMaintainer/pull/732)) - @purvanshjoshi
### Dependency Updates & Maintenance

- **deps**: Bump langchain-core from 1.9.6 to 1.9.7 in /backend ([#748](https://github.com/PxA-Labs/AutoMaintainer/pull/748)) - @dependabot[bot]
- **deps**: Bump python-dotenv from 1.2.4 to 1.2.5 in /backend ([#749](https://github.com/PxA-Labs/AutoMaintainer/pull/749)) - @dependabot[bot]
- **deps**: Bump fastapi from 0.168.5 to 0.169.1 in /backend ([#746](https://github.com/PxA-Labs/AutoMaintainer/pull/746)) - @dependabot[bot]
- **deps**: Bump amannn/action-semantic-pull-request from 6.1.4 to 6.1.5 ([#745](https://github.com/PxA-Labs/AutoMaintainer/pull/745)) - @dependabot[bot]
- Delete dead code found in the v1.1.0 audit ([#740](https://github.com/PxA-Labs/AutoMaintainer/pull/740)) (closes [#731](https://github.com/PxA-Labs/AutoMaintainer/issues/731)) - @purvanshjoshi
- **release**: Cut 1.1.0 and point the changelog compare links at the newest version ([#714](https://github.com/PxA-Labs/AutoMaintainer/pull/714)) - @purvanshjoshi

## [1.1.0] - 2026-12-31

### CI/CD & Infrastructure

- Move four workflows off pull_request_target, which GitHub now blocks on public repos ([#712](https://github.com/PxA-Labs/AutoMaintainer/pull/712)) - @purvanshjoshi
- **dashboard**: Pause Vercel Git deployments ([#671](https://github.com/PxA-Labs/AutoMaintainer/pull/671)) - @purvanshjoshi
- **dependabot**: Hold TypeScript majors and group monaco-editor with its loader ([#662](https://github.com/PxA-Labs/AutoMaintainer/pull/662)) (closes [#652](https://github.com/PxA-Labs/AutoMaintainer/issues/652)) - @purvanshjoshi
- **backend**: Run the adk and rag extra tests and pin black and flake8 ([#538](https://github.com/PxA-Labs/AutoMaintainer/pull/538)) - @purvanshjoshi
- Fix action pins, least-privilege tokens, frontend unit tests and keep-alive diagnostics ([#496](https://github.com/PxA-Labs/AutoMaintainer/pull/496)) - @purvanshjoshi
- End-to-end docker compose smoke test (api, worker, beat, redis) ([#468](https://github.com/PxA-Labs/AutoMaintainer/pull/468)) - @purvanshjoshi
### Refactoring

- **agents**: Share the cancel check and test the Implementer retry against the real spend cap ([#705](https://github.com/PxA-Labs/AutoMaintainer/pull/705)) (closes [#697](https://github.com/PxA-Labs/AutoMaintainer/issues/697), [#698](https://github.com/PxA-Labs/AutoMaintainer/issues/698)) - @purvanshjoshi
- **agents**: Move mid-file imports to the top import block ([#668](https://github.com/PxA-Labs/AutoMaintainer/pull/668)) (closes [#115](https://github.com/PxA-Labs/AutoMaintainer/issues/115)) - @purvanshjoshi
- **agents**: Make importing agents free of I/O and build the graph on first use ([#515](https://github.com/PxA-Labs/AutoMaintainer/pull/515)) - @purvanshjoshi
- **agents**: JSON-only PM/Maintainer decisions; fix(observability): bound metric labels ([#465](https://github.com/PxA-Labs/AutoMaintainer/pull/465)) (closes [#403](https://github.com/PxA-Labs/AutoMaintainer/issues/403), [#404](https://github.com/PxA-Labs/AutoMaintainer/issues/404)) - @purvanshjoshi
### Testing & Quality Assurance

- **evals**: Drop stale cost figures from the budget tasks and keep the two FakeSpendRedis copies in step ([#707](https://github.com/PxA-Labs/AutoMaintainer/pull/707)) (closes [#691](https://github.com/PxA-Labs/AutoMaintainer/issues/691), [#692](https://github.com/PxA-Labs/AutoMaintainer/issues/692)) - @purvanshjoshi
- **evals**: Add auto-policy e2e runs, an offline adversarial suite and e2e compare ([#683](https://github.com/PxA-Labs/AutoMaintainer/pull/683)) - @purvanshjoshi
- **deploy**: Check env ignore rules with git check-ignore instead of a literal line ([#626](https://github.com/PxA-Labs/AutoMaintainer/pull/626)) - @purvanshjoshi
- **dashboard**: Gate e2e smoke on an axe WCAG 2.1 AA audit and fix the violations it found ([#464](https://github.com/PxA-Labs/AutoMaintainer/pull/464)) (closes [#407](https://github.com/PxA-Labs/AutoMaintainer/issues/407)) - @purvanshjoshi
- **engine**: Add a concurrency and isolation suite for AutoMaintainerEngine ([#522](https://github.com/PxA-Labs/AutoMaintainer/pull/522)) - @purvanshjoshi
- **redteam**: Add prompt-injection red-team fixtures and CI job ([#485](https://github.com/PxA-Labs/AutoMaintainer/pull/485)) - @purvanshjoshi
- Add an OpenAPI contract snapshot, a dashboard-to-API contract check and RLS tests on real PostgreSQL ([#467](https://github.com/PxA-Labs/AutoMaintainer/pull/467)) - @purvanshjoshi
- **dashboard**: Enforce jsx-a11y lint rules and add a Playwright smoke suite in CI ([#461](https://github.com/PxA-Labs/AutoMaintainer/pull/461)) - @purvanshjoshi
### Features

- **change-limits**: Hold snapshot and RSpec support changes, and deny dependency manifests ([#711](https://github.com/PxA-Labs/AutoMaintainer/pull/711)) (closes [#708](https://github.com/PxA-Labs/AutoMaintainer/issues/708)) - @purvanshjoshi
- **verification**: Scrub known secret formats from test output, share the tail logic and document the Implementer input ([#709](https://github.com/PxA-Labs/AutoMaintainer/pull/709)) (closes [#699](https://github.com/PxA-Labs/AutoMaintainer/issues/699), [#700](https://github.com/PxA-Labs/AutoMaintainer/issues/700), [#701](https://github.com/PxA-Labs/AutoMaintainer/issues/701)) - @purvanshjoshi
- **change-limits**: Cover tsx/jsx, test/ and Go test files in the test-change hold ([#706](https://github.com/PxA-Labs/AutoMaintainer/pull/706)) (closes [#704](https://github.com/PxA-Labs/AutoMaintainer/issues/704)) - @purvanshjoshi
- **agents**: Retry an invalid model reply before failing the run ([#696](https://github.com/PxA-Labs/AutoMaintainer/pull/696)) (closes [#689](https://github.com/PxA-Labs/AutoMaintainer/issues/689)) - @purvanshjoshi
- **agents**: Give the Implementer the failing test output so it can fix its own change ([#695](https://github.com/PxA-Labs/AutoMaintainer/pull/695)) (closes [#688](https://github.com/PxA-Labs/AutoMaintainer/issues/688)) - @purvanshjoshi
- **agents**: Read AGENTS.md and CONTRIBUTING.md from the base branch as repository guidance ([#694](https://github.com/PxA-Labs/AutoMaintainer/pull/694)) (closes [#687](https://github.com/PxA-Labs/AutoMaintainer/issues/687)) - @purvanshjoshi
- **change-limits**: Hold agent PRs that change or delete existing tests ([#693](https://github.com/PxA-Labs/AutoMaintainer/pull/693)) (closes [#685](https://github.com/PxA-Labs/AutoMaintainer/issues/685)) - @purvanshjoshi
- **api**: Add org- and repo-level pause and a merge freeze ([#682](https://github.com/PxA-Labs/AutoMaintainer/pull/682)) (closes [#676](https://github.com/PxA-Labs/AutoMaintainer/issues/676)) - @purvanshjoshi
- **runtime**: Add a fail-closed per-run and per-org LLM spend cap ([#684](https://github.com/PxA-Labs/AutoMaintainer/pull/684)) (closes [#675](https://github.com/PxA-Labs/AutoMaintainer/issues/675)) - @purvanshjoshi
- **change-limits**: Add a hardline floor that change_limits.allow cannot override ([#680](https://github.com/PxA-Labs/AutoMaintainer/pull/680)) (closes [#677](https://github.com/PxA-Labs/AutoMaintainer/issues/677)) - @purvanshjoshi
- Ignore local .env files while keeping .env.example tracked ([#612](https://github.com/PxA-Labs/AutoMaintainer/pull/612)) - @Shivamkumar31
- **agents**: Structured JSON decisions for PM and Maintainer, validate Implementer output ([#459](https://github.com/PxA-Labs/AutoMaintainer/pull/459)) - @purvanshjoshi
- **rag**: Add engine retriever injection and a Terraform switch to deploy code retrieval ([#541](https://github.com/PxA-Labs/AutoMaintainer/pull/541)) - @purvanshjoshi
- **observability**: Record run, token and cost metrics from the worker and require Redis AUTH ([#540](https://github.com/PxA-Labs/AutoMaintainer/pull/540)) - @purvanshjoshi
- **rag**: Wire code retrieval into the PM and the ADK Reviewer behind a flag ([#539](https://github.com/PxA-Labs/AutoMaintainer/pull/539)) - @purvanshjoshi
- **runners**: Add a Cloud Run Jobs sandbox backend for verification ([#537](https://github.com/PxA-Labs/AutoMaintainer/pull/537)) - @purvanshjoshi
- **observability**: Export metrics to Cloud Monitoring, with alerts and a dashboard ([#536](https://github.com/PxA-Labs/AutoMaintainer/pull/536)) - @purvanshjoshi
- **rag**: Pgvector code index with org-scoped RLS, chunker, embedders and indexing task ([#535](https://github.com/PxA-Labs/AutoMaintainer/pull/535)) - @purvanshjoshi
- **specialists**: Read-only ADK Reviewer behind reviewer_backend (default langgraph) ([#534](https://github.com/PxA-Labs/AutoMaintainer/pull/534)) - @purvanshjoshi
- **evals**: End-to-end evaluation of the whole engine with oracle, noop, replay and live modes ([#531](https://github.com/PxA-Labs/AutoMaintainer/pull/531)) - @purvanshjoshi
- **infra**: Deploy to Google Cloud with Terraform, keyless CI and Cloud Trace ([#530](https://github.com/PxA-Labs/AutoMaintainer/pull/530)) - @purvanshjoshi
- **runs**: Record the run trigger and allow one active run per issue ([#523](https://github.com/PxA-Labs/AutoMaintainer/pull/523)) (closes [#518](https://github.com/PxA-Labs/AutoMaintainer/issues/518)) - @purvanshjoshi
- **sdk**: Package the engine runtime as an installable automaintainer wheel ([#521](https://github.com/PxA-Labs/AutoMaintainer/pull/521)) - @purvanshjoshi
- **engine**: Add AutoMaintainerEngine with per-engine context, isolated runs and cancellation ([#519](https://github.com/PxA-Labs/AutoMaintainer/pull/519)) - @purvanshjoshi
- **webhooks**: Start a run from the trigger label and answer 401 to bad signatures ([#517](https://github.com/PxA-Labs/AutoMaintainer/pull/517)) (closes [#190](https://github.com/PxA-Labs/AutoMaintainer/issues/190)) - @purvanshjoshi
- **engine**: Add AutoMaintainerConfig engine configuration schema ([#516](https://github.com/PxA-Labs/AutoMaintainer/pull/516)) - @purvanshjoshi
- **db**: Import run history from pre-multi-tenant databases ([#514](https://github.com/PxA-Labs/AutoMaintainer/pull/514)) (closes [#482](https://github.com/PxA-Labs/AutoMaintainer/issues/482)) - @purvanshjoshi
- Audit repository merge-policy changes ([#513](https://github.com/PxA-Labs/AutoMaintainer/pull/513)) - @purvanshjoshi
- Per-repository merge policy under the MERGE_POLICY ceiling ([#495](https://github.com/PxA-Labs/AutoMaintainer/pull/495)) - @purvanshjoshi
- **agents**: Record a merge_decisions audit row per merge decision ([#486](https://github.com/PxA-Labs/AutoMaintainer/pull/486)) - @purvanshjoshi
- **verification**: Record an audit row per verification ([#483](https://github.com/PxA-Labs/AutoMaintainer/pull/483)) - @purvanshjoshi
- **agents**: Show verification results to the Maintainer and hold over-limit changes for a human ([#478](https://github.com/PxA-Labs/AutoMaintainer/pull/478)) - @purvanshjoshi
- **dashboard**: Wire the GitHub App install flow into the UI and fix IDE accessibility ([#477](https://github.com/PxA-Labs/AutoMaintainer/pull/477)) (closes [#471](https://github.com/PxA-Labs/AutoMaintainer/issues/471)) - @purvanshjoshi
- **verification**: Add a Docker sandbox backend for change verification ([#476](https://github.com/PxA-Labs/AutoMaintainer/pull/476)) - @purvanshjoshi
- **evals**: Grow the Implementer eval set from 10 to 30 tasks with categories and leak guards ([#469](https://github.com/PxA-Labs/AutoMaintainer/pull/469)) (closes [#414](https://github.com/PxA-Labs/AutoMaintainer/issues/414)) - @purvanshjoshi
- **agents**: Verify each agent change with the repository's tests and gate MERGE_POLICY=ci on it ([#460](https://github.com/PxA-Labs/AutoMaintainer/pull/460)) - @purvanshjoshi
- **dashboard**: Comprehensive professional UI/UX redesign & architecture decomposition ([#245](https://github.com/PxA-Labs/AutoMaintainer/pull/245)) - @purvanshjoshi
- Web-first SaaS architecture with multi-tenancy, Celery queue, GitHub App auth, and observability ([#167](https://github.com/PxA-Labs/AutoMaintainer/pull/167)) - @purvanshjoshi
- **ci**: Implement industry-standard changelog sync, PR title linter, and release automation ([#176](https://github.com/PxA-Labs/AutoMaintainer/pull/176)) (closes [#158](https://github.com/PxA-Labs/AutoMaintainer/issues/158)) - @purvanshjoshi
### Architecture & Core Agent Platform

- **dashboard**: Add AWS Amplify build settings ([#670](https://github.com/PxA-Labs/AutoMaintainer/pull/670)) - @purvanshjoshi
- revert: Web-first SaaS architecture changes ([#166](https://github.com/PxA-Labs/AutoMaintainer/pull/166)) - @purvanshjoshi
- feat: Phase 4 - Integrate Native AST Mapping ([#25](https://github.com/PxA-Labs/AutoMaintainer/pull/25)) - @purvanshjoshi
- feat: Phase 3 - Build Split-Pane Web IDE Interface ([#24](https://github.com/PxA-Labs/AutoMaintainer/pull/24)) - @purvanshjoshi
- feat: Phase 2 File System Tree API ([#23](https://github.com/PxA-Labs/AutoMaintainer/pull/23)) - @purvanshjoshi
- feat: Phase 1 Native AST Codebase Analyzer ([#22](https://github.com/PxA-Labs/AutoMaintainer/pull/22)) - @purvanshjoshi
- feat: Implement Targeted Issue Mode ([#7](https://github.com/PxA-Labs/AutoMaintainer/pull/7)) - @purvanshjoshi

### Web IDE & Developer Experience

- fix: Resolve hardcoded websocket url in terminal ([#46](https://github.com/PxA-Labs/AutoMaintainer/pull/46)) - @purvanshjoshi
- feat: Terminal Context Awareness & Polish (Part 4) ([#45](https://github.com/PxA-Labs/AutoMaintainer/pull/45)) - @purvanshjoshi
- feat: Frontend xterm.js Integration & UI Toggle ([#44](https://github.com/PxA-Labs/AutoMaintainer/pull/44)) - @purvanshjoshi
- feat: Backend PTY Foundation for Interactive Terminal ([#43](https://github.com/PxA-Labs/AutoMaintainer/pull/43)) - @purvanshjoshi
- feat: Upgrade WebIDE to Monaco VS Code Engine ([#41](https://github.com/PxA-Labs/AutoMaintainer/pull/41)) - @purvanshjoshi
- feat: Integrate GitNexus Code Intelligence ([#9](https://github.com/PxA-Labs/AutoMaintainer/pull/9)) - @purvanshjoshi

### Security & Governance

- security(openssf): pin GitHub Action commit SHAs and enforce least-privilege permissions ([#165](https://github.com/PxA-Labs/AutoMaintainer/pull/165)) - @purvanshjoshi
- chore(deps): bump ossf/scorecard-action from 2.4.0 to 2.4.4 ([#154](https://github.com/PxA-Labs/AutoMaintainer/pull/154)) - @dependabot[bot]
- fix(docs): update OpenSSF Scorecard badge and viewer URL ([#145](https://github.com/PxA-Labs/AutoMaintainer/pull/145)) - @purvanshjoshi
- feat(ci): configure OpenSSF Scorecard on-demand dispatch and security status badges ([#144](https://github.com/PxA-Labs/AutoMaintainer/pull/144)) - @purvanshjoshi
- feat(ci): add OpenSSF Scorecard, Gitleaks, Security Audit, and Multi-OS Pytest Matrix ([#136](https://github.com/PxA-Labs/AutoMaintainer/pull/136)) - @purvanshjoshi
- test: fix websocket origin security assertion ([#122](https://github.com/PxA-Labs/AutoMaintainer/pull/122)) - @manyagkarle13
- Fix: Resolved Identified Bugs, Security Vulnerabilities, and Cross-Platform Issues ([#56](https://github.com/PxA-Labs/AutoMaintainer/pull/56)) - @purvanshjoshi
- fix(security): Resolve CodeQL path traversal vulnerabilities ([#47](https://github.com/PxA-Labs/AutoMaintainer/pull/47)) - @purvanshjoshi

### Bug Fixes

- **verification**: Redact test output once, before it is stored, published or prompted ([#703](https://github.com/PxA-Labs/AutoMaintainer/pull/703)) - @purvanshjoshi
- **agents**: Do not retry an Implementer refusal, and fix the test-target wording ([#702](https://github.com/PxA-Labs/AutoMaintainer/pull/702)) - @purvanshjoshi
- **pause**: Stop runs paused before they start and test the spend cap in the adversarial suite ([#690](https://github.com/PxA-Labs/AutoMaintainer/pull/690)) (closes [#686](https://github.com/PxA-Labs/AutoMaintainer/issues/686)) - @purvanshjoshi
- **agents**: Require a passing verification status before merging under MERGE_POLICY=auto ([#678](https://github.com/PxA-Labs/AutoMaintainer/pull/678)) (closes [#674](https://github.com/PxA-Labs/AutoMaintainer/issues/674)) - @purvanshjoshi
- **api**: Reap the GitNexus child on shutdown and log its failures ([#669](https://github.com/PxA-Labs/AutoMaintainer/pull/669)) - @purvanshjoshi
- **deps**: Resolve filelock, cross-spawn, dompurify and minimatch advisories ([#611](https://github.com/PxA-Labs/AutoMaintainer/pull/611)) - @purvanshjoshi
- **trust**: Check trigger actors by GitHub user id, not stored login ([#494](https://github.com/PxA-Labs/AutoMaintainer/pull/494)) (closes [#491](https://github.com/PxA-Labs/AutoMaintainer/issues/491)) - @purvanshjoshi
- **agents**: Only reuse a run issue the run itself opened ([#493](https://github.com/PxA-Labs/AutoMaintainer/pull/493)) (closes [#490](https://github.com/PxA-Labs/AutoMaintainer/issues/490), [#492](https://github.com/PxA-Labs/AutoMaintainer/issues/492)) - @purvanshjoshi
- **engine**: Finish the SDK follow-ups: completed-write cancel race, FakeDB unique index, startup .env, distribution name ([#529](https://github.com/PxA-Labs/AutoMaintainer/pull/529)) (closes [#524](https://github.com/PxA-Labs/AutoMaintainer/issues/524)) - @purvanshjoshi
- **deploy**: Bound the /start worker probe and read REDIS_URL from Render's connectionString ([#512](https://github.com/PxA-Labs/AutoMaintainer/pull/512)) - @purvanshjoshi
- **ide**: Give each user their own view of their IDE working branch ([#507](https://github.com/PxA-Labs/AutoMaintainer/pull/507)) (closes [#505](https://github.com/PxA-Labs/AutoMaintainer/issues/505)) - @purvanshjoshi
- Start the GitHub App install with the Supabase session only ([#509](https://github.com/PxA-Labs/AutoMaintainer/pull/509)) - @purvanshjoshi
- **dashboard**: Label every run error code and stop retrying refused terminal sessions ([#508](https://github.com/PxA-Labs/AutoMaintainer/pull/508)) - @purvanshjoshi
- Keep IDE writes off the default branch and enforce route auth and tenant checks ([#504](https://github.com/PxA-Labs/AutoMaintainer/pull/504)) (closes [#139](https://github.com/PxA-Labs/AutoMaintainer/issues/139), [#210](https://github.com/PxA-Labs/AutoMaintainer/issues/210)) - @purvanshjoshi
- **agents**: Fail runs on clone failure and report missing target issues as INVALID_TARGET_ISSUE ([#497](https://github.com/PxA-Labs/AutoMaintainer/pull/497)) (closes [#138](https://github.com/PxA-Labs/AutoMaintainer/issues/138), [#142](https://github.com/PxA-Labs/AutoMaintainer/issues/142)) - @purvanshjoshi
- **agents**: Require a trusted trigger to auto-merge and check limits before commit ([#489](https://github.com/PxA-Labs/AutoMaintainer/pull/489)) (closes [#488](https://github.com/PxA-Labs/AutoMaintainer/issues/488)) - @purvanshjoshi
- **verification**: Hold test-runner configuration for a human and stop root modules shadowing pytest ([#484](https://github.com/PxA-Labs/AutoMaintainer/pull/484)) - @purvanshjoshi
- **db**: Replace the non-re-runnable schema file with versioned migrations ([#475](https://github.com/PxA-Labs/AutoMaintainer/pull/475)) (closes [#473](https://github.com/PxA-Labs/AutoMaintainer/issues/473)) - @purvanshjoshi
- **workspace**: Key clones by GitHub repository id for agent runs and IDE routes ([#474](https://github.com/PxA-Labs/AutoMaintainer/pull/474)) (closes [#392](https://github.com/PxA-Labs/AutoMaintainer/issues/392)) - @purvanshjoshi
- **db**: Add runs.repo_name and check tenant references in run and IDE policies ([#472](https://github.com/PxA-Labs/AutoMaintainer/pull/472)) - @purvanshjoshi
- **github-app**: Verified installation linking, minimum-permission tokens and tenant isolation hardening ([#466](https://github.com/PxA-Labs/AutoMaintainer/pull/466)) - @purvanshjoshi
- **backend**: Run PyGithub calls off the event loop, fix trace-field logging, harden LocalRunner ([#458](https://github.com/PxA-Labs/AutoMaintainer/pull/458)) - @purvanshjoshi
- **changelog**: Keep earlier entries and stop stacking separators ([#457](https://github.com/PxA-Labs/AutoMaintainer/pull/457)) - @purvanshjoshi
- Add signed GitHub webhook ingestion ([#216](https://github.com/PxA-Labs/AutoMaintainer/pull/216)) (closes [#215](https://github.com/PxA-Labs/AutoMaintainer/issues/215)) - @SriRamkunamsetty
- **dashboard**: Handle selectedRunId reset on new run and guest auth prompt on start ([#247](https://github.com/PxA-Labs/AutoMaintainer/pull/247)) - @purvanshjoshi
- **backend**: Include target host diagnostic in healthz_supabase error response ([#244](https://github.com/PxA-Labs/AutoMaintainer/pull/244)) - @purvanshjoshi
### Deployment & System Stability

- fix(deploy): configure static export out directory for Docker and Vercel ([#164](https://github.com/PxA-Labs/AutoMaintainer/pull/164)) - @purvanshjoshi
- fix(vercel): add root package.json and vercel.json for monorepo auto-detection ([#163](https://github.com/PxA-Labs/AutoMaintainer/pull/163)) - @purvanshjoshi
- fix(vercel): standardize next.config.ts and vercel.json for Vercel deployment ([#162](https://github.com/PxA-Labs/AutoMaintainer/pull/162)) - @purvanshjoshi
- Fix #141: Reset all dashboard states (logs, pipeline, activity, agentStatus) on new agent run ([#149](https://github.com/PxA-Labs/AutoMaintainer/pull/149)) - @rahul05au
- Fix #143: Randomize sandbox repo name in test_fs_api.py to prevent workspace collision ([#147](https://github.com/PxA-Labs/AutoMaintainer/pull/147)) - @rahul05au
- fix: resolve concurrency, token leakage, file descriptor race, and Windows compatibility ([#137](https://github.com/PxA-Labs/AutoMaintainer/pull/137)) - @purvanshjoshi
- Fixes #117: Token count is double-counted in frontend when replaying historical Supabase logs. ([#130](https://github.com/PxA-Labs/AutoMaintainer/pull/130)) - @manyagkarle13
- fix: remove duplicate BaseModel import in main.py ([#129](https://github.com/PxA-Labs/AutoMaintainer/pull/129)) - @gopal-labs
- fix: address codebase findings on ipv6 local loopback, emoji labels, issue categorization, and request timeouts ([#109](https://github.com/PxA-Labs/AutoMaintainer/pull/109)) - @archittmittal
- fix: implement supabase keepalive ping, connection health checks, and dashboard warnings ([#108](https://github.com/PxA-Labs/AutoMaintainer/pull/108)) - @archittmittal
- fix: resolve outdated function signature in test_e2e.py and configure pytest suite ([#107](https://github.com/PxA-Labs/AutoMaintainer/pull/107)) - @archittmittal
- fix: resolve lost websocket logs, missing agent loop cancellation, and webide port mismatch ([#106](https://github.com/PxA-Labs/AutoMaintainer/pull/106)) - @archittmittal
- fix(ci): simplify auto-changelog workflow to prevent duplicate sections ([#70](https://github.com/PxA-Labs/AutoMaintainer/pull/70)) - @purvanshjoshi
- fix(ci): fix auto-changelog workflow to preserve existing content ([#69](https://github.com/PxA-Labs/AutoMaintainer/pull/69)) - @purvanshjoshi
- fix(ci): format backend files with black to resolve lint errors ([#59](https://github.com/PxA-Labs/AutoMaintainer/pull/59)) - @purvanshjoshi
- fix: Resolve infinite LangGraph state duplication bug ([#49](https://github.com/PxA-Labs/AutoMaintainer/pull/49)) - @purvanshjoshi
- fix: resolve critical agent race conditions, task cancellation, and local WebIDE port mismatch ([#39](https://github.com/PxA-Labs/AutoMaintainer/pull/39)) - @archittmittal

### CI/CD, Infrastructure & Deployment

- feat(deploy): add Vercel and Render deployment configs ([#160](https://github.com/PxA-Labs/AutoMaintainer/pull/160)) - @purvanshjoshi
- chore(deps): bump actions/checkout from 4 to 7 ([#156](https://github.com/PxA-Labs/AutoMaintainer/pull/156)) - @dependabot[bot]
- chore(deps): bump actions/setup-node from 4 to 7 ([#153](https://github.com/PxA-Labs/AutoMaintainer/pull/153)) - @dependabot[bot]
- chore(deps): bump actions/setup-python from 5 to 7 ([#151](https://github.com/PxA-Labs/AutoMaintainer/pull/151)) - @dependabot[bot]
- chore(deps): bump github/codeql-action from 4.37.3 to 4.37.6 ([#104](https://github.com/PxA-Labs/AutoMaintainer/pull/104)) - @dependabot[bot]
- chore(deps): bump docker/build-push-action from 5 to 7 ([#99](https://github.com/PxA-Labs/AutoMaintainer/pull/99)) - @dependabot[bot]
- chore(deps): bump actions/setup-python from 5 to 7 ([#97](https://github.com/PxA-Labs/AutoMaintainer/pull/97)) - @dependabot[bot]
- chore(deps): bump actions/first-interaction from 1 to 3 ([#96](https://github.com/PxA-Labs/AutoMaintainer/pull/96)) - @dependabot[bot]
- chore(deps): bump docker/login-action from 3 to 4 ([#95](https://github.com/PxA-Labs/AutoMaintainer/pull/95)) - @dependabot[bot]
- chore(deps): bump release-drafter/release-drafter from 7.6.0 to 7.7.0 ([#94](https://github.com/PxA-Labs/AutoMaintainer/pull/94)) - @dependabot[bot]
- chore(deps): bump docker/setup-buildx-action from 3 to 4 ([#93](https://github.com/PxA-Labs/AutoMaintainer/pull/93)) - @dependabot[bot]
- chore(deps): bump github/codeql-action from 3 to 4.37.3 ([#92](https://github.com/PxA-Labs/AutoMaintainer/pull/92)) - @dependabot[bot]
- chore(deps): bump actions/setup-node from 4 to 7 ([#80](https://github.com/PxA-Labs/AutoMaintainer/pull/80)) - @dependabot[bot]
- chore(deps): bump release-drafter/release-drafter from 6 to 7.6.0 ([#78](https://github.com/PxA-Labs/AutoMaintainer/pull/78)) - @dependabot[bot]
- chore(deps): bump actions/checkout from 4 to 7 ([#77](https://github.com/PxA-Labs/AutoMaintainer/pull/77)) - @dependabot[bot]
- chore(deps): bump docker/metadata-action from 5 to 6 ([#76](https://github.com/PxA-Labs/AutoMaintainer/pull/76)) - @dependabot[bot]
- chore(deps): bump pascalgn/size-label-action from 0.5.1 to 0.5.7 ([#74](https://github.com/PxA-Labs/AutoMaintainer/pull/74)) - @dependabot[bot]
- feat(ci): add auto-updating changelog workflow ([#68](https://github.com/PxA-Labs/AutoMaintainer/pull/68)) - @purvanshjoshi
- ci: Automate GHCR Docker Image Publishing ([#50](https://github.com/PxA-Labs/AutoMaintainer/pull/50)) - @purvanshjoshi

### Documentation & Blueprints

- **research**: Hermes-style autonomy gap analysis and roadmap ([#672](https://github.com/PxA-Labs/AutoMaintainer/pull/672)) - @purvanshjoshi
- **deploy**: Run the backend on one Google Cloud VM ([#667](https://github.com/PxA-Labs/AutoMaintainer/pull/667)) - @purvanshjoshi
- **security**: State the support policy for Python SDK releases ([#565](https://github.com/PxA-Labs/AutoMaintainer/pull/565)) - @purvanshjoshi
- **verification,observability**: Correct the audit backend column, settings, env allowlist, red-team list and label rule ([#575](https://github.com/PxA-Labs/AutoMaintainer/pull/575)) - @purvanshjoshi
- **evals**: Explain how to add end-to-end tasks and Reviewer cases, and how to read a report ([#574](https://github.com/PxA-Labs/AutoMaintainer/pull/574)) - @purvanshjoshi
- **evals**: Rewrite the statistical guidance for comparing Reviewer backends ([#573](https://github.com/PxA-Labs/AutoMaintainer/pull/573)) - @purvanshjoshi
- **evals**: Correct --timeout, silent gates, pooled metrics and the scope of evals.compare ([#572](https://github.com/PxA-Labs/AutoMaintainer/pull/572)) - @purvanshjoshi
- **env**: List the ADK Reviewer and code retrieval settings in backend/.env.example ([#571](https://github.com/PxA-Labs/AutoMaintainer/pull/571)) - @purvanshjoshi
- **readme**: Add an SDK example for the ADK Reviewer and retrieval, and state the full enable rule ([#570](https://github.com/PxA-Labs/AutoMaintainer/pull/570)) - @purvanshjoshi
- **architecture**: Add the non-fatal reviewer error, the transport consequence and new limitations ([#569](https://github.com/PxA-Labs/AutoMaintainer/pull/569)) - @purvanshjoshi
- **adk**: Document operating the ADK Reviewer: prerequisites, checks, rollback, troubleshooting ([#568](https://github.com/PxA-Labs/AutoMaintainer/pull/568)) - @purvanshjoshi
- **adk**: Correct the Reviewer's tool signature, budgets, error event and spike options ([#567](https://github.com/PxA-Labs/AutoMaintainer/pull/567)) - @purvanshjoshi
- **rag**: Correct the fallback cases, egress, batch size and recall options ([#566](https://github.com/PxA-Labs/AutoMaintainer/pull/566)) - @purvanshjoshi
- **contributing**: Describe workflow triggers, stacked PRs and the changelog flow ([#564](https://github.com/PxA-Labs/AutoMaintainer/pull/564)) - @purvanshjoshi
- Install the server extra when running db-migrate ([#563](https://github.com/PxA-Labs/AutoMaintainer/pull/563)) - @purvanshjoshi
- **deploy**: Add a troubleshooting table for the Google Cloud deployment ([#562](https://github.com/PxA-Labs/AutoMaintainer/pull/562)) - @purvanshjoshi
- **deploy**: Document the worker VM as a single point of failure ([#561](https://github.com/PxA-Labs/AutoMaintainer/pull/561)) - @purvanshjoshi
- **deploy**: Document Google Cloud teardown and Terraform state recovery ([#560](https://github.com/PxA-Labs/AutoMaintainer/pull/560)) - @purvanshjoshi
- **deploy**: Add a rollback runbook for the Google Cloud deployment ([#559](https://github.com/PxA-Labs/AutoMaintainer/pull/559)) - @purvanshjoshi
- **deploy**: Add a Google Cloud architecture diagram ([#558](https://github.com/PxA-Labs/AutoMaintainer/pull/558)) - @purvanshjoshi
- **deploy**: Correct the Google Cloud runbook's variables, worker restart and zone ([#557](https://github.com/PxA-Labs/AutoMaintainer/pull/557)) - @purvanshjoshi
- **terraform**: Fix stale runbook references and variable descriptions ([#556](https://github.com/PxA-Labs/AutoMaintainer/pull/556)) - @purvanshjoshi
- Refresh the documentation for the engine, google cloud deployment, rag and sandboxed verification ([#542](https://github.com/PxA-Labs/AutoMaintainer/pull/542)) - @purvanshjoshi
- **readme**: Add a roadmap section ([#528](https://github.com/PxA-Labs/AutoMaintainer/pull/528)) - @purvanshjoshi
- **readme**: Remove the project status banner ([#520](https://github.com/PxA-Labs/AutoMaintainer/pull/520)) - @purvanshjoshi
- Correct stale statements about verification and fix a changelog heading ([#463](https://github.com/PxA-Labs/AutoMaintainer/pull/463)) - @purvanshjoshi
- Describe the system as implemented, retire ISSUES.md, refresh README and SECURITY ([#462](https://github.com/PxA-Labs/AutoMaintainer/pull/462)) (closes [#408](https://github.com/PxA-Labs/AutoMaintainer/issues/408)) - @purvanshjoshi
- **readme**: Add release and changelog section ([#177](https://github.com/PxA-Labs/AutoMaintainer/pull/177)) - @purvanshjoshi
- docs(changelog): update CHANGELOG.md for PR #172 ([#173](https://github.com/PxA-Labs/AutoMaintainer/pull/173)) - @github-actions[bot]
- docs(changelog): update CHANGELOG.md for PR #171 ([#172](https://github.com/PxA-Labs/AutoMaintainer/pull/172)) - @github-actions[bot]
- docs(changelog): update CHANGELOG.md for PR #170 ([#171](https://github.com/PxA-Labs/AutoMaintainer/pull/171)) - @github-actions[bot]
- docs(changelog): update CHANGELOG.md for PR #169 ([#170](https://github.com/PxA-Labs/AutoMaintainer/pull/170)) - @github-actions[bot]
- docs(changelog): update CHANGELOG.md for PR #168 ([#169](https://github.com/PxA-Labs/AutoMaintainer/pull/169)) - @github-actions[bot]
- docs(changelog): update CHANGELOG.md for PR #166 ([#168](https://github.com/PxA-Labs/AutoMaintainer/pull/168)) - @github-actions[bot]
- docs: remove Hugging Face frontmatter and add Vercel/Render deployment guide ([#161](https://github.com/PxA-Labs/AutoMaintainer/pull/161)) - @purvanshjoshi
- docs: Update README with recent architectural features ([#48](https://github.com/PxA-Labs/AutoMaintainer/pull/48)) - @purvanshjoshi

### Dependency Updates & Maintenance

- Remove Google Cloud deployment and GCP-only integrations ([#665](https://github.com/PxA-Labs/AutoMaintainer/pull/665)) - @purvanshjoshi
- **deps**: Bump litellm from 1.115.0 to 1.115.1 in /backend ([#664](https://github.com/PxA-Labs/AutoMaintainer/pull/664)) - @dependabot[bot]
- **deps**: Bump fastapi from 0.168.4 to 0.168.5 in /backend ([#663](https://github.com/PxA-Labs/AutoMaintainer/pull/663)) - @dependabot[bot]
- **deps**: Bump release-drafter/release-drafter from 7.11.0 to 8.0.0 ([#635](https://github.com/PxA-Labs/AutoMaintainer/pull/635)) - @dependabot[bot]
- **deps**: Bump litellm from 1.114.0 to 1.115.0 in /backend ([#661](https://github.com/PxA-Labs/AutoMaintainer/pull/661)) - @dependabot[bot]
- **deps**: Bump langchain from 1.7.0 to 1.7.1 in /backend ([#660](https://github.com/PxA-Labs/AutoMaintainer/pull/660)) - @dependabot[bot]
- **deps**: Bump langchain-core from 1.9.5 to 1.9.6 in /backend ([#659](https://github.com/PxA-Labs/AutoMaintainer/pull/659)) - @dependabot[bot]
- **deps**: Bump fastapi from 0.166.0 to 0.168.4 in /backend ([#658](https://github.com/PxA-Labs/AutoMaintainer/pull/658)) - @dependabot[bot]
- **deps**: Bump supabase from 2.34.1 to 2.34.3 in /backend ([#657](https://github.com/PxA-Labs/AutoMaintainer/pull/657)) - @dependabot[bot]
- **deps**: Bump google-genai from 3.11.0 to 3.12.0 in /backend ([#656](https://github.com/PxA-Labs/AutoMaintainer/pull/656)) - @dependabot[bot]
- **deps**: Bump google-adk from 2.16.1 to 2.17.1 in /backend ([#654](https://github.com/PxA-Labs/AutoMaintainer/pull/654)) - @dependabot[bot]
- **deps**: Bump pyyaml from 6.0.4 to 6.0.5 in /backend ([#651](https://github.com/PxA-Labs/AutoMaintainer/pull/651)) - @dependabot[bot]
- **deps**: Bump langgraph from 1.3.5 to 1.3.6 in /backend ([#650](https://github.com/PxA-Labs/AutoMaintainer/pull/650)) - @dependabot[bot]
- **deps**: Bump lucide-react from 1.93.0 to 1.96.0 in /dashboard ([#649](https://github.com/PxA-Labs/AutoMaintainer/pull/649)) - @dependabot[bot]
- **deps**: Bump @supabase/supabase-js from 2.120.1 to 2.121.0 in /dashboard ([#648](https://github.com/PxA-Labs/AutoMaintainer/pull/648)) - @dependabot[bot]
- **deps-dev**: Bump @playwright/test from 1.66.0 to 1.66.1 in /dashboard ([#647](https://github.com/PxA-Labs/AutoMaintainer/pull/647)) - @dependabot[bot]
- **deps**: Bump google-github-actions/auth from 3.0.0 to 3.1.0 ([#655](https://github.com/PxA-Labs/AutoMaintainer/pull/655)) - @dependabot[bot]
- **deps**: Bump codecov/codecov-action from 7.1.1 to 7.2.0 ([#653](https://github.com/PxA-Labs/AutoMaintainer/pull/653)) - @dependabot[bot]
- **deps**: Bump the nextjs group across 1 directory with 2 updates ([#628](https://github.com/PxA-Labs/AutoMaintainer/pull/628)) - @dependabot[bot]
- **deps**: Bump framer-motion from 15.0.2 to 15.0.3 in /dashboard ([#633](https://github.com/PxA-Labs/AutoMaintainer/pull/633)) - @dependabot[bot]
- **deps**: Bump the codeql-action group with 4 updates ([#629](https://github.com/PxA-Labs/AutoMaintainer/pull/629)) - @dependabot[bot]
- **deps-dev**: Bump @types/react from 19.3.3 to 19.3.4 in /dashboard ([#630](https://github.com/PxA-Labs/AutoMaintainer/pull/630)) - @dependabot[bot]
- **deps**: Bump google-adk from 2.16.0 to 2.16.1 in /backend ([#631](https://github.com/PxA-Labs/AutoMaintainer/pull/631)) - @dependabot[bot]
- **deps**: Bump google-genai from 3.8.0 to 3.11.0 in /backend ([#632](https://github.com/PxA-Labs/AutoMaintainer/pull/632)) - @dependabot[bot]
- **deps**: Bump redis from 8.2.0 to 8.2.1 in /backend ([#634](https://github.com/PxA-Labs/AutoMaintainer/pull/634)) - @dependabot[bot]
- **deps-dev**: Bump jsdom from 31.0.1 to 31.3.0 in /dashboard ([#636](https://github.com/PxA-Labs/AutoMaintainer/pull/636)) - @dependabot[bot]
- **deps**: Bump @supabase/supabase-js from 2.120.0 to 2.120.1 in /dashboard ([#638](https://github.com/PxA-Labs/AutoMaintainer/pull/638)) - @dependabot[bot]
- **deps**: Bump uvicorn from 0.56.0 to 0.58.0 in /backend ([#639](https://github.com/PxA-Labs/AutoMaintainer/pull/639)) - @dependabot[bot]
- **deps-dev**: Bump @types/node from 26.6.11 to 26.6.12 in /dashboard ([#640](https://github.com/PxA-Labs/AutoMaintainer/pull/640)) - @dependabot[bot]
- **deps-dev**: Bump black from 26.10.1 to 26.12.0 in /backend ([#642](https://github.com/PxA-Labs/AutoMaintainer/pull/642)) - @dependabot[bot]
- **deps**: Bump lucide-react from 1.89.0 to 1.93.0 in /dashboard ([#643](https://github.com/PxA-Labs/AutoMaintainer/pull/643)) - @dependabot[bot]
- **deps**: Bump litellm from 1.113.0 to 1.114.0 in /backend ([#644](https://github.com/PxA-Labs/AutoMaintainer/pull/644)) - @dependabot[bot]
- **deps-dev**: Bump @playwright/test from 1.65.2 to 1.66.0 in /dashboard ([#645](https://github.com/PxA-Labs/AutoMaintainer/pull/645)) - @dependabot[bot]
- **deps**: Bump langchain from 1.5.3 to 1.7.0 in /backend ([#637](https://github.com/PxA-Labs/AutoMaintainer/pull/637)) - @dependabot[bot]
- **deps**: Bump lucide-react from 1.86.0 to 1.89.0 in /dashboard ([#615](https://github.com/PxA-Labs/AutoMaintainer/pull/615)) - @dependabot[bot]
- **deps**: Bump cryptography from 51.0.0 to 51.0.1 in /backend ([#625](https://github.com/PxA-Labs/AutoMaintainer/pull/625)) - @dependabot[bot]
- **deps**: Bump langchain from 1.5.2 to 1.5.3 in /backend ([#624](https://github.com/PxA-Labs/AutoMaintainer/pull/624)) - @dependabot[bot]
- **deps**: Bump fastapi from 0.165.0 to 0.166.0 in /backend ([#623](https://github.com/PxA-Labs/AutoMaintainer/pull/623)) - @dependabot[bot]
- **deps**: Bump langgraph from 1.2.25 to 1.3.0 in /backend ([#622](https://github.com/PxA-Labs/AutoMaintainer/pull/622)) - @dependabot[bot]
- **deps**: Bump pygithub from 2.10.0 to 2.11.0 in /backend ([#621](https://github.com/PxA-Labs/AutoMaintainer/pull/621)) - @dependabot[bot]
- **deps**: Bump langchain-core from 1.8.5 to 1.9.3 in /backend ([#620](https://github.com/PxA-Labs/AutoMaintainer/pull/620)) - @dependabot[bot]
- **deps**: Bump litellm from 1.112.0 to 1.113.0 in /backend ([#619](https://github.com/PxA-Labs/AutoMaintainer/pull/619)) - @dependabot[bot]
- **deps**: Bump uvicorn from 0.55.0 to 0.56.0 in /backend ([#618](https://github.com/PxA-Labs/AutoMaintainer/pull/618)) - @dependabot[bot]
- **deps**: Bump google-genai from 3.6.1 to 3.8.0 in /backend ([#616](https://github.com/PxA-Labs/AutoMaintainer/pull/616)) - @dependabot[bot]
- **deps**: Bump framer-motion from 14.14.0 to 15.0.2 in /dashboard ([#617](https://github.com/PxA-Labs/AutoMaintainer/pull/617)) - @dependabot[bot]
- **deps**: Bump the nextjs group in /dashboard with 2 updates ([#613](https://github.com/PxA-Labs/AutoMaintainer/pull/613)) - @dependabot[bot]
- **deps**: Bump the codeql-action group with 4 updates ([#614](https://github.com/PxA-Labs/AutoMaintainer/pull/614)) - @dependabot[bot]
- **deps**: Bump lucide-react from 1.80.0 to 1.86.0 in /dashboard ([#602](https://github.com/PxA-Labs/AutoMaintainer/pull/602)) - @dependabot[bot]
- **deps**: Bump litellm from 1.111.0 to 1.112.0 in /backend ([#610](https://github.com/PxA-Labs/AutoMaintainer/pull/610)) - @dependabot[bot]
- **deps**: Bump uvicorn from 0.54.0 to 0.55.0 in /backend ([#608](https://github.com/PxA-Labs/AutoMaintainer/pull/608)) - @dependabot[bot]
- **deps**: Bump langchain-core from 1.8.4 to 1.8.5 in /backend ([#607](https://github.com/PxA-Labs/AutoMaintainer/pull/607)) - @dependabot[bot]
- **deps**: Bump langgraph from 1.2.24 to 1.2.25 in /backend ([#606](https://github.com/PxA-Labs/AutoMaintainer/pull/606)) - @dependabot[bot]
- **deps**: Bump google-genai from 2.34.0 to 3.6.1 in /backend ([#605](https://github.com/PxA-Labs/AutoMaintainer/pull/605)) - @dependabot[bot]
- **deps**: Bump cryptography from 50.0.2 to 51.0.0 in /backend ([#603](https://github.com/PxA-Labs/AutoMaintainer/pull/603)) - @dependabot[bot]
- **deps-dev**: Bump @playwright/test from 1.65.1 to 1.65.2 in /dashboard ([#604](https://github.com/PxA-Labs/AutoMaintainer/pull/604)) - @dependabot[bot]
- **deps-dev**: Bump @types/node from 26.6.10 to 26.6.11 in /dashboard ([#601](https://github.com/PxA-Labs/AutoMaintainer/pull/601)) - @dependabot[bot]
- **deps**: Bump @supabase/supabase-js from 2.119.2 to 2.120.0 in /dashboard ([#599](https://github.com/PxA-Labs/AutoMaintainer/pull/599)) - @dependabot[bot]
- **deps**: Bump the nextjs group in /dashboard with 2 updates ([#597](https://github.com/PxA-Labs/AutoMaintainer/pull/597)) - @dependabot[bot]
- **deps**: Bump actions/setup-node from 7.1.0 to 7.2.0 ([#600](https://github.com/PxA-Labs/AutoMaintainer/pull/600)) - @dependabot[bot]
- **deps**: Bump astral-sh/setup-uv from 10.4.0 to 10.4.2 ([#598](https://github.com/PxA-Labs/AutoMaintainer/pull/598)) - @dependabot[bot]
- **deps**: Bump redis from 8.1.0 to 8.2.0 in /backend ([#593](https://github.com/PxA-Labs/AutoMaintainer/pull/593)) - @dependabot[bot]
- **deps**: Bump litellm from 1.110.0 to 1.111.0 in /backend ([#592](https://github.com/PxA-Labs/AutoMaintainer/pull/592)) - @dependabot[bot]
- **deps**: Bump pyyaml from 6.0.3 to 6.0.4 in /backend ([#591](https://github.com/PxA-Labs/AutoMaintainer/pull/591)) - @dependabot[bot]
- **deps**: Bump langgraph from 1.2.22 to 1.2.24 in /backend ([#590](https://github.com/PxA-Labs/AutoMaintainer/pull/590)) - @dependabot[bot]
- **deps**: Bump tree-sitter from 0.26.1 to 0.27.0 in /backend ([#589](https://github.com/PxA-Labs/AutoMaintainer/pull/589)) - @dependabot[bot]
- **deps**: Bump google-adk from 2.14.1 to 2.15.1 in /backend ([#588](https://github.com/PxA-Labs/AutoMaintainer/pull/588)) - @dependabot[bot]
- **deps**: Bump pydantic from 2.14.3 to 2.14.4 in /backend ([#587](https://github.com/PxA-Labs/AutoMaintainer/pull/587)) - @dependabot[bot]
- **deps**: Bump langchain from 1.5.1 to 1.5.2 in /backend ([#586](https://github.com/PxA-Labs/AutoMaintainer/pull/586)) - @dependabot[bot]
- **deps-dev**: Bump vitest from 5.1.1 to 5.1.2 in /dashboard ([#585](https://github.com/PxA-Labs/AutoMaintainer/pull/585)) - @dependabot[bot]
- **deps-dev**: Bump @axe-core/playwright from 4.14.0 to 4.14.1 in /dashboard ([#583](https://github.com/PxA-Labs/AutoMaintainer/pull/583)) - @dependabot[bot]
- **deps-dev**: Bump @types/react from 19.3.0 to 19.3.3 in /dashboard ([#582](https://github.com/PxA-Labs/AutoMaintainer/pull/582)) - @dependabot[bot]
- **deps**: Bump @supabase/supabase-js from 2.119.1 to 2.119.2 in /dashboard ([#580](https://github.com/PxA-Labs/AutoMaintainer/pull/580)) - @dependabot[bot]
- **deps-dev**: Bump @types/node from 26.6.6 to 26.6.10 in /dashboard ([#578](https://github.com/PxA-Labs/AutoMaintainer/pull/578)) - @dependabot[bot]
- **deps**: Bump lucide-react from 1.75.0 to 1.80.0 in /dashboard ([#576](https://github.com/PxA-Labs/AutoMaintainer/pull/576)) - @dependabot[bot]
- **deps**: Bump ossf/scorecard-action from 2.5.0 to 2.6.0 ([#584](https://github.com/PxA-Labs/AutoMaintainer/pull/584)) - @dependabot[bot]
- **deps**: Bump amannn/action-semantic-pull-request from 6.1.2 to 6.1.4 ([#581](https://github.com/PxA-Labs/AutoMaintainer/pull/581)) - @dependabot[bot]
- **deps**: Bump the codeql-action group with 4 updates ([#579](https://github.com/PxA-Labs/AutoMaintainer/pull/579)) - @dependabot[bot]
- **deps**: Bump fastapi from 0.162.7 to 0.165.0 in /backend ([#555](https://github.com/PxA-Labs/AutoMaintainer/pull/555)) - @dependabot[bot]
- **deps**: Bump langchain from 1.5.0 to 1.5.1 in /backend ([#554](https://github.com/PxA-Labs/AutoMaintainer/pull/554)) - @dependabot[bot]
- **deps**: Bump litellm from 1.109.1 to 1.110.0 in /backend ([#553](https://github.com/PxA-Labs/AutoMaintainer/pull/553)) - @dependabot[bot]
- **deps**: Bump langgraph from 1.2.21 to 1.2.22 in /backend ([#552](https://github.com/PxA-Labs/AutoMaintainer/pull/552)) - @dependabot[bot]
- **deps**: Bump langchain-groq from 1.1.3 to 1.2.1 in /backend ([#551](https://github.com/PxA-Labs/AutoMaintainer/pull/551)) - @dependabot[bot]
- **deps-dev**: Bump vitest from 5.1.0 to 5.1.1 in /dashboard ([#549](https://github.com/PxA-Labs/AutoMaintainer/pull/549)) - @dependabot[bot]
- **deps-dev**: Bump @playwright/test from 1.65.0 to 1.65.1 in /dashboard ([#548](https://github.com/PxA-Labs/AutoMaintainer/pull/548)) - @dependabot[bot]
- **deps**: Bump @supabase/supabase-js from 2.119.0 to 2.119.1 in /dashboard ([#546](https://github.com/PxA-Labs/AutoMaintainer/pull/546)) - @dependabot[bot]
- **deps**: Bump lucide-react from 1.73.0 to 1.75.0 in /dashboard ([#543](https://github.com/PxA-Labs/AutoMaintainer/pull/543)) - @dependabot[bot]
- **deps**: Bump release-drafter/release-drafter from 7.10.0 to 7.11.0 ([#547](https://github.com/PxA-Labs/AutoMaintainer/pull/547)) - @dependabot[bot]
- **deps**: Bump actions/download-artifact from 7.0.0 to 8.0.2 ([#545](https://github.com/PxA-Labs/AutoMaintainer/pull/545)) - @dependabot[bot]
- **deps**: Bump astral-sh/setup-uv from 10.3.3 to 10.4.0 ([#544](https://github.com/PxA-Labs/AutoMaintainer/pull/544)) - @dependabot[bot]
- **deps**: Add adk and rag extras and the Cloud Monitoring metrics exporter ([#533](https://github.com/PxA-Labs/AutoMaintainer/pull/533)) - @purvanshjoshi
- **deps**: Bump langgraph from 1.2.20 to 1.2.21 in /backend ([#503](https://github.com/PxA-Labs/AutoMaintainer/pull/503)) - @dependabot[bot]
- **deps-dev**: Bump pytest-asyncio from 1.4.1.post1 to 1.5.0 in /backend ([#501](https://github.com/PxA-Labs/AutoMaintainer/pull/501)) - @dependabot[bot]
- **deps**: Bump fastapi from 0.162.5 to 0.162.7 in /backend ([#499](https://github.com/PxA-Labs/AutoMaintainer/pull/499)) - @dependabot[bot]
- **deps-dev**: Bump @playwright/test from 1.64.1 to 1.65.0 in /dashboard ([#498](https://github.com/PxA-Labs/AutoMaintainer/pull/498)) - @dependabot[bot]
- **deps**: Bump actions/first-interaction from 3.0.0 to 3.1.0 ([#502](https://github.com/PxA-Labs/AutoMaintainer/pull/502)) - @dependabot[bot]
- **deps**: Keep mcp on 1.x and drop unused server-only ([#456](https://github.com/PxA-Labs/AutoMaintainer/pull/456)) - @purvanshjoshi
- **deps**: Bump langchain from 1.4.2 to 1.4.3 in /backend ([#305](https://github.com/PxA-Labs/AutoMaintainer/pull/305)) - @dependabot[bot]
- **deps**: Pin backend dependencies for reproducible installs ([#204](https://github.com/PxA-Labs/AutoMaintainer/pull/204)) (closes [#121](https://github.com/PxA-Labs/AutoMaintainer/issues/121)) - @SriRamkunamsetty
- **deps**: Bump actions/setup-python from 5.4.0 to 7.0.0 ([#285](https://github.com/PxA-Labs/AutoMaintainer/pull/285)) - @dependabot[bot]
- **deps**: Bump docker/metadata-action from 5.7.0 to 6.2.0 ([#276](https://github.com/PxA-Labs/AutoMaintainer/pull/276)) - @dependabot[bot]
- **deps**: Bump amannn/action-semantic-pull-request from 5.5.3 to 6.1.1 ([#264](https://github.com/PxA-Labs/AutoMaintainer/pull/264)) - @dependabot[bot]
- **deps-dev**: Bump eslint-config-next from 16.3.3 to 16.3.4 in /dashboard ([#249](https://github.com/PxA-Labs/AutoMaintainer/pull/249)) - @dependabot[bot]
- **deps**: Bump release-drafter/release-drafter from 6.4.0 to 7.7.0 ([#228](https://github.com/PxA-Labs/AutoMaintainer/pull/228)) - @dependabot[bot]
- chore(deps-dev): bump eslint-config-next from 16.3.0 to 16.3.1 in /dashboard ([#155](https://github.com/PxA-Labs/AutoMaintainer/pull/155)) - @dependabot[bot]
- chore(deps): bump next from 16.3.0 to 16.3.1 in /dashboard ([#150](https://github.com/PxA-Labs/AutoMaintainer/pull/150)) - @dependabot[bot]
- chore(deps): bump @supabase/supabase-js from 2.112.1 to 2.112.3 in /dashboard ([#128](https://github.com/PxA-Labs/AutoMaintainer/pull/128)) - @dependabot[bot]
- chore(deps-dev): bump @types/node from 26.1.2 to 26.2.0 in /dashboard ([#127](https://github.com/PxA-Labs/AutoMaintainer/pull/127)) - @dependabot[bot]
- chore(deps): bump framer-motion from 12.42.2 to 13.1.0 in /dashboard ([#126](https://github.com/PxA-Labs/AutoMaintainer/pull/126)) - @dependabot[bot]
- chore(deps): bump lucide-react from 1.28.0 to 1.31.0 in /dashboard ([#125](https://github.com/PxA-Labs/AutoMaintainer/pull/125)) - @dependabot[bot]
- chore(deps): bump lucide-react from 1.27.0 to 1.28.0 in /dashboard ([#103](https://github.com/PxA-Labs/AutoMaintainer/pull/103)) - @dependabot[bot]
- chore(deps): bump next from 16.2.12 to 16.3.0 in /dashboard ([#102](https://github.com/PxA-Labs/AutoMaintainer/pull/102)) - @dependabot[bot]
- chore(deps): bump @supabase/supabase-js from 2.111.0 to 2.112.1 in /dashboard ([#101](https://github.com/PxA-Labs/AutoMaintainer/pull/101)) - @dependabot[bot]
- chore(deps-dev): bump eslint-config-next from 16.2.12 to 16.3.0 in /dashboard ([#98](https://github.com/PxA-Labs/AutoMaintainer/pull/98)) - @dependabot[bot]
- chore(deps): bump lucide-react from 1.17.0 to 1.27.0 in /dashboard ([#91](https://github.com/PxA-Labs/AutoMaintainer/pull/91)) - @dependabot[bot]
- chore(deps): bump @supabase/supabase-js from 2.110.9 to 2.111.0 in /dashboard ([#89](https://github.com/PxA-Labs/AutoMaintainer/pull/89)) - @dependabot[bot]
- chore(deps-dev): bump @tailwindcss/postcss from 4.3.0 to 4.3.3 in /dashboard ([#87](https://github.com/PxA-Labs/AutoMaintainer/pull/87)) - @dependabot[bot]
- chore(deps-dev): bump tailwindcss from 4.3.0 to 4.3.3 in /dashboard ([#85](https://github.com/PxA-Labs/AutoMaintainer/pull/85)) - @dependabot[bot]
- chore(deps): bump framer-motion from 12.40.0 to 12.42.2 in /dashboard ([#83](https://github.com/PxA-Labs/AutoMaintainer/pull/83)) - @dependabot[bot]
- chore(deps): bump @supabase/supabase-js from 2.108.1 to 2.110.9 in /dashboard ([#82](https://github.com/PxA-Labs/AutoMaintainer/pull/82)) - @dependabot[bot]
- chore(deps-dev): bump @types/node from 20.19.41 to 26.1.2 in /dashboard ([#81](https://github.com/PxA-Labs/AutoMaintainer/pull/81)) - @dependabot[bot]
- chore(deps): bump react and @types/react in /dashboard ([#79](https://github.com/PxA-Labs/AutoMaintainer/pull/79)) - @dependabot[bot]
- chore(deps): bump next from 16.2.6 to 16.2.12 in /dashboard ([#75](https://github.com/PxA-Labs/AutoMaintainer/pull/75)) - @dependabot[bot]
- chore(deps-dev): bump eslint-config-next from 16.2.6 to 16.2.12 in /dashboard ([#73](https://github.com/PxA-Labs/AutoMaintainer/pull/73)) - @dependabot[bot]

---

## [1.0.0] - 2026-06-20 - Initial Open Source Release

### Autonomous Multi-Agent Architecture
- **5-Agent Hierarchical Team**: Fully integrated Architect, Visionary, Reviewer, Implementer, and Maintainer agents.
- **LangGraph State Orchestration**: Cyclic state machine managing issue triage, branch generation, code synthesis, iterative verification, and automated PR submission.
- **Llama 3.3-70B Engine via Groq**: Low-latency, high-accuracy inference pipeline for code generation and review.
- **Supabase Realtime Telemetry**: High-throughput pub/sub event stream powering real-time status, activity feeds, and agent logs.
- **GitNexus Code Intelligence**: AST-aware knowledge graph and symbol indexer enabling whole-repo semantic context.
- **Pro Monaco WebIDE**: In-browser VSCode-grade editor with multi-file tabs, syntax highlighting, and interactive terminal (xterm.js).
- **Automated GitHub Integration**: Native issue reading, PR generation, CI verification loops, and automated branch mergers.

---

[Unreleased]: https://github.com/PxA-Labs/AutoMaintainer/compare/v1.1.0...HEAD
[1.1.0]: https://github.com/PxA-Labs/AutoMaintainer/releases/tag/v1.1.0
