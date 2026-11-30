# Business Rules — Polaris Audit Capture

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
