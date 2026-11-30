# Integration Test Instructions — Polaris Audit Capture (live)

Run on the platform after `start`. Results: [build-and-test-summary.md](build-and-test-summary.md).

| # | Check | How |
|---|---|---|
| I-1 | `polaris-db` TLS | `docker exec lakehouse-local-polaris-db-1 psql -U polaris -d polaris -Atc 'show ssl' -c 'show hba_file'` → `on`, `/opt/lakehouse/pg_hba.conf` |
| I-2 | Polaris healthy with the capture keys | `status`; no `SRCFG` errors in `docker logs lakehouse-local-polaris-1` |
| I-3 | Reader without TLS refused | `psql` with `PGSSLMODE=disable` as `polaris_audit_reader` → `pg_hba.conf rejects … no encryption` |
| I-4 | Reader with `verify-full` reads the views only | count `audit_export.polaris_events`; `polaris_schema.events` → permission denied |
| I-5 | Event filter | events since Polaris start: no `%CHECK_EXISTS_TABLE`, none with `config_response` |
| I-6 | Catalog | `SHOW CREATE CATALOG polaris_audit` (no password), `SELECT count(*) FROM polaris_audit.audit_export.polaris_events` as root |
| I-7 | Grants | temporary users with `role_audit_developer` (reads the views; `polaris_schema` denied) and `role_audit_analyst` (denied); drop them |
| I-8 | Purge | `audit-purge` healthy in `status`; `docker logs lakehouse-local-polaris-audit-purge-1` shows `purge: …` |
| I-9 | Spark reports | after an Airflow run of `starrocks_audit`: rows in `commit_metrics_report` and `scan_metrics_report` for `srv-audit-writer` |
| I-10 | Idempotence | a second `start`: catalog `unchanged`, no Polaris recreate, `polaris-db` keeps its networks after the reconciler step |
