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
