# ADR 0001: Move the database to Amazon RDS for PostgreSQL and sign-in to Amazon Cognito

- **Status:** Proposed
- **Date:** 2026-12-28
- **Scope:** database, data access, authentication, realtime log streaming

## Context

Hosting is moving to AWS: the dashboard to AWS Amplify, with backend hosting still to be decided. Google Cloud was removed in #665. Supabase currently provides four separate services:

| Supabase service | What depends on it today |
|---|---|
| **Postgres** | 13 tables (`organizations`, `organization_members`, `repositories`, `github_installations`, `runs`, `logs`, `usage_events`, `webhook_events`, `verification_results`, `merge_decisions`, `repository_merge_policy_changes`, `ide_sessions`, `code_chunks`), 8 migrations in `supabase/migrations/`, 34 row-level security (RLS) policies using `auth.uid()`, and pgvector (`code_chunks.embedding vector(768)`) |
| **PostgREST client** (`supabase-py`) | 84 `.table(...)` calls and 3 `.rpc(...)` calls across 14 backend files, all with the service-role key |
| **Auth** | GitHub sign-in in the dashboard (17 call sites); the API verifies tokens with `supabase.auth.get_user` (`backend/main.py:309`, `:423`) |
| **Realtime** | Live run logs: `dashboard/src/lib/hooks/use-logs.ts` subscribes to `postgres_changes` on `logs` |

The dashboard also reads four tables **directly from the browser** (`organization_members`, `github_installations`, `repositories`, `logs`), relying on RLS with the user's Supabase token. A browser cannot connect to RDS that way, so those reads have to move behind the API.

All `user_id`-style columns (`organization_members.user_id`, `runs.user_id`, `invited_by`, `changed_by`) hold Supabase user UUIDs with **no foreign key** to `auth.users`. Cognito issues different user identifiers, so existing rows must be remapped.

## Decision

### 1. Database: Amazon RDS for PostgreSQL 16 with pgvector

- Use one RDS for PostgreSQL 16 instance, the version CI already tests against (`ci-db.yml`). RDS for PostgreSQL supports the `pgvector` extension, so `code_chunks` and `match_code_chunks` keep working unchanged.
- Keep the schema and the existing migration runner (`scripts/db-migrate`). Port only the Supabase-specific objects:
  - Replace `auth.uid()` (11 uses, in policies and the helper functions they call) with an application function, for example `app.current_user_id()`, that reads `current_setting('app.user_id', true)::uuid`.
  - Replace the Supabase roles (`anon`, `authenticated`, `service_role`, 61 references) with two application roles: one for the API, one for the workers.
  - Drop the `supabase_realtime` publication (see section 5) and the commented-out `auth.users` trigger.
- **The database is not publicly reachable.** It lives in a private subnet, and only the backend reaches it. This makes the backend-hosting decision a prerequisite (see "Consequences").

### 2. Data access: the API becomes the only database client

- Replace `supabase-py` in the backend with a small data-access module over a plain Postgres driver. `psycopg2-binary` is already in the `server` extra. The 84 table calls and 3 RPC calls move to it, one module at a time.
- Move the dashboard's four direct table reads to new authenticated API endpoints. The dashboard then talks only to the API.

### 3. Tenant isolation

- Authorization in the API stays the primary control. It already exists (`require_repo_write_access`, membership checks, `test_authz.py`).
- RLS stays as defence in depth. Each API request runs in a transaction that first executes `SET LOCAL app.user_id = '<verified user id>'`, so the ported policies still apply. Workers use their own role with the access they need today through the service role.
- The existing RLS test suite (`backend/tests/rls`, run against real Postgres in `ci-db.yml`) is ported to the new function and roles, and must pass before cutover.

### 4. Authentication: Amazon Cognito (Amplify Auth)

- The dashboard signs in through Amplify Auth backed by a Cognito user pool. The API verifies Cognito access tokens locally against the user pool's JWKS, replacing `supabase.auth.get_user`.
- **Risk to resolve first: GitHub sign-in.** Cognito federates through OIDC, SAML and a fixed list of social providers. GitHub's OAuth app is not an OpenID Connect provider, so GitHub sign-in through Cognito needs an adapter: a small OIDC wrapper in front of GitHub, or a custom-auth flow. This must be prototyped and confirmed before any auth code changes. If it proves impractical, revisit this part of the decision (for example, keep GitHub sign-in in the API and issue its own session).
- The GitHub App installation flow does not depend on the user's GitHub token. Since #509 it uses the session only, so only identity moves.

### 5. Realtime logs: API streaming over Redis pub/sub

- Workers already write log rows and already use Redis. They also publish each log line to a per-run Redis channel.
- The API exposes a server-sent events (SSE) endpoint per run. It sends the stored history from Postgres, then the live lines from Redis. The dashboard's `use-logs.ts` switches from `postgres_changes` to `EventSource`.
- This needs no new service. Postgres `LISTEN/NOTIFY` was considered, but Redis is already the worker-to-API channel.

### 6. Moving the data and the users

1. Map users: for each Supabase user, find or create the Cognito user (matched by GitHub user id, falling back to verified email). Record `supabase_user_id → cognito_sub`.
2. Copy the data: `pg_dump` the `public` schema from Supabase and restore it into RDS. Then rewrite every user-id column through the mapping in one transaction, and apply the ported policies and roles.
3. Cut over in a maintenance window: stop workers, take the final dump, restore, switch configuration, start workers.
4. Rollback: Supabase stays read-only and untouched for an agreed period (for example two weeks). Rolling back means pointing the configuration back to it.

## Consequences

**Positive**
- Database and sign-in sit on AWS next to the planned hosting.
- The schema, migrations, RLS model and pgvector search survive almost unchanged.
- One data path (the API). The dashboard no longer needs direct database access.

**Negative and risks**
- **Large change.** The backend data layer (14 files), API auth, the dashboard's sign-in and log streaming, and tests all change. This is several PRs, not one.
- **Backend hosting becomes a blocker.** RDS should stay private, so the API and workers must run inside the same AWS network. Amplify Hosting serves the dashboard but cannot run FastAPI, Celery or Redis. Options include App Runner, ECS on Fargate and EC2, each with its own cost.
- **Cost.** Supabase has a free tier that covers this project today. RDS and Cognito are free only within AWS free-tier limits, and the RDS free tier is time-limited for new accounts. Estimate with the AWS pricing calculator before cutover.
- **GitHub sign-in through Cognito** needs an adapter (section 4).
- **Realtime** now depends on the API being up, where Supabase Realtime was a separate service.

## Alternatives considered

| Option | Why not chosen |
|---|---|
| **Amplify Data** (AppSync and DynamoDB) | Requires rewriting the data model, tenant isolation (no SQL RLS) and code search (no pgvector). Highest effort and risk. |
| **Aurora PostgreSQL Serverless v2** | Same migration as RDS, but higher minimum cost for a project this size. Can be revisited if load grows. |
| **Keep Supabase** | No migration work and a free tier, but it does not meet the goal of consolidating on AWS. |
| **Keep Supabase Auth, move only the database** | Less change, but it splits identity and data across providers and keeps a Supabase dependency. |

## Implementation plan

Each step is its own PR with its own tests:

1. **Prototype GitHub sign-in through Cognito** (section 4) and decide the backend hosting. Both are prerequisites.
2. **Port the schema:** an `app.current_user_id()` function, application roles, no Supabase objects. Run the RLS suite against plain Postgres 16 with pgvector.
3. **Backend data-access module,** then migrate the 14 files from `supabase-py` to it, module by module behind the existing tests.
4. **API endpoints for the dashboard's four direct reads.** Switch the dashboard to them.
5. **Log streaming:** Redis pub/sub in workers, an SSE endpoint in the API, and `EventSource` in `use-logs.ts`.
6. **Cognito auth:** Amplify Auth in the dashboard and JWKS verification in the API.
7. **User mapping and data-migration scripts,** with a dry run against a copy.
8. **Cutover,** then remove `supabase-py`, `supabase/` and the Supabase settings and docs.

## Open questions

- Which AWS service runs the API, the workers and Redis?
- Which GitHub-to-Cognito approach: an OIDC wrapper or custom auth?
- How long does Supabase stay available read-only after cutover?
