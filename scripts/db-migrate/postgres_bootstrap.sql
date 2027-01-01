-- Prepares a plain PostgreSQL 16 database (Amazon RDS, ADR 0001) for
-- supabase/migrations: the objects Supabase provides and the migrations use.
-- Run it once per database, as the role that runs the migrations and owns the
-- tables (on RDS, the master user), before `scripts/db-migrate up`:
--
--     psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f scripts/db-migrate/postgres_bootstrap.sql
--
-- Idempotent. The RLS tests (backend/tests/rls) build their database with it.
--
-- * anon, authenticated, service_role: the roles the migrations grant to and
--   write policies for. NOLOGIN: nobody connects as them directly.
-- * automaintainer_api: the API logs in as this role and acts as
--   authenticated, so row level security applies. Connect with
--   options='-c role=authenticated', and start each request's transaction
--   with SET LOCAL app.user_id = '<the caller's user id>'.
-- * automaintainer_worker: the workers log in as this role and act as
--   service_role, which bypasses row level security, as the service key
--   does on Supabase. Connect with options='-c role=service_role'.
--   Both login roles are NOINHERIT and own nothing, so without the role
--   option they can read nothing. Give them passwords separately
--   (ALTER ROLE ... PASSWORD, or \password in psql); none are set here.
-- * auth.uid(): the caller's user id, read from app.user_id (NULL if unset),
--   and an empty auth.users (see below).
-- * Supabase's default grants on new objects in public, so row level
--   security is the only thing between a client role and the data, as on
--   Supabase.

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        CREATE ROLE anon NOLOGIN NOINHERIT;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        CREATE ROLE authenticated NOLOGIN NOINHERIT;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
        CREATE ROLE service_role NOLOGIN NOINHERIT BYPASSRLS;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'automaintainer_api') THEN
        CREATE ROLE automaintainer_api LOGIN NOINHERIT;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'automaintainer_worker') THEN
        CREATE ROLE automaintainer_worker LOGIN NOINHERIT;
    END IF;
END
$$;

GRANT authenticated TO automaintainer_api;
GRANT service_role TO automaintainer_worker;

GRANT USAGE ON SCHEMA public TO anon, authenticated, service_role;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT ALL ON TABLES TO anon, authenticated, service_role;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT ALL ON SEQUENCES TO anon, authenticated, service_role;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT EXECUTE ON FUNCTIONS TO anon, authenticated, service_role;

CREATE SCHEMA IF NOT EXISTS auth;
GRANT USAGE ON SCHEMA auth TO anon, authenticated, service_role;

-- Empty stand-in: the baseline's org_member_display_name() reads it, and a
-- SQL function's body must resolve when it is created. Nothing writes it.
CREATE TABLE IF NOT EXISTS auth.users (
    id UUID PRIMARY KEY,
    email TEXT,
    raw_user_meta_data JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE OR REPLACE FUNCTION auth.uid() RETURNS UUID
LANGUAGE sql STABLE AS $$
    SELECT NULLIF(current_setting('app.user_id', true), '')::uuid
$$;

GRANT EXECUTE ON FUNCTION auth.uid() TO anon, authenticated, service_role;
