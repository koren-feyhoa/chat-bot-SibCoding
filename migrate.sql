\set ON_ERROR_STOP on
BEGIN ISOLATION LEVEL READ COMMITTED;
SELECT pg_advisory_xact_lock(553705, 1);
CREATE TABLE IF NOT EXISTS public.schema_migrations (
    version text PRIMARY KEY,
    applied_at timestamptz NOT NULL DEFAULT now()
);
SET LOCAL search_path = public, pg_catalog;
SELECT NOT EXISTS (SELECT FROM schema_migrations WHERE version = '001_create_tables') AS pending \gset
\if :pending
    \ir migrations/001_create_tables.sql
    INSERT INTO schema_migrations(version) VALUES ('001_create_tables');
\endif
SELECT NOT EXISTS (SELECT FROM schema_migrations WHERE version = '002_add_constraints') AS pending \gset
\if :pending
    \ir migrations/002_add_constraints.sql
    INSERT INTO schema_migrations(version) VALUES ('002_add_constraints');
\endif
SELECT NOT EXISTS (SELECT FROM schema_migrations WHERE version = '003_seed_data') AS pending \gset
\if :pending
    \ir migrations/003_seed_data.sql
    INSERT INTO schema_migrations(version) VALUES ('003_seed_data');
\endif
SELECT NOT EXISTS (SELECT FROM schema_migrations WHERE version = '004_create_lab_accounts') AS pending \gset
\if :pending
    \ir migrations/004_create_lab_accounts.sql
    INSERT INTO schema_migrations(version) VALUES ('004_create_lab_accounts');
\endif
SELECT NOT EXISTS (SELECT FROM schema_migrations WHERE version = '005_webhook_outbox') AS pending \gset
\if :pending
    \ir migrations/005_webhook_outbox.sql
    INSERT INTO schema_migrations(version) VALUES ('005_webhook_outbox');
\endif
COMMIT;
