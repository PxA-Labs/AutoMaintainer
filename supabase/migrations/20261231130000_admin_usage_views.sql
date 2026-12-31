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
