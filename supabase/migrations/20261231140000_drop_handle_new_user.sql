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
