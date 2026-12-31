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
