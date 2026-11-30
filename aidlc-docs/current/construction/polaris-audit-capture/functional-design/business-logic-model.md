# Business Logic Model — Polaris Audit Capture (U1–U3)

Decisions: Functional Design plan Q1:B (all events except `CHECK_EXISTS_TABLE`), Q2:A (hourly purge), Q3:A (warn and continue). Rules: [business-rules.md](business-rules.md). Entities: [domain-entities.md](domain-entities.md).

## F1 Capture properties (K1, U1)
1. `prepare-runtime.py` merges `POLARIS_AUDIT_PROPERTIES` into `.runtime/credentials/polaris-application.properties` with `merge_managed_properties`, removing the deprecated key `polaris.event-listener.type` (BR-1, BR-2):
   ```properties
   polaris.event-listener.types=persistence-in-memory-buffer
   polaris.event-listener.persistence-in-memory-buffer.buffer-time=5000ms
   polaris.event-listener.persistence-in-memory-buffer.max-buffer-size=5
   polaris.event-listener.listener-config."persistence-in-memory-buffer".enabled-event-types=<RECORDED_EVENT_TYPES>
   polaris.event-listener.denylisted-attributes=config_response
   polaris.iceberg-metrics.reporting.type=persisting
   ```
2. `RECORDED_EVENT_TYPES` = the Polaris 1.8.0 event types (a constant, listed from the image) minus `BEFORE_CHECK_EXISTS_TABLE`, `AFTER_CHECK_EXISTS_TABLE` (BR-3).
3. The mount copy is staged as today (replaced only when changed).

## F2 Polaris restart on change (K2, U1)
`lakehouse.sh start`, after `up -d keycloak polaris`: hash the staged properties; if the hash differs from `.runtime/state/polaris-properties.sha256` (or the file is missing and Polaris was already running before this start), restart Polaris, wait for health, then store the hash (BR-4).

## F3 Spark reporting (K3, U1)
`lakehouse_spark.catalog_settings()` no longer sets `rest-metrics-reporting-enabled`; images rebuilt (BR-5).

## F4 TLS material (K4, U2)
`prepare-polaris-db-certificates.py`: as the StarRocks script: CA RSA 3072, 1825 days, `CN=Lakehouse Polaris DB CA`; server RSA 2048, 397 days, SAN `DNS:polaris-db`; create missing material once, renew the server certificate when it expires within 30 days, validate chain, SAN and modes on every run (BR-6).

## F5 `polaris-db` start (K5, U2)
`polaris-db-entrypoint.sh`: copy server cert and key into `/var/lib/postgresql/tls/` (owner postgres, key 0600), then `exec docker-entrypoint.sh postgres -c ssl=on -c ssl_cert_file=… -c ssl_key_file=… -c ssl_min_protocol_version=TLSv1.2 -c hba_file=/opt/lakehouse/pg_hba.conf` (BR-7, BR-8).

## F6 Export bootstrap (K6, U2)
`audit-export-init.sh` (one-shot):
1. Wait for `polaris-db`; wait (bounded, 60 × 2 s) until `polaris_schema.events`, `scan_metrics_report`, `commit_metrics_report`, `entities` exist; else exit 3 ("Polaris tables are missing: bootstrap the Polaris realm first").
2. `psql --set ON_ERROR_STOP=1 --set reader_password=… --set purge_password=… --set realm=lakehouse -f audit-export.sql` as the database owner, in **one transaction**:
   1. create the two roles if missing (`SELECT format('CREATE ROLE %I LOGIN', …) WHERE NOT EXISTS … \gexec`); `ALTER ROLE … PASSWORD :'…'`; attributes `NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS CONNECTION LIMIT 5`; reader `SET default_transaction_read_only = on`;
   2. `REVOKE ALL` on schemas `polaris_schema`, `public` and on all their tables from both roles; `GRANT CONNECT ON DATABASE polaris` to both;
   3. `CREATE SCHEMA IF NOT EXISTS audit_export AUTHORIZATION polaris`;
   4. per view: `DROP VIEW IF EXISTS` then `CREATE VIEW` (column changes allowed; atomic in the transaction) (BR-9 to BR-12);
   5. reader: `USAGE ON SCHEMA audit_export`, `SELECT` on the three views; purge: `USAGE ON SCHEMA polaris_schema`, `SELECT, DELETE` on the three source tables (BR-13).
3. Print one line per object (`created` / `updated`), never a password (BR-17).

## F7 Purge (K8, U2)
`audit-purge.sh` loop: every `PURGE_INTERVAL_SECONDS` (default 3600, Q2:A), first run at start:
1. for each table, repeat `DELETE … WHERE ctid IN (SELECT ctid FROM t WHERE timestamp_ms < cutoff LIMIT 10000)` until fewer than 10000 rows or 100 batches; `cutoff = (extract(epoch from now() - interval '30 days') * 1000)::bigint` computed once per run (BR-14, BR-15);
2. log `purge: events=<n> scan_reports=<n> commit_reports=<n> cutoff=<iso>`; on success write `/tmp/purge-last-success`; on error log the SQL state only and keep the old success time (BR-16).
Health: last success younger than 2 intervals + 600 s.

## F8 Driver, catalog, grants (K10–K12, U3)
1. `verify_driver`: read `postgresql.lock` (`file`, `version`, `sha256`, `url`); compute SHA-256 of the jar; mismatch → error, catalog step skipped (BR-18).
2. `ensure_polaris_audit_catalog`: desired properties (BR-19); `SHOW CATALOGS`; absent → create; present → compare non-secret properties from `SHOW CREATE CATALOG` and the stored fingerprint `sha256(password ‖ driver sha256)` in `.runtime/state/polaris-audit-catalog.sha256`; differ → `DROP CATALOG` + `CREATE`, then the grant step re-applies grants (BR-20).
3. Grants: `platform_source_grants` maps `polaris_audit: read` to `USAGE ON CATALOG polaris_audit` (and, if Build and Test shows StarRocks needs it, `SELECT ON ALL TABLES IN ALL DATABASES` of that catalog) for the product role; `plan_grants` applies and revokes (BR-21).
4. A failure in 1–3 is reported as a warning; the StarRocks bootstrap continues with its other steps (Q3:A, BR-22).

## F9 Start and status (K13)
- `lakehouse.sh start`: export bootstrap failure → `WARNING: Polaris audit export failed: <reason>; the audit product's Polaris source is unavailable.` and continue (Q3:A); then `up -d polaris-audit-purge`.
- `status`: `polaris-audit-purge` state and last success age; `polaris_audit` catalog present (if StarRocks is healthy).

## Failure behavior summary
| Failure | Effect |
|---|---|
| Polaris properties invalid | Polaris fails to start (Quarkus config error): start stops, as today; the restart in F2 surfaces it immediately |
| TLS material missing or invalid | `prepare-polaris-db-certificates.py` fails: start stops before `polaris-db` (a database without its TLS setup must not start with a broken `ssl=on`) |
| Polaris tables missing, SQL error | Export bootstrap exits non-zero → warning, start continues (Q3:A) |
| Purge run fails | Logged, unhealthy after 2 intervals; rows accumulate, nothing else affected |
| Driver checksum mismatch, catalog error | Warning; existing catalog left as it is; audit bronze fails visibly |
