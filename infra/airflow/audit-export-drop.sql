-- Airflow audit export, mode drop (intent 20261130-airflow-audit-exposure, F4, AR-4).
--
-- Run by audit-export-init.sh before airflow-init on every `lakehouse.sh start-airflow`: views
-- over Airflow's tables would make `airflow db migrate` fail when an upgrade changes a column
-- they use. Removes schema audit_export and its views only; the login airflow_audit_reader and
-- Airflow's own objects stay. Mode apply re-creates the views after the migration.

\set ON_ERROR_STOP on
SET client_min_messages = warning;

DROP SCHEMA IF EXISTS audit_export CASCADE;

SELECT 'Airflow audit export dropped (re-created after the migration).' AS result;
