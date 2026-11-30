# Business Rules — `airflow-audit-exposure`

| Id | Rule | Source |
|---|---|---|
| AR-1 | The views expose exactly the AD-1 columns, in AD-1 order, every row of their table (FD Q1:A), and nothing else from the database | FR-1, audit-dp AD-1 |
| AR-2 | `timestamptz` columns are exposed as `timestamp` in UTC; `jsonb` and `uuid` as `text`; `updated_at_ms` / `dttm_ms` = epoch milliseconds as `bigint`; nulls stay null (FD Q2:A) | FR-1.2 |
| AR-3 | `apply` runs in one transaction; a failure leaves the database as before the run | FR-1.4 |
| AR-4 | `drop` removes schema `audit_export` and everything in it, never the reader role or Airflow's objects | FR-7 |
| AR-5 | Reader: `CONNECT`, `USAGE ON SCHEMA audit_export`, `SELECT` on the four views; read-only transactions; no superuser, database or role creation, replication, RLS bypass, inheritance; at most 5 connections; nothing on `public` | FR-2, SECURITY-06 |
| AR-6 | `pg_hba.conf` (first match wins): the image's local and loopback `trust` rules; `hostssl airflow airflow_audit_reader all scram-sha-256`; `host all airflow_audit_reader all reject`; `host all all all scram-sha-256` | FR-3.3 |
| AR-7 | `airflow-postgres` runs with `ssl=on`, `ssl_min_protocol_version=TLSv1.2`, its server key copied to a container-local 0600 file | FR-3.2, SECURITY-01 |
| AR-8 | TLS material: private keys 0600 in `.runtime/credentials`; only `airflow-db-ca.crt` in `.runtime/container-mounts`; SAN `DNS:airflow-postgres`; validated every run; renewed within 30 days of expiry | FR-3.1, SECURITY-12 |
| AR-9 | Generalized TLS and catalog code produce byte-identical Polaris results: same file names, CA name, SAN, catalog properties, fingerprint input | FR-8, AD-5, AD-6 |
| AR-10 | No password is printed, logged, passed on a command line or in a container environment: secret files, psql backtick variables, pgpass; statement logging off in the export session | SECURITY-03 |
| AR-11 | Network `airflow-audit`: internal, defined in `compose.core.yml`; members exactly `airflow-postgres`, `starrocks-fe`, `starrocks-be` | FR-4 |
| AR-12 | Catalog `airflow_audit`: `type=jdbc`, `user=airflow_audit_reader`, `jdbc_uri` with `sslmode=verify-full` and `sslrootcert=/run/certs/airflow-db-ca.crt`, driver from the verified lock; recreated when a non-secret property or the fingerprint changes; grants re-applied after | FR-5 |
| AR-13 | `platform_sources.airflow_audit` is `none` or `read` per role, absent = `none`; `read` grants only `USAGE` on `airflow_audit` and `SELECT ON ALL TABLES IN DATABASE audit_export` there; `audit.yaml`: owner, developer, writer `read`, analyst `none` | FR-6 |
| AR-14 | `start-airflow` order: certificates and secrets → `airflow-postgres` healthy → `drop` → Airflow services (migrate) → `apply`; `drop`/`apply` failures warn and the command continues | FR-7, AD-2 |
| AR-15 | A missing catalog skips only its own grants (warning); one catalog's failure never blocks the other's | FR-5.4 |
| AR-16 | `reset` removes network `lakehouse-local_airflow-audit` | FR-9 |
