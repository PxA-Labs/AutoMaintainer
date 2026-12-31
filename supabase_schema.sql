-- ============================================================================
-- GENERATED FILE - DO NOT EDIT.
-- ============================================================================
-- The migrations in supabase/migrations, concatenated in version order by
--     python scripts/db-migrate schema
-- To change the schema, add a migration there and regenerate this file; CI
-- (.github/workflows/ci-db.yml) fails when it is out of date.
--
-- Prefer applying the migrations themselves (`supabase db push`, or
-- `python scripts/db-migrate up`), which record what was applied; see
-- docs/DEPLOYMENT.md, "Database". This single file is for pasting into the
-- Supabase SQL Editor. Every migration is re-runnable, so running this file
-- again on an existing database adds what is missing and keeps all data.

-- ============================================================================
-- supabase/migrations/20261116000000_baseline.sql
-- ============================================================================

-- ============================================================================
-- AutoMaintainer baseline schema (#473)
-- Multi-tenant SaaS Architecture with RLS, Billing, and GitHub App Support
-- ============================================================================
--
-- The schema as it stood when versioned migrations were introduced: the old
-- single-file supabase_schema.sql, including every block appended to it over
-- time (runs.checkpoint, runs.repo_name, service-role-only github_installations
-- writes, repositories_org_immutable, repository_in_org/run_in_org and the
-- tenant checks in the run and IDE policies).
--
-- Unlike that file it never drops a table, and every statement is guarded
-- (IF NOT EXISTS, OR REPLACE, DROP ... IF EXISTS before CREATE), so it can be
-- applied to:
--   * an empty database (new deployment);
--   * a database built from an earlier multi-tenant supabase_schema.sql
--     (one whose runs and logs tables already have org_id) -- it adds what is
--     missing (columns, functions, policies) and keeps every row. Databases
--     from the pre-multi-tenant schema (runs/logs without org_id) are not
--     supported: their rows have no organization to assign; see
--     docs/DEPLOYMENT.md "Upgrading";
--   * a database it was already applied to (a no-op).
-- Every later migration must keep that property: the RLS suite
-- (backend/tests/rls) applies all migrations a second time and fails if
-- anything errors, changes or loses data.

-- 0. EXTENSIONS
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- ============================================================================
-- 1. ORGANIZATIONS & USERS (Multi-Tenancy Foundation)
-- ============================================================================

CREATE TABLE IF NOT EXISTS organizations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name TEXT NOT NULL,
    slug TEXT UNIQUE NOT NULL,                    -- URL-friendly identifier
    github_org_login TEXT UNIQUE,                 -- GitHub org/user login for webhook routing
    avatar_url TEXT,
    plan TEXT DEFAULT 'free' CHECK (plan IN ('free', 'pro', 'team', 'enterprise')),
    settings JSONB DEFAULT '{}',                  -- Feature flags, limits, preferences
    created_at TIMESTAMPTZ DEFAULT now() NOT NULL,
    updated_at TIMESTAMPTZ DEFAULT now() NOT NULL
);

CREATE INDEX IF NOT EXISTS orgs_slug_idx ON organizations(slug);
CREATE INDEX IF NOT EXISTS orgs_github_login_idx ON organizations(github_org_login);

-- Users are managed by Supabase Auth, but we track org membership here
CREATE TABLE IF NOT EXISTS organization_members (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    user_id UUID NOT NULL,                        -- References auth.users(id)
    role TEXT DEFAULT 'member' CHECK (role IN ('owner', 'admin', 'member', 'viewer')),
    invited_by UUID,                              -- References auth.users(id)
    invited_at TIMESTAMPTZ DEFAULT now(),
    joined_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ DEFAULT now() NOT NULL,
    UNIQUE (org_id, user_id)
);

CREATE INDEX IF NOT EXISTS org_members_user_idx ON organization_members(user_id);
CREATE INDEX IF NOT EXISTS org_members_org_idx ON organization_members(org_id);

-- ============================================================================
-- 2. GITHUB APP INSTALLATIONS (Per-org GitHub integration)
-- ============================================================================

CREATE TABLE IF NOT EXISTS github_installations (
    id BIGINT PRIMARY KEY,                        -- GitHub installation ID
    org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    account_login TEXT NOT NULL,                  -- GitHub org/user login
    account_type TEXT NOT NULL CHECK (account_type IN ('Organization', 'User')),
    account_avatar_url TEXT,
    target_type TEXT NOT NULL CHECK (target_type IN ('Organization', 'User', 'Repository')),
    repository_selection TEXT DEFAULT 'all' CHECK (repository_selection IN ('all', 'selected')),
    permissions JSONB NOT NULL,                   -- GitHub App permissions granted
    events JSONB NOT NULL,                        -- GitHub App events subscribed
    suspended_at TIMESTAMPTZ,                     -- Null = active
    created_at TIMESTAMPTZ DEFAULT now() NOT NULL,
    updated_at TIMESTAMPTZ DEFAULT now() NOT NULL
);

CREATE INDEX IF NOT EXISTS github_installations_org_idx ON github_installations(org_id);
CREATE INDEX IF NOT EXISTS github_installations_account_idx ON github_installations(account_login);

-- ============================================================================
-- 3. REPOSITORIES (Tracked repos per org)
-- ============================================================================

CREATE TABLE IF NOT EXISTS repositories (
    id BIGINT PRIMARY KEY,                        -- GitHub repository ID
    org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    github_installation_id BIGINT NOT NULL REFERENCES github_installations(id) ON DELETE CASCADE,
    full_name TEXT NOT NULL,                      -- owner/repo
    name TEXT NOT NULL,
    owner_login TEXT NOT NULL,
    owner_type TEXT NOT NULL CHECK (owner_type IN ('Organization', 'User')),
    private BOOLEAN DEFAULT false,
    default_branch TEXT DEFAULT 'main',
    description TEXT,
    language TEXT,
    topics JSONB DEFAULT '[]',
    avatar_url TEXT,
    html_url TEXT,
    archived BOOLEAN DEFAULT false,
    disabled BOOLEAN DEFAULT false,
    pushed_at TIMESTAMPTZ,
    synced_at TIMESTAMPTZ DEFAULT now(),
    created_at TIMESTAMPTZ DEFAULT now() NOT NULL,
    updated_at TIMESTAMPTZ DEFAULT now() NOT NULL,
    UNIQUE (org_id, full_name)
);

CREATE INDEX IF NOT EXISTS repos_org_idx ON repositories(org_id);
CREATE INDEX IF NOT EXISTS repos_installation_idx ON repositories(github_installation_id);
CREATE INDEX IF NOT EXISTS repos_full_name_idx ON repositories(full_name);

-- ============================================================================
-- 4. AGENT RUNS (Core execution tracking - now multi-tenant)
-- ============================================================================

CREATE TABLE IF NOT EXISTS runs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    user_id UUID NOT NULL,                        -- Who triggered the run (auth.users)
    repository_id BIGINT NOT NULL REFERENCES repositories(id) ON DELETE CASCADE,
    github_installation_id BIGINT NOT NULL REFERENCES github_installations(id) ON DELETE CASCADE,

    -- Run configuration
    target_issue_number INTEGER,                  -- Optional: target specific issue
    target_branch TEXT,                           -- Optional: target specific branch
    mode TEXT DEFAULT 'autonomous' CHECK (mode IN ('autonomous', 'targeted_issue', 'code_review', 'refactor')),

    -- Execution state
    status TEXT DEFAULT 'queued' CHECK (status IN ('queued', 'running', 'completed', 'failed', 'cancelled', 'awaiting_review')),
    current_agent TEXT CHECK (current_agent IN ('architect', 'visionary', 'reviewer', 'implementer', 'maintainer')),
    iteration INTEGER DEFAULT 0,
    max_iterations INTEGER DEFAULT 3,

    -- Task queue tracking
    celery_task_id TEXT,                          -- Celery task handling this run

    -- GitHub artifacts created
    github_issue_number INTEGER,
    github_pr_number INTEGER,
    github_branch_name TEXT,
    github_commit_sha TEXT,

    -- Results
    result_summary TEXT,
    error_message TEXT,

    -- Timing
    queued_at TIMESTAMPTZ DEFAULT now() NOT NULL,
    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ DEFAULT now() NOT NULL,
    updated_at TIMESTAMPTZ DEFAULT now() NOT NULL
);

CREATE INDEX IF NOT EXISTS runs_org_idx ON runs(org_id);
CREATE INDEX IF NOT EXISTS runs_user_idx ON runs(user_id);
CREATE INDEX IF NOT EXISTS runs_repo_idx ON runs(repository_id);
CREATE INDEX IF NOT EXISTS runs_status_idx ON runs(status);
CREATE INDEX IF NOT EXISTS runs_created_idx ON runs(created_at DESC);

-- Step checkpoints (issue_number, branch_name, pr_number, merge state, ...)
-- written by the agent graph so a redelivered Celery task resumes the run
-- instead of repeating GitHub side effects.
ALTER TABLE runs ADD COLUMN IF NOT EXISTS checkpoint JSONB NOT NULL DEFAULT '{}'::jsonb;

-- "owner/name" of the run's repository, denormalized for the dashboard and
-- the stale-run reaper. POST /start, the agent loop and tasks.py write or
-- read it; without it every /start insert fails.
ALTER TABLE runs ADD COLUMN IF NOT EXISTS repo_name TEXT;

-- ============================================================================
-- 5. AGENT LOGS (Real-time streaming - now multi-tenant)
-- ============================================================================

CREATE TABLE IF NOT EXISTS logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    run_id UUID NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    user_id UUID,                                 -- For user-specific logs (optional)

    agent_name TEXT NOT NULL,
    log_type TEXT DEFAULT 'message' CHECK (log_type IN ('message', 'ui_update', 'tool_call', 'tool_result', 'error', 'metric')),
    message TEXT,
    color TEXT,                                   -- Tailwind color class for UI
    metadata JSONB,                               -- Structured data: {systemHealth, agentStatus, pipeline, activity, ...}

    created_at TIMESTAMPTZ DEFAULT now() NOT NULL
);

CREATE INDEX IF NOT EXISTS logs_run_id_created_idx ON logs(run_id, created_at ASC);
CREATE INDEX IF NOT EXISTS logs_org_created_idx ON logs(org_id, created_at DESC);
CREATE INDEX IF NOT EXISTS logs_type_idx ON logs(log_type);

-- ============================================================================
-- 6. USAGE EVENTS (Billing & Metering)
-- ============================================================================

CREATE TABLE IF NOT EXISTS usage_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    user_id UUID,                                 -- Who triggered (optional)
    run_id UUID REFERENCES runs(id) ON DELETE SET NULL,

    -- Event classification
    event_type TEXT NOT NULL CHECK (event_type IN (
        'agent_run_started',
        'agent_run_completed',
        'agent_run_failed',
        'llm_tokens_consumed',
        'github_api_calls',
        'webhook_received',
        'ide_session_started',
        'ide_session_ended'
    )),

    -- Quantities for billing
    quantity INTEGER DEFAULT 1,
    unit TEXT DEFAULT 'count',                    -- 'count', 'tokens', 'seconds', 'mb'

    -- Cost tracking (in USD cents for precision)
    estimated_cost_cents INTEGER DEFAULT 0,
    actual_cost_cents INTEGER,

    -- Metadata
    metadata JSONB DEFAULT '{}',
    model_used TEXT,                              -- e.g., 'llama-3.3-70b-versatile'
    provider TEXT DEFAULT 'groq',

    created_at TIMESTAMPTZ DEFAULT now() NOT NULL
);

CREATE INDEX IF NOT EXISTS usage_org_created_idx ON usage_events(org_id, created_at DESC);
CREATE INDEX IF NOT EXISTS usage_run_idx ON usage_events(run_id);
CREATE INDEX IF NOT EXISTS usage_type_created_idx ON usage_events(event_type, created_at DESC);

-- Monthly aggregation view for billing
-- security_invoker = true ensures the querying user's RLS policies
-- are enforced on the underlying tables, not the view owner's.
-- DROP + CREATE rather than CREATE OR REPLACE: a view left by an older schema
-- may lack security_invoker or have different columns, which OR REPLACE
-- cannot change. Views hold no data.
DROP VIEW IF EXISTS monthly_usage_summary;
CREATE VIEW monthly_usage_summary
WITH (security_invoker = true) AS
SELECT
    org_id,
    date_trunc('month', created_at) AS month,
    event_type,
    SUM(quantity) AS total_quantity,
    SUM(estimated_cost_cents) AS total_estimated_cost_cents,
    COUNT(DISTINCT run_id) AS runs_count
FROM usage_events
GROUP BY org_id, date_trunc('month', created_at), event_type;

-- ============================================================================
-- 7. WEBHOOK EVENTS (GitHub webhook processing queue)
-- ============================================================================

CREATE TABLE IF NOT EXISTS webhook_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    github_installation_id BIGINT NOT NULL REFERENCES github_installations(id) ON DELETE CASCADE,

    -- GitHub event metadata
    github_delivery_id TEXT NOT NULL,
    event_type TEXT NOT NULL,                     -- e.g., 'pull_request', 'issues', 'push'
    action TEXT,                                  -- e.g., 'opened', 'closed', 'synchronize'

    -- Payload
    payload JSONB NOT NULL,

    -- Processing state
    status TEXT DEFAULT 'pending' CHECK (status IN ('pending', 'processing', 'completed', 'failed', 'ignored')),
    error_message TEXT,
    retry_count INTEGER DEFAULT 0,
    max_retries INTEGER DEFAULT 3,

    -- Timing
    received_at TIMESTAMPTZ DEFAULT now() NOT NULL,
    processed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ DEFAULT now() NOT NULL
);

CREATE INDEX IF NOT EXISTS webhook_org_received_idx ON webhook_events(org_id, received_at DESC);
CREATE INDEX IF NOT EXISTS webhook_status_idx ON webhook_events(status);
CREATE INDEX IF NOT EXISTS webhook_delivery_idx ON webhook_events(github_delivery_id);
CREATE UNIQUE INDEX IF NOT EXISTS webhook_dedup_idx ON webhook_events(github_delivery_id) WHERE status != 'ignored';

-- ============================================================================
-- 8. IDE SESSIONS (WebIDE collaboration tracking)
-- ============================================================================

CREATE TABLE IF NOT EXISTS ide_sessions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    user_id UUID NOT NULL,
    run_id UUID REFERENCES runs(id) ON DELETE SET NULL,
    repository_id BIGINT REFERENCES repositories(id) ON DELETE SET NULL,

    -- Session state
    status TEXT DEFAULT 'active' CHECK (status IN ('active', 'idle', 'ended')),
    current_branch TEXT,
    staged_changes JSONB DEFAULT '{}',            -- File path -> content for preview

    -- Timing
    started_at TIMESTAMPTZ DEFAULT now() NOT NULL,
    last_activity_at TIMESTAMPTZ DEFAULT now() NOT NULL,
    ended_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ DEFAULT now() NOT NULL
);

CREATE INDEX IF NOT EXISTS ide_sessions_org_user_idx ON ide_sessions(org_id, user_id);
CREATE INDEX IF NOT EXISTS ide_sessions_run_idx ON ide_sessions(run_id);
CREATE INDEX IF NOT EXISTS ide_sessions_status_idx ON ide_sessions(status);

-- ============================================================================
-- 9. ROW LEVEL SECURITY (RLS) POLICIES
-- ============================================================================

-- Enable RLS on all tables
ALTER TABLE organizations ENABLE ROW LEVEL SECURITY;
ALTER TABLE organization_members ENABLE ROW LEVEL SECURITY;
ALTER TABLE github_installations ENABLE ROW LEVEL SECURITY;
ALTER TABLE repositories ENABLE ROW LEVEL SECURITY;
ALTER TABLE runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE usage_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE webhook_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE ide_sessions ENABLE ROW LEVEL SECURITY;

-- Helper function: current user's org membership
-- SECURITY DEFINER so these helpers read organization_members directly
-- without re-triggering its RLS policies (prevents SQLSTATE 42P17
-- infinite-recursion errors on policy evaluation).
CREATE OR REPLACE FUNCTION current_user_org_ids()
RETURNS UUID[] LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, auth AS $$
    SELECT array_agg(org_id)
    FROM organization_members
    WHERE user_id = auth.uid() AND joined_at IS NOT NULL;
$$;

-- Helper: the repository (and, when given, the installation it is linked
-- through) belongs to org_uuid. SECURITY DEFINER so policies can check rows
-- the caller cannot see (another org's repository must make this false, not
-- be invisible and pass).
CREATE OR REPLACE FUNCTION repository_in_org(repo_id BIGINT, org_uuid UUID, installation_id BIGINT DEFAULT NULL)
RETURNS BOOLEAN LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
    SELECT EXISTS (
        SELECT 1 FROM repositories r
        WHERE r.id = repo_id
          AND r.org_id = org_uuid
          AND (installation_id IS NULL OR r.github_installation_id = installation_id)
    );
$$;

-- Helper: the run belongs to org_uuid (for ide_sessions.run_id).
CREATE OR REPLACE FUNCTION run_in_org(run_uuid UUID, org_uuid UUID)
RETURNS BOOLEAN LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
    SELECT EXISTS (SELECT 1 FROM runs WHERE id = run_uuid AND org_id = org_uuid);
$$;

-- Helper function: user is org admin/owner
CREATE OR REPLACE FUNCTION user_is_org_admin(org_uuid UUID)
RETURNS BOOLEAN LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, auth AS $$
    SELECT EXISTS (
        SELECT 1 FROM organization_members
        WHERE org_id = org_uuid
        AND user_id = auth.uid()
        AND role IN ('owner', 'admin')
        AND joined_at IS NOT NULL
    );
$$;

-- ============================================================================
-- RLS POLICIES
-- ============================================================================
-- Every policy is dropped (if present) and created again, so a re-run or an
-- older database ends up with exactly these definitions.

-- Organizations: users see orgs they're members of
DROP POLICY IF EXISTS "orgs_select_member" ON organizations;
CREATE POLICY "orgs_select_member" ON organizations
    FOR SELECT TO authenticated
    USING (id = ANY(current_user_org_ids()));

DROP POLICY IF EXISTS "orgs_insert_owner" ON organizations;
CREATE POLICY "orgs_insert_owner" ON organizations
    FOR INSERT TO authenticated
    WITH CHECK (true);  -- Any authenticated user can create org (becomes owner via trigger)

DROP POLICY IF EXISTS "orgs_update_admin" ON organizations;
CREATE POLICY "orgs_update_admin" ON organizations
    FOR UPDATE TO authenticated
    USING (user_is_org_admin(id))
    WITH CHECK (user_is_org_admin(id));

-- Organization Members: users see members of their orgs
DROP POLICY IF EXISTS "org_members_select" ON organization_members;
CREATE POLICY "org_members_select" ON organization_members
    FOR SELECT TO authenticated
    USING (org_id = ANY(current_user_org_ids()));

DROP POLICY IF EXISTS "org_members_insert_admin" ON organization_members;
CREATE POLICY "org_members_insert_admin" ON organization_members
    FOR INSERT TO authenticated
    WITH CHECK (user_is_org_admin(org_id));

DROP POLICY IF EXISTS "org_members_update_admin" ON organization_members;
CREATE POLICY "org_members_update_admin" ON organization_members
    FOR UPDATE TO authenticated
    USING (user_is_org_admin(org_id))
    WITH CHECK (user_is_org_admin(org_id));

DROP POLICY IF EXISTS "org_members_delete_admin" ON organization_members;
CREATE POLICY "org_members_delete_admin" ON organization_members
    FOR DELETE TO authenticated
    USING (user_is_org_admin(org_id));

-- GitHub Installations: visible to org members
DROP POLICY IF EXISTS "github_install_select" ON github_installations;
CREATE POLICY "github_install_select" ON github_installations
    FOR SELECT TO authenticated
    USING (org_id = ANY(current_user_org_ids()));

-- Installations are linked only by the backend (service role), after
-- POST /github/installations/claim has verified with GitHub that the caller
-- controls the installation. Client-side insert/update used to be allowed for
-- any org admin, which let one tenant claim another tenant's installation id
-- (and, via repository sync, its repositories). Older databases still have
-- those policies; the first two DROPs remove them.
DROP POLICY IF EXISTS "github_install_insert_admin" ON github_installations;
DROP POLICY IF EXISTS "github_install_update_admin" ON github_installations;

DROP POLICY IF EXISTS "github_install_insert_service" ON github_installations;
CREATE POLICY "github_install_insert_service" ON github_installations
    FOR INSERT TO service_role
    WITH CHECK (true);

DROP POLICY IF EXISTS "github_install_update_service" ON github_installations;
CREATE POLICY "github_install_update_service" ON github_installations
    FOR UPDATE TO service_role
    USING (true);

-- Repositories: visible to org members
DROP POLICY IF EXISTS "repos_select" ON repositories;
CREATE POLICY "repos_select" ON repositories
    FOR SELECT TO authenticated
    USING (org_id = ANY(current_user_org_ids()));

DROP POLICY IF EXISTS "repos_insert_service" ON repositories;
CREATE POLICY "repos_insert_service" ON repositories
    FOR INSERT TO service_role
    WITH CHECK (true);

DROP POLICY IF EXISTS "repos_update_service" ON repositories;
CREATE POLICY "repos_update_service" ON repositories
    FOR UPDATE TO service_role
    USING (true);

-- Runs: users see runs in their orgs
DROP POLICY IF EXISTS "runs_select" ON runs;
CREATE POLICY "runs_select" ON runs
    FOR SELECT TO authenticated
    USING (org_id = ANY(current_user_org_ids()));

-- A run's repository and installation must belong to the run's org, so a
-- member cannot attach another org's repository to a run in their own org.
DROP POLICY IF EXISTS "runs_insert_own" ON runs;
CREATE POLICY "runs_insert_own" ON runs
    FOR INSERT TO authenticated
    WITH CHECK (
        org_id = ANY(current_user_org_ids())
        AND user_id = auth.uid()
        AND repository_in_org(repository_id, org_id, github_installation_id)
    );

DROP POLICY IF EXISTS "runs_update_own" ON runs;
CREATE POLICY "runs_update_own" ON runs
    FOR UPDATE TO authenticated
    USING (org_id = ANY(current_user_org_ids()) AND user_id = auth.uid())
    WITH CHECK (
        org_id = ANY(current_user_org_ids())
        AND repository_in_org(repository_id, org_id, github_installation_id)
    );

-- Service role bypasses all (for backend workers)
DROP POLICY IF EXISTS "runs_service_all" ON runs;
CREATE POLICY "runs_service_all" ON runs
    FOR ALL TO service_role
    USING (true) WITH CHECK (true);

-- Logs: users see logs for runs in their orgs
DROP POLICY IF EXISTS "logs_select" ON logs;
CREATE POLICY "logs_select" ON logs
    FOR SELECT TO authenticated
    USING (org_id = ANY(current_user_org_ids()));

DROP POLICY IF EXISTS "logs_insert_service" ON logs;
CREATE POLICY "logs_insert_service" ON logs
    FOR INSERT TO service_role
    WITH CHECK (true);

-- Usage Events: org admins see all, users see own
DROP POLICY IF EXISTS "usage_select_admin" ON usage_events;
CREATE POLICY "usage_select_admin" ON usage_events
    FOR SELECT TO authenticated
    USING (org_id = ANY(current_user_org_ids()) AND user_is_org_admin(org_id));

DROP POLICY IF EXISTS "usage_select_own" ON usage_events;
CREATE POLICY "usage_select_own" ON usage_events
    FOR SELECT TO authenticated
    USING (user_id = auth.uid());

DROP POLICY IF EXISTS "usage_insert_service" ON usage_events;
CREATE POLICY "usage_insert_service" ON usage_events
    FOR INSERT TO service_role
    WITH CHECK (true);

-- Webhook Events: service role only (internal processing)
DROP POLICY IF EXISTS "webhook_service_all" ON webhook_events;
CREATE POLICY "webhook_service_all" ON webhook_events
    FOR ALL TO service_role
    USING (true) WITH CHECK (true);

-- IDE Sessions: users see own sessions, org admins see all
DROP POLICY IF EXISTS "ide_select_own" ON ide_sessions;
CREATE POLICY "ide_select_own" ON ide_sessions
    FOR SELECT TO authenticated
    USING (user_id = auth.uid());

DROP POLICY IF EXISTS "ide_select_admin" ON ide_sessions;
CREATE POLICY "ide_select_admin" ON ide_sessions
    FOR SELECT TO authenticated
    USING (org_id = ANY(current_user_org_ids()) AND user_is_org_admin(org_id));

-- An IDE session stays in one of the caller's orgs, and its run and
-- repository (when set) belong to that same org.
DROP POLICY IF EXISTS "ide_insert_own" ON ide_sessions;
CREATE POLICY "ide_insert_own" ON ide_sessions
    FOR INSERT TO authenticated
    WITH CHECK (
        user_id = auth.uid()
        AND org_id = ANY(current_user_org_ids())
        AND (repository_id IS NULL OR repository_in_org(repository_id, org_id))
        AND (run_id IS NULL OR run_in_org(run_id, org_id))
    );

DROP POLICY IF EXISTS "ide_update_own" ON ide_sessions;
CREATE POLICY "ide_update_own" ON ide_sessions
    FOR UPDATE TO authenticated
    USING (user_id = auth.uid() AND org_id = ANY(current_user_org_ids()))
    WITH CHECK (
        user_id = auth.uid()
        AND org_id = ANY(current_user_org_ids())
        AND (repository_id IS NULL OR repository_in_org(repository_id, org_id))
        AND (run_id IS NULL OR run_in_org(run_id, org_id))
    );

-- ============================================================================
-- 10. TRIGGERS & FUNCTIONS
-- ============================================================================

-- Auto-update updated_at timestamp
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    NEW.updated_at = now();
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS update_orgs_updated_at ON organizations;
CREATE TRIGGER update_orgs_updated_at BEFORE UPDATE ON organizations
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

DROP TRIGGER IF EXISTS update_github_installations_updated_at ON github_installations;
CREATE TRIGGER update_github_installations_updated_at BEFORE UPDATE ON github_installations
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

DROP TRIGGER IF EXISTS update_repos_updated_at ON repositories;
CREATE TRIGGER update_repos_updated_at BEFORE UPDATE ON repositories
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

DROP TRIGGER IF EXISTS update_runs_updated_at ON runs;
CREATE TRIGGER update_runs_updated_at BEFORE UPDATE ON runs
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

-- A repository never changes organization (epic #412). Repository sync
-- upserts on the GitHub repository id; it checks ownership first, but two
-- syncs of different orgs covering the same repository can both pass that
-- check before either writes. This trigger makes the losing write fail,
-- for the service role too, so a row can never be moved to another tenant
-- by a race (or by any other code path). github_app.sync_installation_
-- repositories recognises the 'repository_org_immutable' message and skips
-- the repository. Moving a repository between orgs deliberately means
-- deleting its row first.
CREATE OR REPLACE FUNCTION prevent_repository_org_change()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.org_id IS DISTINCT FROM OLD.org_id THEN
        RAISE EXCEPTION 'repository_org_immutable: repository % belongs to another organization', OLD.id
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS repositories_org_immutable ON repositories;
CREATE TRIGGER repositories_org_immutable BEFORE UPDATE OF org_id ON repositories
    FOR EACH ROW EXECUTE FUNCTION prevent_repository_org_change();

-- Auto-create organization_members entry when user creates org
CREATE OR REPLACE FUNCTION handle_new_organization()
RETURNS TRIGGER LANGUAGE plpgsql SECURITY DEFINER AS $$
BEGIN
    INSERT INTO organization_members (org_id, user_id, role, joined_at)
    VALUES (NEW.id, auth.uid(), 'owner', now())
    ON CONFLICT (org_id, user_id) DO UPDATE SET role = 'owner', joined_at = now();
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS on_org_created ON organizations;
CREATE TRIGGER on_org_created AFTER INSERT ON organizations
    FOR EACH ROW EXECUTE FUNCTION handle_new_organization();

-- Auto-create organization for new Supabase Auth users (first-time setup)
CREATE OR REPLACE FUNCTION handle_new_user()
RETURNS TRIGGER LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE
    org_slug TEXT;
    org_name TEXT;
BEGIN
    -- Create personal org for user
    org_slug := 'personal-' || substr(NEW.id::text, 1, 8);
    org_name := COALESCE(NEW.raw_user_meta_data->>'full_name', NEW.email, 'User') || '''s Workspace';

    INSERT INTO organizations (name, slug, github_org_login)
    VALUES (org_name, org_slug, NEW.raw_user_meta_data->>'preferred_username')
    ON CONFLICT (slug) DO NOTHING;

    RETURN NEW;
END;
$$;

-- Note: This trigger would be on auth.users, which requires Supabase dashboard setup
-- For now, org creation happens via API endpoint

-- Helper: get a user's display name for a specific org (no email exposure).
-- SECURITY DEFINER so it can read auth.users and organization_members
-- directly, but only when the caller shares the org (enforced by
-- WHERE clause using current_user_org_ids() which is itself SECURITY DEFINER).
CREATE OR REPLACE FUNCTION org_member_display_name(p_user_id UUID, p_org_id UUID)
RETURNS TEXT LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, auth AS $$
    SELECT COALESCE(u.raw_user_meta_data->>'full_name', u.email, 'User')
    FROM auth.users u
    JOIN organization_members om ON om.user_id = u.id
    WHERE om.org_id = p_org_id
      AND om.user_id = p_user_id
      AND om.joined_at IS NOT NULL
      AND p_org_id = ANY(current_user_org_ids());
$$;

-- ============================================================================
-- 11. REALTIME PUBLICATION
-- ============================================================================

-- Add the tables the dashboard subscribes to. The old schema dropped and
-- re-created supabase_realtime, which also removed any table an operator had
-- added to it; this only creates the publication when it is missing and adds
-- the tables that are not in it yet.
DO $$
DECLARE
    t TEXT;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_publication WHERE pubname = 'supabase_realtime') THEN
        CREATE PUBLICATION supabase_realtime;
    END IF;
    IF (SELECT puballtables FROM pg_publication WHERE pubname = 'supabase_realtime') THEN
        RETURN;  -- FOR ALL TABLES already covers them
    END IF;
    FOREACH t IN ARRAY ARRAY['logs', 'runs', 'webhook_events', 'ide_sessions'] LOOP
        IF NOT EXISTS (
            SELECT 1 FROM pg_publication_tables
            WHERE pubname = 'supabase_realtime' AND schemaname = 'public' AND tablename = t
        ) THEN
            EXECUTE format('ALTER PUBLICATION supabase_realtime ADD TABLE public.%I', t);
        END IF;
    END LOOP;
END
$$;

-- ============================================================================
-- 12. HELPER VIEWS FOR ADMIN DASHBOARD
-- ============================================================================

-- Org health overview
DROP VIEW IF EXISTS org_health;
CREATE VIEW org_health
WITH (security_invoker = true) AS
SELECT
    o.id AS org_id,
    o.name AS org_name,
    o.slug,
    o.plan,
    COUNT(DISTINCT om.user_id) AS member_count,
    COUNT(DISTINCT r.id) AS repo_count,
    COUNT(DISTINCT runs.id) FILTER (WHERE runs.status = 'running') AS active_runs,
    COUNT(DISTINCT runs.id) FILTER (WHERE runs.created_at > now() - interval '24 hours') AS runs_24h,
    COUNT(DISTINCT runs.id) FILTER (WHERE runs.status = 'failed' AND runs.created_at > now() - interval '24 hours') AS failed_24h,
    COALESCE(SUM(ue.estimated_cost_cents) FILTER (WHERE ue.created_at > now() - interval '30 days'), 0) / 100.0 AS estimated_cost_30d_usd,
    MAX(runs.created_at) AS last_run_at
FROM organizations o
LEFT JOIN organization_members om ON om.org_id = o.id AND om.joined_at IS NOT NULL
LEFT JOIN repositories r ON r.org_id = o.id
LEFT JOIN runs ON runs.org_id = o.id
LEFT JOIN usage_events ue ON ue.org_id = o.id
GROUP BY o.id, o.name, o.slug, o.plan;

-- Recent runs with details (no email exposure; display name via helper).
-- runs.* is expanded when the view is created, so it must be re-created
-- (not replaced) after columns are added to runs.
DROP VIEW IF EXISTS recent_runs_detailed;
CREATE VIEW recent_runs_detailed
WITH (security_invoker = true) AS
SELECT
    runs.*,
    repos.full_name AS repo_full_name,
    repos.private AS repo_private,
    org_member_display_name(runs.user_id, runs.org_id) AS user_display_name
FROM runs
JOIN repositories repos ON repos.id = runs.repository_id
WHERE runs.created_at > now() - interval '7 days'
ORDER BY runs.created_at DESC;

-- ============================================================================
-- 13. GRANTS FOR SERVICE ROLE (Backend Workers)
-- ============================================================================

GRANT ALL ON ALL TABLES IN SCHEMA public TO service_role;
GRANT ALL ON ALL SEQUENCES IN SCHEMA public TO service_role;
GRANT USAGE ON SCHEMA public TO service_role;

-- ============================================================================
-- supabase/migrations/20261116120000_verification_results.sql
-- ============================================================================

-- ============================================================================
-- Verification audit rows (epic #411)
-- ============================================================================
--
-- One row per verification of an agent change (backend/verification.py,
-- written by agents._verify_and_report through the service-role client). The
-- PR body and the automaintainer/verification commit status show only the
-- latest result; this table keeps every one, including the re-verification a
-- redelivered run does of a head that was already verified (a new test run,
-- so a new row; rows are never deduplicated).
--
-- Written by the backend only: org members can read their organization's
-- rows, nobody but the service role can write them. Not added to the
-- supabase_realtime publication: the dashboard reads results through
-- GET /runs/{run_id}/verifications and does not subscribe to them.
--
-- Re-runnable (IF NOT EXISTS, DROP POLICY IF EXISTS before CREATE).

CREATE TABLE IF NOT EXISTS verification_results (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    run_id UUID REFERENCES runs(id) ON DELETE CASCADE,
    repository_id BIGINT,                         -- GitHub repository id (runs.repository_id)
    repo_name TEXT,                               -- "owner/name" at the time of the run
    pr_number INTEGER,
    head_sha TEXT NOT NULL,                       -- The verified commit ('' when it could not be resolved)
    iteration INTEGER,                            -- Implementer iteration that pushed head_sha

    -- verification.VerificationResult
    status TEXT NOT NULL
        CONSTRAINT verification_results_status_check
        CHECK (status IN ('passed', 'failed', 'error', 'skipped')),
    summary TEXT
        CONSTRAINT verification_results_summary_length
        CHECK (char_length(summary) <= 1000),
    command JSONB                                 -- argv, never a shell string
        CONSTRAINT verification_results_command_is_array
        CHECK (jsonb_typeof(command) = 'array'),
    exit_code INTEGER,
    duration_ms INTEGER,
    -- Last part of the test output, already truncated by the backend
    -- (verification.AUDIT_OUTPUT_TAIL_CHARS); the CHECK keeps the cap.
    output_tail TEXT
        CONSTRAINT verification_results_output_tail_length
        CHECK (char_length(output_tail) <= 4000),
    output_truncated BOOLEAN NOT NULL DEFAULT false,
    backend TEXT,                                 -- 'local' or the SANDBOX_BACKEND factory

    created_at TIMESTAMPTZ DEFAULT now() NOT NULL
);

CREATE INDEX IF NOT EXISTS verification_results_run_idx
    ON verification_results(run_id);
CREATE INDEX IF NOT EXISTS verification_results_org_created_idx
    ON verification_results(org_id, created_at DESC);

ALTER TABLE verification_results ENABLE ROW LEVEL SECURITY;

-- Org members read their organization's rows.
DROP POLICY IF EXISTS "verification_results_select" ON verification_results;
CREATE POLICY "verification_results_select" ON verification_results
    FOR SELECT TO authenticated
    USING (org_id = ANY(current_user_org_ids()));

-- Only the backend writes (as for usage_events and logs). No INSERT, UPDATE
-- or DELETE policy exists for anon or authenticated, so RLS rejects them.
DROP POLICY IF EXISTS "verification_results_insert_service" ON verification_results;
CREATE POLICY "verification_results_insert_service" ON verification_results
    FOR INSERT TO service_role
    WITH CHECK (true);

GRANT ALL ON verification_results TO service_role;

-- ============================================================================
-- supabase/migrations/20261116180000_merge_decisions.sql
-- ============================================================================

-- ============================================================================
-- Merge decision audit rows (epic #411)
-- ============================================================================
--
-- One row per merge decision on an agent PR (backend/merge_audit.py, written
-- by agents.maintainer_node through the service-role client): merged, held
-- open for a human, or not merged. Each Maintainer review of a PR is a
-- decision event, so a run whose Maintainer requests changes and later
-- approves has one row per review. A redelivered run that replays a review
-- from its checkpoint writes nothing; one that has to review again (it
-- crashed before the checkpoint) records the new decision as a new row.
--
-- Written by the backend only: org members can read their organization's
-- rows, nobody but the service role can write them. Not added to the
-- supabase_realtime publication: the dashboard reads decisions through
-- GET /runs/{run_id}/decisions and does not subscribe to them.
--
-- Re-runnable (IF NOT EXISTS, DROP POLICY IF EXISTS before CREATE).

CREATE TABLE IF NOT EXISTS merge_decisions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    run_id UUID REFERENCES runs(id) ON DELETE CASCADE,
    repository_id BIGINT,                         -- GitHub repository id (runs.repository_id)
    repo_name TEXT,                               -- "owner/name" at the time of the run
    pr_number INTEGER,
    head_sha TEXT NOT NULL,                       -- The reviewed head ('' when unknown)
    iteration INTEGER,                            -- Maintainer review iteration

    -- MERGE_POLICY in force when the decision was made.
    policy TEXT NOT NULL
        CONSTRAINT merge_decisions_policy_check
        CHECK (policy IN ('human', 'ci', 'auto')),
    -- merged: merged by AutoMaintainer; held: approved by the Maintainer but
    -- left open for a human; not_merged: rejected by the Maintainer, or
    -- GitHub refused the merge.
    decision TEXT NOT NULL
        CONSTRAINT merge_decisions_decision_check
        CHECK (decision IN ('merged', 'not_merged', 'held')),
    -- agent: the Maintainer's verdict decided (actor_role names it); policy:
    -- the merge policy or a safety gate decided after an approval; human:
    -- reserved for decisions taken by a person (not written by the backend).
    actor TEXT NOT NULL
        CONSTRAINT merge_decisions_actor_check
        CHECK (actor IN ('agent', 'policy', 'human')),
    actor_role TEXT
        CONSTRAINT merge_decisions_actor_role_length
        CHECK (char_length(actor_role) <= 100),
    -- Short reason strings, e.g. "maintainer rejected", "policy human".
    reasons JSONB NOT NULL DEFAULT '[]'::jsonb
        CONSTRAINT merge_decisions_reasons_is_array
        -- CASE, not AND: jsonb_array_length raises on a non-array.
        CHECK (CASE WHEN jsonb_typeof(reasons) = 'array'
                    THEN jsonb_array_length(reasons) <= 20
                    ELSE false END),
    -- Links and ids backing the decision (PR, commit, verification row).
    evidence JSONB NOT NULL DEFAULT '{}'::jsonb
        CONSTRAINT merge_decisions_evidence_is_object
        CHECK (jsonb_typeof(evidence) = 'object'),

    created_at TIMESTAMPTZ DEFAULT now() NOT NULL,

    -- Size caps, kept even if a writer forgets to truncate.
    CONSTRAINT merge_decisions_reasons_size CHECK (char_length(reasons::text) <= 4000),
    CONSTRAINT merge_decisions_evidence_size CHECK (char_length(evidence::text) <= 4000)
);

CREATE INDEX IF NOT EXISTS merge_decisions_run_idx
    ON merge_decisions(run_id);
CREATE INDEX IF NOT EXISTS merge_decisions_org_created_idx
    ON merge_decisions(org_id, created_at DESC);

ALTER TABLE merge_decisions ENABLE ROW LEVEL SECURITY;

-- Org members read their organization's rows.
DROP POLICY IF EXISTS "merge_decisions_select" ON merge_decisions;
CREATE POLICY "merge_decisions_select" ON merge_decisions
    FOR SELECT TO authenticated
    USING (org_id = ANY(current_user_org_ids()));

-- Only the backend writes (as for verification_results). No INSERT, UPDATE
-- or DELETE policy exists for anon or authenticated, so RLS rejects them.
DROP POLICY IF EXISTS "merge_decisions_insert_service" ON merge_decisions;
CREATE POLICY "merge_decisions_insert_service" ON merge_decisions
    FOR INSERT TO service_role
    WITH CHECK (true);

GRANT ALL ON merge_decisions TO service_role;

-- ============================================================================
-- supabase/migrations/20261116220000_repository_merge_policy.sql
-- ============================================================================

-- ============================================================================
-- Per-repository merge policy (epic #411)
-- ============================================================================
--
-- repositories.merge_policy: a repository's own merge policy, or NULL to
-- inherit the deployment's MERGE_POLICY. MERGE_POLICY is the ceiling: the
-- backend uses the stricter of the two (human < ci < auto, see
-- backend/merge_policy.py), so this column can only ever make a repository
-- merge less readily than the operator allowed.
--
-- Written by the backend only (service role), through
-- PUT /repositories/{id}/merge-policy, which allows org owners and admins
-- and refuses a value looser than MERGE_POLICY. Org members read it with the
-- rest of the row (repos_select). repositories has no INSERT/UPDATE/DELETE
-- policy for anon or authenticated, so RLS already rejects their writes; the
-- trigger below also rejects them should such a policy ever be added for
-- other columns.
--
-- Re-runnable (IF NOT EXISTS, a pg_constraint check before ADD CONSTRAINT,
-- CREATE OR REPLACE, DROP TRIGGER IF EXISTS before CREATE).

ALTER TABLE repositories ADD COLUMN IF NOT EXISTS merge_policy TEXT;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'repositories_merge_policy_check'
          AND conrelid = 'public.repositories'::regclass
    ) THEN
        ALTER TABLE repositories ADD CONSTRAINT repositories_merge_policy_check
            CHECK (merge_policy IS NULL OR merge_policy IN ('human', 'ci', 'auto'));
    END IF;
END;
$$;

COMMENT ON COLUMN repositories.merge_policy IS
    'Repository merge policy (human, ci, auto); NULL inherits MERGE_POLICY. '
    'Effective policy = the stricter of this and MERGE_POLICY. Service role writes only.';

-- current_user is the role PostgREST switched to (anon or authenticated for
-- client requests, service_role for the backend); migrations and the SQL
-- editor run as other roles and are allowed.
CREATE OR REPLACE FUNCTION repositories_merge_policy_service_only()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    IF current_user IN ('anon', 'authenticated') AND (
        (TG_OP = 'INSERT' AND NEW.merge_policy IS NOT NULL)
        OR (TG_OP = 'UPDATE' AND NEW.merge_policy IS DISTINCT FROM OLD.merge_policy)
    ) THEN
        RAISE EXCEPTION 'repositories.merge_policy is written by the backend only'
            USING ERRCODE = 'insufficient_privilege';
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS repositories_merge_policy_service_only ON repositories;
CREATE TRIGGER repositories_merge_policy_service_only
    BEFORE INSERT OR UPDATE OF merge_policy ON repositories
    FOR EACH ROW EXECUTE FUNCTION repositories_merge_policy_service_only();

-- ============================================================================
-- supabase/migrations/20261117100000_repository_merge_policy_audit.sql
-- ============================================================================

-- ============================================================================
-- Repository merge policy change audit (epic #411)
-- ============================================================================
--
-- repository_merge_policy_changes: one row per change of
-- repositories.merge_policy made through PUT /repositories/{id}/merge-policy:
-- who changed it (the authenticated Supabase user id, taken server side from
-- the caller's token), when, and the old and new values (NULL = inherit
-- MERGE_POLICY). Read through GET /repositories/{id}/merge-policy/history.
--
-- The policy update and its audit row are written together by
-- set_repository_merge_policy() below, in one transaction: there is never a
-- policy change without its row, or a row without the change. The function
-- takes the actor as an argument because it is called by the backend with
-- the service role, where auth.uid() is NULL. Setting the value the
-- repository already has changes nothing and writes no row.
--
-- Append-only: org members read their organization's rows; anon and
-- authenticated have no INSERT/UPDATE/DELETE policy, so RLS rejects their
-- writes, and a trigger rejects UPDATE from every role. DELETE stays
-- possible for the service role and for ON DELETE CASCADE, so deleting an
-- organization still removes its rows.
--
-- repository_id is the GitHub repository id without a foreign key (as in
-- merge_decisions): the history survives the repositories row being removed
-- and re-synced (the GitHub App uninstalled and installed again).
-- changed_by has no foreign key to auth.users either, so deleting a user
-- does not rewrite or remove the record of what they changed.
--
-- Re-runnable (IF NOT EXISTS, DROP ... IF EXISTS before CREATE, CREATE OR
-- REPLACE).

CREATE TABLE IF NOT EXISTS repository_merge_policy_changes (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    repository_id BIGINT NOT NULL,                -- GitHub repository id (repositories.id)
    -- NULL = inherit MERGE_POLICY.
    old_policy TEXT
        CONSTRAINT repository_merge_policy_changes_old_policy_check
        CHECK (old_policy IS NULL OR old_policy IN ('human', 'ci', 'auto')),
    new_policy TEXT
        CONSTRAINT repository_merge_policy_changes_new_policy_check
        CHECK (new_policy IS NULL OR new_policy IN ('human', 'ci', 'auto')),
    changed_by UUID NOT NULL,                     -- auth.users.id of the caller
    changed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT repository_merge_policy_changes_is_a_change
        CHECK (old_policy IS DISTINCT FROM new_policy)
);

CREATE INDEX IF NOT EXISTS repository_merge_policy_changes_repo_idx
    ON repository_merge_policy_changes(org_id, repository_id, changed_at DESC);

ALTER TABLE repository_merge_policy_changes ENABLE ROW LEVEL SECURITY;

-- Org members read their organization's rows.
DROP POLICY IF EXISTS "repository_merge_policy_changes_select"
    ON repository_merge_policy_changes;
CREATE POLICY "repository_merge_policy_changes_select"
    ON repository_merge_policy_changes
    FOR SELECT TO authenticated
    USING (org_id = ANY(current_user_org_ids()));

-- Only the backend writes. No INSERT, UPDATE or DELETE policy exists for
-- anon or authenticated, so RLS rejects them.
DROP POLICY IF EXISTS "repository_merge_policy_changes_insert_service"
    ON repository_merge_policy_changes;
CREATE POLICY "repository_merge_policy_changes_insert_service"
    ON repository_merge_policy_changes
    FOR INSERT TO service_role
    WITH CHECK (true);

GRANT ALL ON repository_merge_policy_changes TO service_role;

CREATE OR REPLACE FUNCTION repository_merge_policy_changes_append_only()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'repository_merge_policy_changes is append-only'
        USING ERRCODE = 'insufficient_privilege';
END;
$$;

DROP TRIGGER IF EXISTS repository_merge_policy_changes_append_only
    ON repository_merge_policy_changes;
CREATE TRIGGER repository_merge_policy_changes_append_only
    BEFORE UPDATE ON repository_merge_policy_changes
    FOR EACH ROW EXECUTE FUNCTION repository_merge_policy_changes_append_only();

-- Set a repository's merge policy and record the change, atomically.
--
-- Returns the audit row as JSON (id, changed_by, changed_at, old_policy,
-- new_policy), or NULL when the repository already had p_merge_policy (no
-- change, no row). Raises P0002 (no_data_found) when the repository is not
-- in p_org_id, so another org's repository is indistinguishable from a
-- missing one. The row is locked (FOR UPDATE) so concurrent changes are
-- serialised and each row's old_policy is the value it replaced.
--
-- SECURITY INVOKER: it runs with the caller's rights, which only the
-- service role's suffice for (RLS and the merge_policy trigger reject
-- anon/authenticated). EXECUTE is revoked from them as well: the ceiling and
-- the caller's org role are checked by the API, not here.
CREATE OR REPLACE FUNCTION set_repository_merge_policy(
    p_repository_id BIGINT,
    p_org_id UUID,
    p_merge_policy TEXT,
    p_changed_by UUID
)
RETURNS JSONB LANGUAGE plpgsql SECURITY INVOKER SET search_path = public AS $$
DECLARE
    v_old TEXT;
    v_change repository_merge_policy_changes%ROWTYPE;
BEGIN
    IF p_changed_by IS NULL THEN
        RAISE EXCEPTION 'p_changed_by is required'
            USING ERRCODE = 'null_value_not_allowed';
    END IF;

    SELECT merge_policy INTO v_old
    FROM repositories
    WHERE id = p_repository_id AND org_id = p_org_id
    FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'repository not found' USING ERRCODE = 'no_data_found';
    END IF;

    IF v_old IS NOT DISTINCT FROM p_merge_policy THEN
        RETURN NULL;
    END IF;

    UPDATE repositories SET merge_policy = p_merge_policy
    WHERE id = p_repository_id AND org_id = p_org_id;

    INSERT INTO repository_merge_policy_changes
        (org_id, repository_id, old_policy, new_policy, changed_by)
    VALUES (p_org_id, p_repository_id, v_old, p_merge_policy, p_changed_by)
    RETURNING * INTO v_change;

    RETURN jsonb_build_object(
        'id', v_change.id,
        'old_policy', v_change.old_policy,
        'new_policy', v_change.new_policy,
        'changed_by', v_change.changed_by,
        'changed_at', v_change.changed_at
    );
END;
$$;

REVOKE ALL ON FUNCTION set_repository_merge_policy(BIGINT, UUID, TEXT, UUID)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION set_repository_merge_policy(BIGINT, UUID, TEXT, UUID)
    TO service_role;

-- ============================================================================
-- supabase/migrations/20261117140000_run_trigger_and_active_issue.sql
-- ============================================================================

-- ============================================================================
-- Run trigger attribution and one active run per issue (#518)
-- ============================================================================
--
-- 1. Trigger columns. runs.user_id is the AutoMaintainer user the run is
--    attributed to: the caller of POST /start, or the org's first owner for a
--    run started by the issue trigger label (webhook_processor.py), whose
--    adder need not have an AutoMaintainer account. These columns record who
--    actually started the run, as the worker's trust gate (backend/trust.py)
--    sees it:
--      trigger_source     'api' (POST /start) or 'label' (trigger label);
--                         no CHECK, so a new trigger path needs no migration
--      trigger_github_id  numeric GitHub user id (NULL: unknown, e.g. a
--                         /start caller without a linked GitHub identity)
--      trigger_login      GitHub login at the time of the trigger (display
--                         only; logins can change, the id is authoritative)
--    All nullable: rows written before this migration have none. They are
--    informational: the merge decision uses the values the worker receives
--    with the task, not these columns. Members can still insert and update
--    their own runs (runs_insert_own / runs_update_own), so for rows written
--    by a client these values are only as trustworthy as that client.
--    runs.user_id stays NOT NULL: the run RLS policies, the usage rows and
--    recent_runs_detailed.user_display_name all key on it.
--
-- 2. runs_one_active_per_issue: at most one queued, running or
--    awaiting_review run per (repository_id, target_issue_number). Those are
--    the statuses outside backend/tasks.py TERMINAL_RUN_STATUSES (completed,
--    failed, cancelled) and the runs.status CHECK. Runs without a target
--    issue are not constrained. The backend's own "is a run already active?"
--    check and its insert are separate statements; this index makes the rule
--    hold when two inserts race (two webhook deliveries, or /start and a
--    label). The label path records the losing delivery as ignored, /start
--    answers 409 RUN_ALREADY_ACTIVE.
--
--    Existing duplicates would make CREATE UNIQUE INDEX fail and the whole
--    migration roll back, so they are resolved first, in this transaction:
--    per (repository, issue) one active run is kept and every other active
--    one is marked 'cancelled' with an error_message saying why. The kept run
--    is the one furthest along: running first (a worker holds it; the
--    repository lock lets only one run per repository be running), then
--    awaiting_review (its PR exists), then the oldest queued run. A cancelled
--    queued run is skipped when its task is delivered (tasks.py skips runs in
--    a terminal status); a cancelled awaiting_review run leaves its PR open
--    for a human. Skipping the index instead would leave the race open with
--    no signal, and failing the migration would block deploys on data only
--    an operator can fix. Before this release such duplicates could only come
--    from that race or from repeated /start calls for the same issue.
--
-- 3. recent_runs_detailed selects runs.*, which PostgreSQL expands when the
--    view is created; it is re-created (as in the baseline) so it shows the
--    new columns.
--
-- Built without CONCURRENTLY: the runner applies each migration in one
-- transaction, and runs is a small table. Re-runnable (IF NOT EXISTS; the
-- UPDATE finds nothing once the index exists; DROP VIEW IF EXISTS).

ALTER TABLE runs ADD COLUMN IF NOT EXISTS trigger_source TEXT;
ALTER TABLE runs ADD COLUMN IF NOT EXISTS trigger_github_id BIGINT;
ALTER TABLE runs ADD COLUMN IF NOT EXISTS trigger_login TEXT;

WITH ranked AS (
    SELECT
        id,
        row_number() OVER (
            PARTITION BY repository_id, target_issue_number
            ORDER BY
                CASE status
                    WHEN 'running' THEN 0
                    WHEN 'awaiting_review' THEN 1
                    ELSE 2
                END,
                created_at,
                id
        ) AS position
    FROM runs
    WHERE status IN ('queued', 'running', 'awaiting_review')
      AND target_issue_number IS NOT NULL
)
UPDATE runs
SET status = 'cancelled',
    completed_at = COALESCE(runs.completed_at, now()),
    error_message = 'Cancelled by migration 20261117140000: another run for '
        || 'this issue was already queued, running or awaiting review'
FROM ranked
WHERE runs.id = ranked.id
  AND ranked.position > 1;

CREATE UNIQUE INDEX IF NOT EXISTS runs_one_active_per_issue
    ON runs(repository_id, target_issue_number)
    WHERE status IN ('queued', 'running', 'awaiting_review')
      AND target_issue_number IS NOT NULL;

DROP VIEW IF EXISTS recent_runs_detailed;
CREATE VIEW recent_runs_detailed
WITH (security_invoker = true) AS
SELECT
    runs.*,
    repos.full_name AS repo_full_name,
    repos.private AS repo_private,
    org_member_display_name(runs.user_id, runs.org_id) AS user_display_name
FROM runs
JOIN repositories repos ON repos.id = runs.repository_id
WHERE runs.created_at > now() - interval '7 days'
ORDER BY runs.created_at DESC;

GRANT ALL ON recent_runs_detailed TO service_role;

-- ============================================================================
-- supabase/migrations/20261118120000_code_chunks_pgvector.sql
-- ============================================================================

-- ============================================================================
-- Code chunks with pgvector embeddings for retrieval (#526)
-- ============================================================================
--
-- code_chunks: one row per function, method or class (or whole small file)
-- of a repository at one commit, with its embedding. Written by the
-- rag_tasks indexing task with the service role and read through
-- match_code_chunks(). See docs/RAG.md.
--
-- Embeddings are Vertex AI text-embedding-005 vectors: 768 dimensions,
-- compared by cosine distance, hence the HNSW index with vector_cosine_ops.
--
-- The vector extension goes in the "extensions" schema, as Supabase
-- recommends, so its types, functions and operators are not exposed through
-- PostgREST from "public". Everything below names them schema-qualified.
-- (A project that already installed vector in "public" keeps it there:
-- CREATE EXTENSION IF NOT EXISTS does not move it, and the qualified names
-- below then fail loudly; move it with ALTER EXTENSION vector SET SCHEMA
-- extensions.)
--
-- Tenancy: org members read their organization's rows (the same
-- current_user_org_ids() helper as every org table); anon and authenticated
-- have no INSERT/UPDATE/DELETE policy, so only the service role writes. Chunks are copies of customer code, so they are
-- removed with their repository (ON DELETE CASCADE) and their organization.
--
-- Re-runnable (IF NOT EXISTS, DROP ... IF EXISTS before CREATE, CREATE OR
-- REPLACE).

CREATE SCHEMA IF NOT EXISTS extensions;
GRANT USAGE ON SCHEMA extensions TO anon, authenticated, service_role;
CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA extensions;

CREATE TABLE IF NOT EXISTS code_chunks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    repository_id BIGINT NOT NULL REFERENCES repositories(id) ON DELETE CASCADE,
    commit_sha TEXT NOT NULL,
    path TEXT NOT NULL,                           -- repository-relative, POSIX
    symbol TEXT,                                  -- e.g. "Queue.add"; NULL for a whole file
    start_line INTEGER NOT NULL CHECK (start_line >= 1),
    end_line INTEGER NOT NULL,
    content TEXT NOT NULL,
    content_sha TEXT NOT NULL,                    -- sha256 (hex) of path, symbol, content
    embedding extensions.vector(768) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT code_chunks_lines_check CHECK (end_line >= start_line),
    CONSTRAINT code_chunks_unique_chunk
        UNIQUE (repository_id, commit_sha, path, start_line, content_sha)
);

CREATE INDEX IF NOT EXISTS code_chunks_org_repo_idx
    ON code_chunks(org_id, repository_id, commit_sha);
-- Unchanged-content lookups when re-indexing a new commit.
CREATE INDEX IF NOT EXISTS code_chunks_repo_content_idx
    ON code_chunks(repository_id, content_sha);
CREATE INDEX IF NOT EXISTS code_chunks_embedding_hnsw_idx
    ON code_chunks USING hnsw (embedding extensions.vector_cosine_ops);

ALTER TABLE code_chunks ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "code_chunks_select" ON code_chunks;
CREATE POLICY "code_chunks_select" ON code_chunks
    FOR SELECT TO authenticated
    USING (org_id = ANY(current_user_org_ids()));

-- Only the backend writes. No INSERT, UPDATE or DELETE policy exists for
-- anon or authenticated, so RLS rejects their inserts and their updates and
-- deletes match no row (the pattern of every service-written table).
GRANT ALL ON code_chunks TO service_role;

-- The k chunks of one repository nearest to p_query_embedding.
--
-- SECURITY INVOKER: an org member calling it through PostgREST sees only
-- what the RLS policy above lets them see; the backend calls it with the
-- service role, which bypasses RLS, so the function filters by org AND
-- repository itself and never returns another tenant's code. k is clamped
-- to 0..50. similarity = 1 - cosine distance. search_path is empty (the
-- Supabase linter's recommendation): every object in the body is
-- schema-qualified, so a caller's search_path cannot shadow any of them.
--
-- The HNSW index is searched first and filtered after, so with many
-- repositories in one table fewer than k rows can come back (pgvector's
-- hnsw.ef_search, 40 by default, bounds the candidates); see docs/RAG.md.
CREATE OR REPLACE FUNCTION match_code_chunks(
    p_org_id UUID,
    p_repository_id BIGINT,
    p_query_embedding extensions.vector(768),
    p_k INTEGER
)
RETURNS TABLE (
    path TEXT,
    symbol TEXT,
    start_line INTEGER,
    end_line INTEGER,
    content TEXT,
    similarity DOUBLE PRECISION
)
LANGUAGE sql STABLE SECURITY INVOKER SET search_path = '' AS $$
    SELECT c.path, c.symbol, c.start_line, c.end_line, c.content,
           1 - (c.embedding OPERATOR(extensions.<=>) p_query_embedding)
    FROM public.code_chunks c
    WHERE c.org_id = p_org_id
      AND c.repository_id = p_repository_id
    ORDER BY c.embedding OPERATOR(extensions.<=>) p_query_embedding
    LIMIT LEAST(GREATEST(COALESCE(p_k, 0), 0), 50)
$$;

REVOKE ALL ON FUNCTION match_code_chunks(UUID, BIGINT, extensions.vector, INTEGER)
    FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION match_code_chunks(UUID, BIGINT, extensions.vector, INTEGER)
    TO authenticated, service_role;

-- ============================================================================
-- supabase/migrations/20261118183000_code_chunks_org_transfer.sql
-- ============================================================================

-- ============================================================================
-- Code chunks follow their repository's organization (#526)
-- ============================================================================
--
-- code_chunks.org_id is a copy of repositories.org_id taken when a chunk is
-- indexed, and RLS reads it. A repository never changes organization in
-- normal operation (repositories_org_immutable rejects the UPDATE; a move
-- deletes the row, and ON DELETE CASCADE removes its chunks). But if an
-- operator moves one deliberately (disabling that trigger), or the indexer
-- read the organization just before such a move, the copy would go stale and
-- the old organization's members would keep reading the code.
--
-- This makes the copy impossible to get wrong: a composite foreign key from
-- code_chunks (repository_id, org_id) to repositories (id, org_id) with
--   ON UPDATE CASCADE  - when a repository row moves to another org, its
--                        chunks move with it in the same statement (they
--                        are the repository's code, now owned by the new
--                        org; the old org can no longer read them);
--   ON DELETE CASCADE  - as before, chunks go with the repository.
-- PostgreSQL implements both with its internal referential-integrity
-- triggers, so no trigger function of our own is needed. An INSERT whose
-- org_id is not its repository's org now fails, which closes the indexer's
-- read-then-write race as well.
--
-- Existing rows whose org_id already disagrees with their repository (left
-- by a move before this migration) are deleted first: the next index run
-- writes them again under the right org. repositories gets a UNIQUE
-- (id, org_id) so it can be referenced; id alone is already its primary key,
-- so this adds an index but changes no rule.
--
-- Re-runnable: the DELETE matches nothing the second time, and each
-- constraint is added only when pg_constraint does not have it yet.

DELETE FROM code_chunks c
USING repositories r
WHERE c.repository_id = r.id
  AND c.org_id IS DISTINCT FROM r.org_id;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'repositories_id_org_key'
          AND conrelid = 'public.repositories'::regclass
    ) THEN
        ALTER TABLE repositories ADD CONSTRAINT repositories_id_org_key
            UNIQUE (id, org_id);
    END IF;
END;
$$;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'code_chunks_repository_org_fkey'
          AND conrelid = 'public.code_chunks'::regclass
    ) THEN
        ALTER TABLE code_chunks ADD CONSTRAINT code_chunks_repository_org_fkey
            FOREIGN KEY (repository_id, org_id)
            REFERENCES repositories (id, org_id)
            ON UPDATE CASCADE ON DELETE CASCADE;
    END IF;
END;
$$;

-- ============================================================================
-- supabase/migrations/20261229120000_pause_controls.sql
-- ============================================================================

-- ============================================================================
-- Pause and merge freeze per repository and organization (#676)
-- ============================================================================
--
-- paused_at (+ paused_by, pause_reason): while set, the repository's (or the
-- organization's) agent runs do not start and make no GitHub write.
-- merges_frozen_at: while set, runs still open pull requests but merge
-- nothing. The backend reads them before every run and every GitHub write
-- (backend/automaintainer/_runtime/pause.py).
--
-- Written by the backend only (service role), through
-- PUT /repositories/{id}/pause and PUT /organizations/pause, which allow org
-- owners and admins. organizations has a direct UPDATE policy for admins
-- (orgs_update_admin), so the trigger below is what keeps a pause from
-- being set or cleared with no audit row.
--
-- pause_changes: one append-only row per change, written together with the
-- change by set_pause_state() in one transaction, as for
-- repository_merge_policy_changes. repository_id NULL means the whole
-- organization. It has no foreign key to repositories (as merge audit does),
-- and changed_by has none to auth.users.
--
-- Re-runnable (IF NOT EXISTS, DROP ... IF EXISTS before CREATE, CREATE OR
-- REPLACE).

ALTER TABLE repositories
    ADD COLUMN IF NOT EXISTS paused_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS paused_by UUID,
    ADD COLUMN IF NOT EXISTS pause_reason TEXT,
    ADD COLUMN IF NOT EXISTS merges_frozen_at TIMESTAMPTZ;

ALTER TABLE organizations
    ADD COLUMN IF NOT EXISTS paused_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS paused_by UUID,
    ADD COLUMN IF NOT EXISTS pause_reason TEXT,
    ADD COLUMN IF NOT EXISTS merges_frozen_at TIMESTAMPTZ;

-- current_user is the role PostgREST switched to (anon or authenticated for
-- client requests, service_role for the backend); migrations and the SQL
-- editor run as other roles and are allowed.
CREATE OR REPLACE FUNCTION pause_columns_service_only()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    IF current_user IN ('anon', 'authenticated') AND (
        (TG_OP = 'INSERT' AND (NEW.paused_at IS NOT NULL
                               OR NEW.merges_frozen_at IS NOT NULL))
        OR (TG_OP = 'UPDATE' AND (
            NEW.paused_at IS DISTINCT FROM OLD.paused_at
            OR NEW.paused_by IS DISTINCT FROM OLD.paused_by
            OR NEW.pause_reason IS DISTINCT FROM OLD.pause_reason
            OR NEW.merges_frozen_at IS DISTINCT FROM OLD.merges_frozen_at))
    ) THEN
        RAISE EXCEPTION 'the pause columns are written by the backend only'
            USING ERRCODE = 'insufficient_privilege';
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS repositories_pause_service_only ON repositories;
CREATE TRIGGER repositories_pause_service_only
    BEFORE INSERT OR UPDATE OF paused_at, paused_by, pause_reason, merges_frozen_at
    ON repositories
    FOR EACH ROW EXECUTE FUNCTION pause_columns_service_only();

DROP TRIGGER IF EXISTS organizations_pause_service_only ON organizations;
CREATE TRIGGER organizations_pause_service_only
    BEFORE INSERT OR UPDATE OF paused_at, paused_by, pause_reason, merges_frozen_at
    ON organizations
    FOR EACH ROW EXECUTE FUNCTION pause_columns_service_only();

CREATE TABLE IF NOT EXISTS pause_changes (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    repository_id BIGINT,                         -- NULL = the whole organization
    action TEXT NOT NULL
        CONSTRAINT pause_changes_action_check
        CHECK (action IN ('pause', 'unpause', 'freeze_merges', 'unfreeze_merges')),
    reason TEXT,
    changed_by UUID NOT NULL,                     -- auth.users.id of the caller
    changed_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS pause_changes_scope_idx
    ON pause_changes(org_id, repository_id, changed_at DESC);

ALTER TABLE pause_changes ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "pause_changes_select" ON pause_changes;
CREATE POLICY "pause_changes_select" ON pause_changes
    FOR SELECT TO authenticated
    USING (org_id = ANY(current_user_org_ids()));

-- Only the backend writes; no policy exists for anon or authenticated.
DROP POLICY IF EXISTS "pause_changes_insert_service" ON pause_changes;
CREATE POLICY "pause_changes_insert_service" ON pause_changes
    FOR INSERT TO service_role
    WITH CHECK (true);

GRANT ALL ON pause_changes TO service_role;

CREATE OR REPLACE FUNCTION pause_changes_append_only()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'pause_changes is append-only'
        USING ERRCODE = 'insufficient_privilege';
END;
$$;

DROP TRIGGER IF EXISTS pause_changes_append_only ON pause_changes;
CREATE TRIGGER pause_changes_append_only
    BEFORE UPDATE ON pause_changes
    FOR EACH ROW EXECUTE FUNCTION pause_changes_append_only();

-- Pause, unpause, freeze or unfreeze merges for a repository (or, with
-- p_repository_id NULL, an organization) and record it, atomically.
--
-- Returns the resulting state as JSON, or NULL when nothing changes (no row
-- written). Raises P0002 (no_data_found) when the repository is not in
-- p_org_id. The row is locked (FOR UPDATE) so concurrent changes serialise.
-- SECURITY INVOKER and EXECUTE for service_role only, as
-- set_repository_merge_policy: the caller's org role is checked by the API.
CREATE OR REPLACE FUNCTION set_pause_state(
    p_org_id UUID,
    p_repository_id BIGINT,
    p_action TEXT,
    p_reason TEXT,
    p_changed_by UUID
)
RETURNS JSONB LANGUAGE plpgsql SECURITY INVOKER SET search_path = public AS $$
DECLARE
    v_paused TIMESTAMPTZ;
    v_frozen TIMESTAMPTZ;
    v_reason TEXT;
    v_by UUID;
BEGIN
    IF p_changed_by IS NULL THEN
        RAISE EXCEPTION 'p_changed_by is required'
            USING ERRCODE = 'null_value_not_allowed';
    END IF;
    IF p_action NOT IN ('pause', 'unpause', 'freeze_merges', 'unfreeze_merges') THEN
        RAISE EXCEPTION 'unknown action %', p_action
            USING ERRCODE = 'invalid_parameter_value';
    END IF;

    IF p_repository_id IS NULL THEN
        SELECT paused_at, merges_frozen_at, pause_reason, paused_by
            INTO v_paused, v_frozen, v_reason, v_by
        FROM organizations WHERE id = p_org_id FOR UPDATE;
    ELSE
        SELECT paused_at, merges_frozen_at, pause_reason, paused_by
            INTO v_paused, v_frozen, v_reason, v_by
        FROM repositories WHERE id = p_repository_id AND org_id = p_org_id
        FOR UPDATE;
    END IF;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'not found' USING ERRCODE = 'no_data_found';
    END IF;

    IF p_action = 'pause' THEN
        IF v_paused IS NOT NULL THEN RETURN NULL; END IF;
        v_paused := now(); v_reason := p_reason; v_by := p_changed_by;
    ELSIF p_action = 'unpause' THEN
        IF v_paused IS NULL THEN RETURN NULL; END IF;
        v_paused := NULL; v_reason := NULL; v_by := NULL;
    ELSIF p_action = 'freeze_merges' THEN
        IF v_frozen IS NOT NULL THEN RETURN NULL; END IF;
        v_frozen := now();
    ELSE
        IF v_frozen IS NULL THEN RETURN NULL; END IF;
        v_frozen := NULL;
    END IF;

    IF p_repository_id IS NULL THEN
        UPDATE organizations
        SET paused_at = v_paused, paused_by = v_by, pause_reason = v_reason,
            merges_frozen_at = v_frozen
        WHERE id = p_org_id;
    ELSE
        UPDATE repositories
        SET paused_at = v_paused, paused_by = v_by, pause_reason = v_reason,
            merges_frozen_at = v_frozen
        WHERE id = p_repository_id AND org_id = p_org_id;
    END IF;

    INSERT INTO pause_changes (org_id, repository_id, action, reason, changed_by)
    VALUES (p_org_id, p_repository_id, p_action, p_reason, p_changed_by);

    RETURN jsonb_build_object(
        'paused_at', v_paused,
        'pause_reason', v_reason,
        'merges_frozen_at', v_frozen
    );
END;
$$;

REVOKE ALL ON FUNCTION set_pause_state(UUID, BIGINT, TEXT, TEXT, UUID)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION set_pause_state(UUID, BIGINT, TEXT, TEXT, UUID)
    TO service_role;

-- ============================================================================
-- supabase/migrations/20261231120000_member_and_run_write_policies.sql
-- ============================================================================

-- ============================================================================
-- Tighten client writes to organization_members and runs
-- ============================================================================
--
-- organization_members: admins could insert an accepted membership for any
-- user (joined_at set, any role), and the backend acts in a user's earliest
-- accepted membership, so a backdated row moved another user into the
-- admin's org. Admins could also edit or remove the owner. Now an admin can
-- only add a pending invite (joined_at NULL, not owner) and remove
-- non-owners; nothing on the client updates memberships. The owner's row is
-- still written by handle_new_organization() (SECURITY DEFINER).
--
-- runs: written only by the backend (service role). A client could insert a
-- run that blocked an issue forever (runs_one_active_per_issue) or edit its
-- own run's status and checkpoint to steer the worker. The dashboard never
-- writes runs, so the client policies go.

DROP POLICY IF EXISTS "org_members_insert_admin" ON organization_members;
CREATE POLICY "org_members_insert_admin" ON organization_members
    FOR INSERT TO authenticated
    WITH CHECK (user_is_org_admin(org_id) AND joined_at IS NULL AND role <> 'owner');

DROP POLICY IF EXISTS "org_members_update_admin" ON organization_members;

DROP POLICY IF EXISTS "org_members_delete_admin" ON organization_members;
CREATE POLICY "org_members_delete_admin" ON organization_members
    FOR DELETE TO authenticated
    USING (user_is_org_admin(org_id) AND role <> 'owner');

DROP POLICY IF EXISTS "runs_insert_own" ON runs;
DROP POLICY IF EXISTS "runs_update_own" ON runs;

-- ============================================================================
-- supabase/migrations/20261231130000_admin_usage_views.sql
-- ============================================================================

-- ============================================================================
-- Admin dashboard views: correct org_health cost, daily usage (#723, #724)
-- ============================================================================
--
-- org_health joined members x repositories x runs x usage_events, so the
-- 30-day cost was summed once per combination (2 members, 3 repos and 10
-- runs turned $1.00 into $60.00) and the join grew with the data. Each
-- column is now its own subquery. Same columns and types, so CREATE OR
-- REPLACE keeps views that depend on it.
--
-- daily_usage_summary: monthly_usage_summary by UTC day, for the admin
-- dashboard's last-30-days chart (GET /admin/metrics).
--
-- Re-runnable (CREATE OR REPLACE).

CREATE OR REPLACE VIEW org_health
WITH (security_invoker = true) AS
SELECT
    o.id AS org_id,
    o.name AS org_name,
    o.slug,
    o.plan,
    (SELECT COUNT(DISTINCT om.user_id) FROM organization_members om
        WHERE om.org_id = o.id AND om.joined_at IS NOT NULL) AS member_count,
    (SELECT COUNT(*) FROM repositories r WHERE r.org_id = o.id) AS repo_count,
    (SELECT COUNT(*) FROM runs
        WHERE runs.org_id = o.id AND runs.status = 'running') AS active_runs,
    (SELECT COUNT(*) FROM runs
        WHERE runs.org_id = o.id AND runs.created_at > now() - interval '24 hours') AS runs_24h,
    (SELECT COUNT(*) FROM runs
        WHERE runs.org_id = o.id AND runs.status = 'failed'
          AND runs.created_at > now() - interval '24 hours') AS failed_24h,
    (SELECT COALESCE(SUM(ue.estimated_cost_cents), 0) FROM usage_events ue
        WHERE ue.org_id = o.id AND ue.created_at > now() - interval '30 days') / 100.0
        AS estimated_cost_30d_usd,
    (SELECT MAX(runs.created_at) FROM runs WHERE runs.org_id = o.id) AS last_run_at
FROM organizations o;

CREATE OR REPLACE VIEW daily_usage_summary
WITH (security_invoker = true) AS
SELECT
    org_id,
    (created_at AT TIME ZONE 'UTC')::date AS day,
    event_type,
    SUM(quantity) AS total_quantity,
    SUM(estimated_cost_cents) AS total_estimated_cost_cents
FROM usage_events
GROUP BY org_id, (created_at AT TIME ZONE 'UTC')::date, event_type;

GRANT ALL ON daily_usage_summary TO service_role;

-- ============================================================================
-- supabase/migrations/20261231140000_drop_handle_new_user.sql
-- ============================================================================

-- ============================================================================
-- Drop handle_new_user() (#731)
-- ============================================================================
--
-- The baseline created it for a trigger on auth.users that was never
-- attached; organizations are created through the API. It was SECURITY
-- DEFINER without a fixed search_path, so it is removed rather than kept.
--
-- Re-runnable (IF EXISTS).

DROP FUNCTION IF EXISTS handle_new_user();
