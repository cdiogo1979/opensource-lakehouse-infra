-- Polaris audit export (intent 20261126-polaris-audit-capture, F6, BR-9 to BR-13, BR-17).
--
-- Run by audit-export-init.sh as the database owner on every `lakehouse.sh start`, in one
-- transaction: a failure leaves the previous objects as they were. It creates or updates
--   * polaris_audit_reader: reads the three views below, nothing else (the StarRocks
--     catalog polaris_audit, used by the audit data product);
--   * polaris_audit_purge: deletes from Polaris's three audit tables, nothing else;
--   * schema audit_export with the views polaris_events, polaris_scan_reports and
--     polaris_commit_reports (the contract AD-1 of the audit product): every source column
--     except realm_id, rows of realm :realm only, jsonb as text, names resolved from entities.
-- pg_hba.conf admits both logins only over TLS. Before a Polaris upgrade that migrates its
-- schema, drop schema audit_export (CASCADE); the next start re-creates it.

\set ON_ERROR_STOP on
\set reader_password `cat /run/secrets/polaris_audit_reader_password`
\set purge_password `cat /run/secrets/polaris_audit_purge_password`

-- Never log statements of this session: they carry the two passwords.
SET log_statement = 'none';
SET log_min_error_statement = 'panic';
SET log_min_duration_statement = -1;

BEGIN;

-- Logins.
SELECT format('CREATE ROLE %I LOGIN', name)
FROM unnest(ARRAY['polaris_audit_reader', 'polaris_audit_purge']) AS name
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = name)
\gexec

ALTER ROLE polaris_audit_reader WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS CONNECTION LIMIT 5 PASSWORD :'reader_password';
ALTER ROLE polaris_audit_purge WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS CONNECTION LIMIT 5 PASSWORD :'purge_password';
ALTER ROLE polaris_audit_reader SET default_transaction_read_only = on;

-- Nothing but what is granted below.
REVOKE ALL ON ALL TABLES IN SCHEMA polaris_schema FROM polaris_audit_reader, polaris_audit_purge;
REVOKE ALL ON SCHEMA polaris_schema FROM polaris_audit_reader, polaris_audit_purge;
REVOKE CREATE ON SCHEMA public FROM polaris_audit_reader, polaris_audit_purge;
GRANT CONNECT ON DATABASE polaris TO polaris_audit_reader, polaris_audit_purge;

-- Views (dropped and re-created, so their columns may change; atomic in this transaction).
CREATE SCHEMA IF NOT EXISTS audit_export AUTHORIZATION polaris;
REVOKE ALL ON SCHEMA audit_export FROM PUBLIC;
DROP VIEW IF EXISTS audit_export.polaris_events;
DROP VIEW IF EXISTS audit_export.polaris_scan_reports;
DROP VIEW IF EXISTS audit_export.polaris_commit_reports;

-- events.catalog_id holds the catalog name (empty for realm-level calls).
CREATE VIEW audit_export.polaris_events AS
SELECT
    e.event_id,
    e.request_id,
    e.event_type,
    e.timestamp_ms,
    e.principal_name,
    e.catalog_id,
    e.catalog_id AS catalog_name,
    e.resource_type,
    e.resource_identifier,
    e.additional_properties::text AS additional_properties
FROM polaris_schema.events AS e
WHERE e.realm_id = :'realm';

CREATE VIEW audit_export.polaris_scan_reports AS
WITH RECURSIVE namespaces AS (
    SELECT n.realm_id, n.id, n.name::text AS path
    FROM polaris_schema.entities AS n
    WHERE n.realm_id = :'realm' AND n.type_code = 6 AND n.parent_id = n.catalog_id
    UNION ALL
    SELECT n.realm_id, n.id, p.path || '.' || n.name
    FROM polaris_schema.entities AS n
    JOIN namespaces AS p ON p.realm_id = n.realm_id AND n.parent_id = p.id
    WHERE n.type_code = 6
)
SELECT
    r.report_id,
    r.catalog_id,
    c.name AS catalog_name,
    r.table_id,
    ns.path AS namespace_name,
    t.name AS table_name,
    r.timestamp_ms,
    r.principal_name,
    r.request_id,
    r.otel_trace_id,
    r.otel_span_id,
    r.report_trace_id,
    r.snapshot_id,
    r.schema_id,
    r.filter_expression,
    r.projected_field_ids,
    r.projected_field_names,
    r.result_data_files,
    r.result_delete_files,
    r.total_file_size_bytes,
    r.total_data_manifests,
    r.total_delete_manifests,
    r.scanned_data_manifests,
    r.scanned_delete_manifests,
    r.skipped_data_manifests,
    r.skipped_delete_manifests,
    r.skipped_data_files,
    r.skipped_delete_files,
    r.total_planning_duration_ms,
    r.equality_delete_files,
    r.positional_delete_files,
    r.indexed_delete_files,
    r.total_delete_file_size_bytes,
    r.metadata::text AS metadata
FROM polaris_schema.scan_metrics_report AS r
LEFT JOIN polaris_schema.entities AS c ON c.realm_id = r.realm_id AND c.id = r.catalog_id AND c.type_code = 4
LEFT JOIN polaris_schema.entities AS t ON t.realm_id = r.realm_id AND t.id = r.table_id AND t.catalog_id = r.catalog_id
LEFT JOIN namespaces AS ns ON ns.realm_id = t.realm_id AND ns.id = t.parent_id
WHERE r.realm_id = :'realm';

CREATE VIEW audit_export.polaris_commit_reports AS
WITH RECURSIVE namespaces AS (
    SELECT n.realm_id, n.id, n.name::text AS path
    FROM polaris_schema.entities AS n
    WHERE n.realm_id = :'realm' AND n.type_code = 6 AND n.parent_id = n.catalog_id
    UNION ALL
    SELECT n.realm_id, n.id, p.path || '.' || n.name
    FROM polaris_schema.entities AS n
    JOIN namespaces AS p ON p.realm_id = n.realm_id AND n.parent_id = p.id
    WHERE n.type_code = 6
)
SELECT
    r.report_id,
    r.catalog_id,
    c.name AS catalog_name,
    r.table_id,
    ns.path AS namespace_name,
    t.name AS table_name,
    r.timestamp_ms,
    r.principal_name,
    r.request_id,
    r.otel_trace_id,
    r.otel_span_id,
    r.report_trace_id,
    r.snapshot_id,
    r.sequence_number,
    r.operation,
    r.added_data_files,
    r.removed_data_files,
    r.total_data_files,
    r.added_delete_files,
    r.removed_delete_files,
    r.total_delete_files,
    r.added_equality_delete_files,
    r.removed_equality_delete_files,
    r.added_positional_delete_files,
    r.removed_positional_delete_files,
    r.added_records,
    r.removed_records,
    r.total_records,
    r.added_file_size_bytes,
    r.removed_file_size_bytes,
    r.total_file_size_bytes,
    r.total_duration_ms,
    r.attempts,
    r.metadata::text AS metadata
FROM polaris_schema.commit_metrics_report AS r
LEFT JOIN polaris_schema.entities AS c ON c.realm_id = r.realm_id AND c.id = r.catalog_id AND c.type_code = 4
LEFT JOIN polaris_schema.entities AS t ON t.realm_id = r.realm_id AND t.id = r.table_id AND t.catalog_id = r.catalog_id
LEFT JOIN namespaces AS ns ON ns.realm_id = t.realm_id AND ns.id = t.parent_id
WHERE r.realm_id = :'realm';

-- Reader: the three views. Purge: delete (with the select its WHERE needs) on the source tables.
GRANT USAGE ON SCHEMA audit_export TO polaris_audit_reader;
GRANT SELECT ON audit_export.polaris_events, audit_export.polaris_scan_reports, audit_export.polaris_commit_reports TO polaris_audit_reader;
GRANT USAGE ON SCHEMA polaris_schema TO polaris_audit_purge;
GRANT SELECT, DELETE ON polaris_schema.events, polaris_schema.scan_metrics_report, polaris_schema.commit_metrics_report TO polaris_audit_purge;

COMMIT;

SELECT 'Polaris audit export ready: logins polaris_audit_reader, polaris_audit_purge; views '
    || (SELECT string_agg(table_name, ', ' ORDER BY table_name) FROM information_schema.views WHERE table_schema = 'audit_export')
    || '.' AS result;
