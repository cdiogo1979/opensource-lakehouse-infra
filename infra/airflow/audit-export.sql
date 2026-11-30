-- Airflow audit export (intent 20261130-airflow-audit-exposure, F3, AR-1 to AR-5, AR-10).
--
-- Run by audit-export-init.sh (mode apply) as the database owner on every
-- `lakehouse.sh start-airflow`, after airflow-init migrated Airflow's schema, in one
-- transaction: a failure leaves the previous objects as they were. It creates or updates
--   * airflow_audit_reader: reads the four views below, nothing else (the StarRocks catalog
--     airflow_audit, used by the audit data product);
--   * schema audit_export with the views airflow_dag_runs, airflow_task_instances,
--     airflow_task_instance_history and airflow_log (the contract AD-1 of the audit product's
--     intent 20261130-airflow-job-audit): every row, timestamps in UTC without zone, jsonb and
--     uuid as text, updated_at_ms / dttm_ms in epoch milliseconds for the product's watermark.
-- pg_hba.conf admits the reader only over TLS. start-airflow drops audit_export before
-- airflow-init (audit-export-drop.sql), so an Airflow upgrade can migrate the tables the views use.

\set ON_ERROR_STOP on
\set reader_password `cat /run/secrets/airflow_audit_reader_password`

-- Never log statements of this session: they carry the password.
SET log_statement = 'none';
SET log_min_error_statement = 'panic';
SET log_min_duration_statement = -1;
-- Only warnings and errors on the console (not the "does not exist, skipping" notices).
SET client_min_messages = warning;

BEGIN;

-- Login.
SELECT 'CREATE ROLE airflow_audit_reader LOGIN'
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'airflow_audit_reader')
\gexec

ALTER ROLE airflow_audit_reader WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS CONNECTION LIMIT 5 PASSWORD :'reader_password';
ALTER ROLE airflow_audit_reader SET default_transaction_read_only = on;

-- Nothing but what is granted below.
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM airflow_audit_reader;
REVOKE ALL ON SCHEMA public FROM airflow_audit_reader;
REVOKE CREATE ON SCHEMA public FROM airflow_audit_reader;
GRANT CONNECT ON DATABASE airflow TO airflow_audit_reader;

-- Views (dropped and re-created, so their columns may change; atomic in this transaction).
CREATE SCHEMA IF NOT EXISTS audit_export AUTHORIZATION airflow;
REVOKE ALL ON SCHEMA audit_export FROM PUBLIC;
DROP VIEW IF EXISTS audit_export.airflow_dag_runs;
DROP VIEW IF EXISTS audit_export.airflow_task_instances;
DROP VIEW IF EXISTS audit_export.airflow_task_instance_history;
DROP VIEW IF EXISTS audit_export.airflow_log;

CREATE VIEW audit_export.airflow_dag_runs AS
SELECT
    r.id,
    r.dag_id,
    r.run_id,
    r.run_type,
    r.triggered_by,
    r.triggering_user_name,
    r.state,
    r.queued_at AT TIME ZONE 'UTC' AS queued_at,
    r.start_date AT TIME ZONE 'UTC' AS start_date,
    r.end_date AT TIME ZONE 'UTC' AS end_date,
    r.logical_date AT TIME ZONE 'UTC' AS logical_date,
    r.run_after AT TIME ZONE 'UTC' AS run_after,
    r.data_interval_start AT TIME ZONE 'UTC' AS data_interval_start,
    r.data_interval_end AT TIME ZONE 'UTC' AS data_interval_end,
    r.conf::text AS conf,
    r.bundle_version,
    r.clear_number,
    r.backfill_id,
    r.created_at AT TIME ZONE 'UTC' AS created_at,
    r.updated_at AT TIME ZONE 'UTC' AS updated_at,
    (extract(epoch FROM r.updated_at) * 1000)::bigint AS updated_at_ms
FROM public.dag_run AS r;

CREATE VIEW audit_export.airflow_task_instances AS
SELECT
    t.id::text AS id,
    t.dag_id,
    t.run_id,
    t.task_id,
    t.map_index,
    t.try_number,
    t.max_tries,
    t.state,
    t.start_date AT TIME ZONE 'UTC' AS start_date,
    t.end_date AT TIME ZONE 'UTC' AS end_date,
    t.duration,
    t.operator,
    t.custom_operator_name,
    t.task_display_name,
    t.pool,
    t.queue,
    t.priority_weight,
    t.hostname,
    t.executor,
    t.queued_dttm AT TIME ZONE 'UTC' AS queued_dttm,
    t.scheduled_dttm AT TIME ZONE 'UTC' AS scheduled_dttm,
    t.retry_reason,
    t.updated_at AT TIME ZONE 'UTC' AS updated_at,
    (extract(epoch FROM t.updated_at) * 1000)::bigint AS updated_at_ms
FROM public.task_instance AS t;

CREATE VIEW audit_export.airflow_task_instance_history AS
SELECT
    h.task_instance_id::text AS task_instance_id,
    h.dag_id,
    h.run_id,
    h.task_id,
    h.map_index,
    h.try_number,
    h.max_tries,
    h.state,
    h.start_date AT TIME ZONE 'UTC' AS start_date,
    h.end_date AT TIME ZONE 'UTC' AS end_date,
    h.duration,
    h.operator,
    h.custom_operator_name,
    h.task_display_name,
    h.pool,
    h.queue,
    h.priority_weight,
    h.hostname,
    h.executor,
    h.queued_dttm AT TIME ZONE 'UTC' AS queued_dttm,
    h.scheduled_dttm AT TIME ZONE 'UTC' AS scheduled_dttm,
    h.retry_reason,
    h.updated_at AT TIME ZONE 'UTC' AS updated_at,
    (extract(epoch FROM h.updated_at) * 1000)::bigint AS updated_at_ms
FROM public.task_instance_history AS h;

CREATE VIEW audit_export.airflow_log AS
SELECT
    l.id,
    l.dttm AT TIME ZONE 'UTC' AS dttm,
    (extract(epoch FROM l.dttm) * 1000)::bigint AS dttm_ms,
    l.dag_id,
    l.task_id,
    l.map_index,
    l.run_id,
    l.try_number,
    l.logical_date AT TIME ZONE 'UTC' AS logical_date,
    l.event,
    l.owner,
    l.owner_display_name,
    l.extra
FROM public.log AS l;

-- Reader: the four views.
GRANT USAGE ON SCHEMA audit_export TO airflow_audit_reader;
GRANT SELECT ON audit_export.airflow_dag_runs, audit_export.airflow_task_instances, audit_export.airflow_task_instance_history, audit_export.airflow_log TO airflow_audit_reader;

COMMIT;

SELECT 'Airflow audit export ready: login airflow_audit_reader; views '
    || (SELECT string_agg(table_name, ', ' ORDER BY table_name) FROM information_schema.views WHERE table_schema = 'audit_export')
    || '.' AS result;
