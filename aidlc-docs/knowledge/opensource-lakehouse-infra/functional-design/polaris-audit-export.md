# Functional Design — `polaris-audit-export` (Polaris audit capture, export and purge)

Consolidated current design of the platform side of the audit data product's Polaris source: capture settings, `polaris-db` TLS and access rules, the export views and logins, the purge, and the StarRocks catalog. Architecture: [`../application-design.md`](../application-design.md#polaris-audit-capture). History: the [Polaris Audit Capture intent archive](../../../archive/20261126-polaris-audit-capture/intent-summary.md). Catalog details also in [`starrocks-sql-access.md`](starrocks-sql-access.md#polaris-audit-catalog-infrastarrockspolaris_audit_catalogpy).

Revised in Build and Test (2026-11-26/27): the per-listener allowlist key is `polaris.event-listener.<listener>.enabled-event-types` (the map is `@WithParentName`); `polaris-db` and the StarRocks FE and BE share the core-defined internal network `polaris-audit`; a JDBC catalog needs `SELECT` as well as `USAGE`; Polaris 1.8.0 has 149 event types (147 recorded).

# Business logic

Decisions: Functional Design plan Q1:B (all events except `CHECK_EXISTS_TABLE`), Q2:A (hourly purge), Q3:A (warn and continue). Rules: [business-rules.md](business-rules.md). Entities: [domain-entities.md](domain-entities.md).

## F1 Capture properties (K1, U1)
1. `prepare-runtime.py` merges `POLARIS_AUDIT_PROPERTIES` into `.runtime/credentials/polaris-application.properties` with `merge_managed_properties`, removing the deprecated key `polaris.event-listener.type` (BR-1, BR-2):
   ```properties
   polaris.event-listener.types=persistence-in-memory-buffer
   polaris.event-listener.persistence-in-memory-buffer.buffer-time=5000ms
   polaris.event-listener.persistence-in-memory-buffer.max-buffer-size=5
   polaris.event-listener.persistence-in-memory-buffer.enabled-event-types=<RECORDED_EVENT_TYPES>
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
`prepare-polaris-db-certificates.py` (a wrapper over `postgres_tls.py` since 2026-11-30, shared with `airflow-postgres`; behavior unchanged): as the StarRocks script: CA RSA 3072, 1825 days, `CN=Lakehouse Polaris DB CA`; server RSA 2048, 397 days, SAN `DNS:polaris-db`; create missing material once, renew the server certificate when it expires within 30 days, validate chain, SAN and modes on every run (BR-6).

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
2. `audit_catalogs.ensure_catalog(runner, POLARIS)` (generalized 2026-11-30 for `airflow_audit`; Polaris behavior unchanged): desired properties (BR-19); `SHOW CATALOGS`; absent → create; present → compare non-secret properties from `SHOW CREATE CATALOG` and the stored fingerprint `sha256(password ‖ driver sha256)` in `.runtime/state/polaris-audit-catalog.sha256`; differ → `DROP CATALOG` + `CREATE`, then the grant step re-applies grants (BR-20).
3. Grants: `platform_source_grants` maps `polaris_audit: read` to `USAGE ON CATALOG polaris_audit` and `SELECT ON ALL TABLES IN DATABASE audit_export` for the product role; `plan_grants` applies and revokes (BR-21).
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

# Rules

| Id | Rule | Source |
|---|---|---|
| BR-1 | The capture keys are managed: `prepare-runtime` sets exactly their values on every run and keeps every other Polaris property unchanged | FR-1.1 |
| BR-2 | The deprecated `polaris.event-listener.type` is removed; `types` is used | Polaris 1.8.0 (`type` marked for removal) |
| BR-3 | Recorded event types: every Polaris 1.8.0 type except `BEFORE_CHECK_EXISTS_TABLE` and `AFTER_CHECK_EXISTS_TABLE`. The list is a constant; a Polaris upgrade must update it (new types are not recorded until then: documented in limitations and the upgrade procedure) | FD Q1:B |
| BR-4 | Polaris is restarted by `start` only when its staged properties changed | PD-8 |
| BR-5 | Spark catalogs use Iceberg's default reporting (no override); a table-creating write's report may be dropped by Polaris (documented) | FR-1.2 |
| BR-6 | `polaris-db` TLS material: private keys 0600 in `.runtime/credentials/`, only the CA certificate in `.runtime/container-mounts/`; the chain and SAN `DNS:polaris-db` verified on every run | FR-2.1, SECURITY-01, -12 |
| BR-7 | Postgres accepts TLS 1.2 or newer | SECURITY-01 |
| BR-8 | `pg_hba.conf`, first match wins, in this order: local and loopback rules as today; `hostssl polaris polaris_audit_reader all scram-sha-256`; `hostssl polaris polaris_audit_purge all scram-sha-256`; `host all polaris_audit_reader,polaris_audit_purge all reject`; `host all all all scram-sha-256` (Polaris and others unchanged) | FR-2.2, PD-5 |
| BR-9 | Views read only rows of realm `lakehouse` (a `psql` variable) and never expose `realm_id` | FR-3.1, AD-1 |
| BR-10 | `polaris_events`: all source columns but `realm_id`; `catalog_name` = `catalog_id` (it holds the name); `additional_properties::text` | AD-1, P-2 |
| BR-11 | Report views: all source columns but `realm_id`; `metadata::text`; `catalog_name` = name of the catalog entity (type 4) with id `catalog_id`; `table_name` = name of the entity with id `table_id` in that catalog; `namespace_name` = names of the parent namespace entities (type 6) from the catalog down, joined with `.`; unresolved → null | AD-1 |
| BR-12 | Views are re-created at every bootstrap in one transaction; a failure leaves the previous views in place | PD-2 |
| BR-13 | Reader: `CONNECT`, `USAGE ON SCHEMA audit_export`, `SELECT` on the three views, read-only transactions, nothing else. Purge: `CONNECT`, `USAGE ON SCHEMA polaris_schema`, `SELECT, DELETE` on the three source tables, nothing else. Both: no superuser, role creation, database creation, replication, RLS bypass; at most 5 connections | FR-3.2, FR-3.3, SECURITY-06 |
| BR-14 | Purge deletes only rows with `timestamp_ms` older than 30 days at the run's start | FR-5.1 |
| BR-15 | Purge works in batches of 10000 and at most 100 batches per table per run (≤ 1 M rows) | PD-9 |
| BR-16 | Purge logs counts and the cutoff only; a failed run leaves the last-success time unchanged | FR-5.2, SECURITY-03 |
| BR-17 | No password, key or token is printed, logged, passed on a command line or in an environment variable visible to `docker inspect`: secret files and `psql` variables only | SECURITY-03, -12 |
| BR-18 | The driver jar's SHA-256 must equal the lock before any catalog change | FR-4.1, SECURITY-13 |
| BR-19 | Catalog properties: `type=jdbc`, `user=polaris_audit_reader`, `password`, `jdbc_uri=jdbc:postgresql://polaris-db:5432/polaris?sslmode=verify-full&sslrootcert=/run/certs/polaris-db-ca.crt`, `driver_url=file:///opt/lakehouse/drivers/<jar>`, `driver_class=org.postgresql.Driver` | FR-4.2, PD-6 |
| BR-20 | The catalog is recreated when a non-secret property or the fingerprint (password, driver) changed; grants are re-applied right after | PD-7 |
| BR-21 | `platform_sources.polaris_audit` takes `none` or `read` per role (absent: `none`); `read` grants `USAGE` on the catalog and `SELECT ON ALL TABLES IN DATABASE audit_export` (a JDBC catalog needs both; verified in Build and Test) to that product role only; `audit.yaml`: owner, developer, writer `read`, analyst `none` | FR-4.3, FR-4.4 |
| BR-22 | Export bootstrap and catalog failures warn and the start continues; `status` shows them | FD Q3:A |
| BR-23 | `polaris-db` is on the internal network `polaris-audit` whatever modules run (defined in core); only the StarRocks FE and BE join it. Without the StarRocks module no catalog is created; the views, logins and purge still exist | PD-1 (revised) |

# Entities

| Entity | Fields | Lives in |
|---|---|---|
| CaptureProperties | the six managed keys (F1), `RECORDED_EVENT_TYPES` (147 names) | `prepare-runtime.py` → Polaris properties |
| PolarisDbTls | CA cert (public), CA key, server cert, server key, SAN, expiry | `.runtime/credentials/`, `.runtime/container-mounts/polaris-db-ca.crt` |
| HbaRule | type (`local`/`host`/`hostssl`), database, user list, address, method | `infra/polaris/pg_hba.conf` |
| ExportLogin | name (`polaris_audit_reader` / `polaris_audit_purge`), password file, attributes, grants | Postgres roles; `.runtime/credentials/polaris-audit-*-password` |
| ExportView | name, source table, columns (AD-1), realm | `audit_export` schema |
| PurgeRun | started_at, cutoff_ms, deleted per table, batches, outcome | log line, `/tmp/purge-last-success` |
| DriverLock | file, version, sha256, url | `infra/starrocks/drivers/postgresql.lock` |
| CatalogSpec | name `polaris_audit`, properties (BR-19), fingerprint | StarRocks; `.runtime/state/polaris-audit-catalog.sha256` |
| PlatformSourceGrant | product, role, source `polaris_audit`, level | product file → StarRocks grants |

## Relationships
- ExportView *reads* Polaris tables (`events`, `scan_metrics_report`, `commit_metrics_report`, `entities`); ExportLogin(reader) *selects* ExportView; ExportLogin(purge) *deletes from* the source tables.
- CatalogSpec *uses* ExportLogin(reader), DriverLock, PolarisDbTls(CA); PlatformSourceGrant *grants* CatalogSpec.
- HbaRule *admits* ExportLogin only with TLS.

## PBT-01 properties (Partial: pure functions)
| Function | Property |
|---|---|
| `merge_managed_properties` with `POLARIS_AUDIT_PROPERTIES` | idempotent (twice = once); every unrelated line kept in order; the removed key absent; each managed key exactly once |
| `RECORDED_EVENT_TYPES` | equals the 1.8.0 list (149 types) minus exactly the two `CHECK_EXISTS_TABLE` types; no duplicates |
| `parse_driver_lock` / render | round trip; rejects any non-hex or wrong-length SHA-256 |
| `polaris_audit_catalog_properties` → `render_catalog_properties` → `parse_catalog_properties` | round trip (non-secret properties) |
| `platform_source_grants` for `polaris_audit` | `none` → no grant; `read` → only grants on catalog `polaris_audit` for that role; never other catalogs |
| `catalog_fingerprint` | changes when the password or driver hash changes, stable otherwise |
