-- PostgreSQL 16 + pgvector initialization for DocFlow
-- Runs once on fresh Postgres volume creation.

CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pgcrypto;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'docflow_app') THEN
        -- Restricted application role: NOT superuser, NOT table owner, NOBYPASSRLS.
        CREATE ROLE docflow_app LOGIN PASSWORD 'docflow_app_password' NOBYPASSRLS NOSUPERUSER NOCREATEDB NOCREATEROLE;
    END IF;
END
$$;

GRANT USAGE ON SCHEMA public TO docflow_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO docflow_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO docflow_app;
