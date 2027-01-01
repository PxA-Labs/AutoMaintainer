# ADR 0001: Move the database to Amazon RDS for PostgreSQL and sign-in to Amazon Cognito

- **Status:** Accepted
- **Date:** 2026-12-28 (accepted 2026-12-31)
- **Scope:** database, data access, authentication, realtime log streaming

## Context

Hosting is decided: the dashboard is a static export served by **AWS Amplify Hosting** (#670), and the API, Celery workers and Redis run with docker compose on **one Google Cloud VM** (#667). The goal is to stop using Supabase and keep the data and sign-in on AWS, next to the dashboard. Supabase currently provides four separate services:

| Supabase service | What depends on it today |
|---|---|
| **Postgres** | 14 tables (`organizations`, `organization_members`, `repositories`, `github_installations`, `runs`, `logs`, `usage_events`, `webhook_events`, `verification_results`, `merge_decisions`, `repository_merge_policy_changes`, `ide_sessions`, `code_chunks`, `pause_changes`), 12 migrations in `supabase/migrations/`, 38 row-level security (RLS) policies (11 uses of `auth.uid()` in them and their helper functions), and pgvector (`code_chunks.embedding vector(768)`) |
| **PostgREST client** (`supabase-py`) | 80 `.table(...)` calls and 3 `.rpc(...)` calls across 12 backend files, all with the service-role key |
| **Auth** | GitHub sign-in in the dashboard (17 call sites); the API verifies tokens with `supabase.auth.get_user` (`backend/main.py:309`, `:423`) |
| **Realtime** | Live run logs: `dashboard/src/lib/hooks/use-logs.ts` subscribes to `postgres_changes` on `logs` |

The dashboard also reads four tables **directly from the browser** (`organization_members`, `github_installations`, `repositories`, `logs`), relying on RLS with the user's Supabase token. A browser cannot connect to RDS that way, so those reads have to move behind the API.

All `user_id`-style columns (`organization_members.user_id`, `runs.user_id`, `invited_by`, `changed_by`) hold Supabase user UUIDs with **no foreign key** to `auth.users`. Cognito issues different user identifiers, so each Cognito user must be tied to the existing user id (section 6). The rows themselves keep their ids.

## Decision

### 1. Database: Amazon RDS for PostgreSQL 16 with pgvector

- Use one RDS for PostgreSQL 16 instance, the version CI already tests against (`ci-db.yml`). RDS for PostgreSQL supports the `pgvector` extension, so `code_chunks` and `match_code_chunks` keep working unchanged.
- Keep the schema, the migrations and the existing migration runner (`scripts/db-migrate`) unchanged. The migrations are also applied on Supabase until cutover, and an applied migration cannot be edited. Instead, `scripts/db-migrate/postgres_bootstrap.sql` (#759), run once per database before the migrations, gives plain Postgres what they expect from Supabase:
  - the `anon`, `authenticated` and `service_role` roles (NOLOGIN; `service_role` bypasses RLS) with Supabase's default grants, so the 74 role references and every policy work as written;
  - `auth.uid()` (11 uses), reading `current_setting('app.user_id', true)::uuid`, and an empty `auth.users` stand-in that one unused baseline function needs to compile;
  - two login roles that own nothing: **`automaintainer_api`** connects with `options=-c role=authenticated`, so RLS applies, and **`automaintainer_worker`** connects with `options=-c role=service_role`. The tables are owned by the role that runs the migrations (the RDS master user). Postgres skips RLS for a table's owner, and no migration sets `FORCE ROW LEVEL SECURITY`, so the API must never connect as the owner.
  - The `supabase_realtime` publication the baseline creates is harmless on RDS and unused after section 5. It is removed with the rest of Supabase in phase 5.
- **Network access: only the backend VM, only over TLS.** The backend runs on Google Cloud, outside any AWS network, so RDS cannot sit in a private subnet reachable only by the backend. Instead:
  - the instance is publicly addressable, but its security group allows port 5432 **only from the VM's static external IP**; nothing else can open a connection;
  - TLS is required on the server (`rds.force_ssl = 1`), and the backend connects with `sslmode=verify-full` and the RDS CA bundle;
  - each role has its own generated password, kept in the VM's `backend/.env` (not in the repository);
  - automated backups and deletion protection are on.

  If the backend later moves into AWS, the instance moves to a private subnet and the public address is removed.

### 2. Data access: the API becomes the only database client

- Replace `supabase-py` in the backend with a small data-access module over a plain Postgres driver. `psycopg2-binary` is already in the `server` extra. The 84 table calls and 3 RPC calls move to it, one module at a time.
- Move the dashboard's four direct table reads to new authenticated API endpoints. The dashboard then talks only to the API.

### 3. Tenant isolation

- Authorization in the API stays the primary control. It already exists (`require_repo_write_access`, membership checks, `test_authz.py`).
- RLS stays as defence in depth. Each API request runs in a transaction that first executes `SET LOCAL app.user_id = '<verified user id>'`, so the ported policies still apply. Workers use their own role with the access they need today through the service role.
- The existing RLS test suite (`backend/tests/rls`, run against real Postgres in `ci-db.yml`) builds its database with the bootstrap file (#759), and must pass before cutover. It includes a test that **connects as the API role** and confirms it cannot read another organization's rows; that test fails if the API role ever owns a table.

### 4. Authentication: Amazon Cognito (Amplify Auth)

- The dashboard signs in through Amplify Auth backed by a Cognito user pool. The API verifies Cognito access tokens locally against the user pool's JWKS, replacing `supabase.auth.get_user`.
- **Risk to resolve first: GitHub sign-in.** Cognito federates through OIDC, SAML and a fixed list of social providers. GitHub's OAuth app is not an OpenID Connect provider, so GitHub sign-in through Cognito needs an adapter: a small OIDC wrapper in front of GitHub, or a custom-auth flow. This must be prototyped and confirmed before any auth code changes. If it proves impractical, revisit this part of the decision (for example, keep GitHub sign-in in the API and issue its own session).
- The GitHub App installation flow does not depend on the user's GitHub token. Since #509 it uses the session only, so only identity moves.
- **The GitHub user id must come from a trusted source.** Installation ownership (#451) compares installation owners with the user's GitHub numeric id, read today from Supabase's `identities`, which users cannot edit (`_github_user_id_of`, `backend/main.py`). Under Cognito, that id must come only from the adapter's signed token and be stored in an attribute the app client **cannot write**. Otherwise a user could set another person's id and claim their installation. The installation-claim tests (`backend/test_tenant_tokens.py`) are ported with this change.

### 5. Live logs: polling the API

- The API adds `GET /runs/{id}/logs?after=<created_at>,<id>`, which returns the run's log rows after a cursor. `logs.id` is a random UUID, so the cursor is the pair (`created_at`, `id`), served by the existing `logs(run_id, created_at)` index.
- The dashboard's `use-logs.ts` switches from `postgres_changes` to polling that endpoint alongside the run-status poll it already makes (`use-agent-run.ts`).
- Workers change nothing: they already write log rows.
- Server push (SSE over Redis pub/sub, or Postgres `LISTEN/NOTIFY`) was considered. It needs more code and can drop a line written between the history read and the subscription. A few seconds of polling delay is acceptable at this project's load; revisit only if it is not.

### 6. Moving the data and the users

1. **Keep the existing user ids.** Add a `users` table: `id` (the current UUID), `github_user_id` (unique, from Supabase's `identities`) and `cognito_sub` (unique, empty until first sign-in). Fill `id` and `github_user_id` once from Supabase. No other table's rows change, and no Cognito users are created ahead of time.
2. **At sign-in,** the API looks the user up by `cognito_sub`, else by the trusted GitHub user id (section 4), and stores `cognito_sub` on the first match. A new user gets a new row. (A Cognito user created ahead of time would be a plain password account, and the first GitHub sign-in would create a second, unlinked user.)
3. **Copy the data:** build the schema on RDS from the ported migrations first, then load the rows with `pg_dump --data-only`. A full schema dump would fail to restore, because its policies and functions call `auth.uid()` and RDS has no `auth` schema.
4. Cut over in a maintenance window: stop workers, take the final dump, restore, switch configuration, start workers.
5. Rollback: Supabase stays read-only and untouched for an agreed period (for example two weeks). Rolling back means pointing the configuration back to it.

## Consequences

**Positive**
- Database and sign-in sit on AWS next to the planned hosting.
- The schema, migrations, RLS model and pgvector search survive almost unchanged.
- One data path (the API). The dashboard no longer needs direct database access.

**Negative and risks**
- **Large change.** The backend data layer (14 files), API auth, the dashboard's sign-in and log streaming, and tests all change. This is several PRs, not one.
- **Two clouds.** The backend (Google Cloud) reaches the database (AWS) over the internet. Each query pays a cross-cloud round trip, and outbound data is billed on both sides. That is acceptable at this project's load. The VM needs a **static external IP**, and the database is only as safe as that allow-list and TLS.
- **Amplify Hosting serves only the dashboard.** It cannot run FastAPI, Celery or Redis, which stay on the VM.
- **Cost.** Supabase has a free tier that covers this project today. RDS and Cognito are free only within AWS free-tier limits, and the RDS free tier is time-limited for new accounts. Estimate with the AWS pricing calculator before cutover.
- **GitHub sign-in through Cognito** needs an adapter (section 4).
- **Live logs** arrive by polling, a few seconds late, instead of being pushed by Supabase Realtime.

## Alternatives considered

| Option | Why not chosen |
|---|---|
| **Amplify Data** (AppSync and DynamoDB) | Requires rewriting the data model, tenant isolation (no SQL RLS) and code search (no pgvector). Highest effort and risk. |
| **Aurora PostgreSQL Serverless v2** | Same migration as RDS, but higher minimum cost for a project this size. Can be revisited if load grows. |
| **Postgres in docker compose on the backend VM** | Free and fastest (no network hop), and the migration is the same. Not chosen because the goal is to keep the data on AWS, and backups, upgrades and disk space would be on us. Still the cheapest fallback if RDS cost is a problem. |
| **Keep Supabase** | No migration work and a free tier, but it does not meet the goal of consolidating on AWS. |
| **Keep Supabase Auth, move only the database** | Less change, but it splits identity and data across providers and keeps a Supabase dependency. |

## Implementation plan

Five phases, each tracked by its own issue. Each phase is one or more PRs with their own tests, and the app keeps working on Supabase until phase 5:

1. **Dashboard on Amplify Hosting (#752).** Independent of the database; uses the build settings from #670.
2. **Database on RDS and the backend off `supabase-py` (#753).** Prepare plain Postgres for the unchanged migrations with a bootstrap file (roles, `auth.uid()` from `app.user_id`, login roles; done in #759) and run the RLS suite on it. Then write a data-access module over `psycopg` and move the 12 backend files to it, module by module behind the existing tests. Add API endpoints for the dashboard's four direct reads, and switch the dashboard to them.
3. **Sign-in on Cognito (#754).** Prototype GitHub sign-in through Cognito first (section 4). Then add Amplify Auth in the dashboard and JWKS verification in the API, plus the `users` table and the trusted GitHub-id mapping.
4. **Live logs from the API (#755).** Add the `GET /runs/{id}/logs` cursor endpoint, and poll it in `use-logs.ts`.
5. **Cutover and Supabase removal (#756).** Dry-run the GitHub-id export and the data-only copy against a copy of the data. Then cut over in a maintenance window and keep Supabase read-only for the agreed period. Finally, remove `supabase-py`, `supabase/` and the Supabase settings and docs.

## Open questions

- Which RDS instance class, and what monthly budget? (Estimate with the AWS pricing calculator; the free tier is time-limited.)
- Which GitHub-to-Cognito approach: an OIDC wrapper or custom auth?
- How long does Supabase stay available read-only after cutover?
