# Functional Design — `airflow-audit-export` (Airflow audit exposure)

Consolidated current design of the platform side of the audit data product's Airflow source: `airflow-postgres` TLS and access rules, the export views and login, the drop–migrate–apply cycle of `start-airflow`, and the StarRocks catalog `airflow_audit`. Architecture: [`../application-design.md`](../application-design.md#airflow-audit-exposure). History: the [Airflow Audit Exposure intent archive](../../../archive/20261130-airflow-audit-exposure/intent-summary.md). Pattern and shared parts: [`polaris-audit-export.md`](polaris-audit-export.md), [`starrocks-sql-access.md`](starrocks-sql-access.md#audit-catalogs-infrastarrocksaudit_catalogspy).

Verified live 2026-11-30 (Build and Test I-1 to I-16). StarRocks maps the views' `timestamp` columns to `DATETIME`, `bigint` to `BIGINT`, `text` to `VARCHAR`, and `double precision` to `DOUBLE`.

# Business logic

## F1 TLS material (K1)
`postgres_tls.prepare(target)` (logic moved unchanged from `prepare-polaris-db-certificates.py`, parametrized):
- create the CA (RSA 3072, 1825 days, `CN=<ca_name>`) and the server certificate (RSA 2048, 397 days, `CN=<host>`, SAN `DNS:<host>`) when everything is missing;
- renew the server certificate within 30 days of expiry;
- refuse incomplete material;
- validate chain, SAN, modes and the one-day expiry on every run.

Targets:
- `polaris-db` (prefix `polaris-db`, `Lakehouse Polaris DB CA`);
- `airflow-postgres` (prefix `airflow-db`, `Lakehouse Airflow DB CA`).

`prepare-runtime.py` runs both wrappers, and `start-airflow` runs the Airflow one.

## F2 `airflow-postgres` start (K2)
- `airflow-postgres-entrypoint.sh` copies `/run/secrets/airflow_db_server_{crt,key}` to `/var/run/postgresql/tls/` (owner postgres, key 0600).
- It then runs `exec docker-entrypoint.sh postgres -c ssl=on -c ssl_cert_file=… -c ssl_key_file=… -c ssl_min_protocol_version=TLSv1.2 -c hba_file=/opt/lakehouse/pg_hba.conf`.
- Networks: `[airflow-internal, airflow-audit]`.

## F3 Export SQL `apply` (K3), one transaction, as `airflow`
1. Statement logging off for the session.
2. Create `airflow_audit_reader` if missing. Then:
   - `ALTER ROLE … LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS CONNECTION LIMIT 5 PASSWORD :'reader_password'`;
   - `SET default_transaction_read_only = on`.
3. `REVOKE ALL ON ALL TABLES IN SCHEMA public`, `REVOKE ALL ON SCHEMA public` and `REVOKE CREATE ON SCHEMA public` from the reader.
4. `GRANT CONNECT ON DATABASE airflow`.
5. `CREATE SCHEMA IF NOT EXISTS audit_export AUTHORIZATION airflow`.
6. Per view, `DROP VIEW IF EXISTS` and then `CREATE VIEW`. Below, `utc(x)` stands for `x AT TIME ZONE 'UTC'` and `ms(x)` for `(extract(epoch FROM x) * 1000)::bigint`.

   **`airflow_dag_runs`** (from `public.dag_run`):
   - `id`, `dag_id`, `run_id`, `run_type`, `triggered_by`, `triggering_user_name`, `state`;
   - as `utc(...)`: `queued_at`, `start_date`, `end_date`, `logical_date`, `run_after`, `data_interval_start`, `data_interval_end`;
   - `conf::text AS conf`, `bundle_version`, `clear_number`, `backfill_id`;
   - `utc(created_at)`, `utc(updated_at)`, `ms(updated_at) AS updated_at_ms`.

   **`airflow_task_instances`** (from `public.task_instance`):
   - `id::text AS id`, `dag_id`, `run_id`, `task_id`, `map_index`, `try_number`, `max_tries`, `state`;
   - `utc(start_date)`, `utc(end_date)`, `duration`;
   - `operator`, `custom_operator_name`, `task_display_name`, `pool`, `queue`, `priority_weight`, `hostname`, `executor`;
   - `utc(queued_dttm)`, `utc(scheduled_dttm)`, `retry_reason`;
   - `utc(updated_at)`, `ms(updated_at) AS updated_at_ms`.

   **`airflow_task_instance_history`** (from `public.task_instance_history`): `task_instance_id::text AS task_instance_id`, then the same columns as `airflow_task_instances` without `id`.

   **`airflow_log`** (from `public.log`):
   - `id`, `utc(dttm)`, `ms(dttm) AS dttm_ms`;
   - `dag_id`, `task_id`, `map_index`, `run_id`, `try_number`;
   - `utc(logical_date)`, `event`, `owner`, `owner_display_name`, `extra`.
7. Grants: `USAGE ON SCHEMA audit_export` and `SELECT` on the four views, to the reader.
8. `COMMIT`; print one line per view (`ready`), never a password.

## F4 Export SQL `drop` (K3)
`DROP SCHEMA IF EXISTS audit_export CASCADE`; prints `audit_export dropped`. The role is kept.

## F5 One-shot (K4)
`audit-export-init.sh MODE`:
1. Anything but `drop` or `apply` exits 2.
2. Wait for `pg_isready` (host `airflow-postgres`, as `airflow`, `PGPASSFILE`).
3. `apply` waits up to 60 × 2 s for `to_regclass` of the four tables, else exits 3: "Airflow tables are missing: airflow-init has not migrated yet".
4. Runs `psql --no-psqlrc -v ON_ERROR_STOP=1 -f <sql>`.

The service `airflow-audit-export-init` (profile `airflow-audit-export`):
- image `postgres:17.11-alpine3.24` by digest, network `airflow-internal`;
- mounts the script, both SQL files, `airflow-audit-pgpass` and `airflow-audit-reader-password`;
- `restart: "no"`.

## F6 Secrets (K6)
- `prepare-runtime.py`: `read_or_create("airflow-audit-reader-password", token_hex(32))`.
- `provision-airflow-secrets.sh`: rewrites `airflow-audit-pgpass` (`airflow-postgres:5432:airflow:airflow:<password>`, mode 0600) from `airflow-postgres-password` on every run.
- `start-airflow` stops with an error if the reader password is missing (`run lakehouse.sh start first`).

## F7 Catalogs (K7)
Lifecycle as in `polaris-audit-export.md` F8, per spec:
- **Polaris spec:** exactly today's values.
- **Airflow spec:**
  - `jdbc_uri=jdbc:postgresql://airflow-postgres:5432/airflow?sslmode=verify-full&sslrootcert=/run/certs/airflow-db-ca.crt`;
  - `user=airflow_audit_reader`;
  - state `.runtime/state/airflow-audit-catalog.sha256`.

The bootstrap ensures each spec in order. A failure warns and moves on to the next spec; after a create or recreate, it re-applies grants (runtime-only).

## F8 Grants (K8)
- `catalog_readers[source]`: the roles with `platform_sources.<source>: read`.
- For each spec and role: `USAGE ON CATALOG <name>` and `SELECT ON ALL TABLES IN DATABASE audit_export` (in that catalog).
- A missing catalog skips only its own grants, with a warning.

## F9 Orchestration (K9)
`start-airflow`:
1. after secrets and certificates: `up -d airflow-postgres`, then `wait_for_airflow_services airflow-postgres`;
2. `airflow_audit_export drop`;
3. existing `up --build -d …` and waits;
4. `airflow_audit_export apply`;
5. DAG verification.

Status:
- `status` prints the catalog line for each spec;
- `airflow-status` adds `audit-export     views <n>/4`, read from `airflow-postgres` over the local socket.

`stop-airflow` is unchanged.

## Failure behavior
| Failure | Effect |
|---|---|
| TLS material invalid | Certificate preparation fails, and `start` / `start-airflow` stops before Postgres |
| `drop` fails | Warning. Migration may then fail if a view blocks it, and `start-airflow` reports that as today |
| `apply` fails (missing tables, SQL error after an Airflow upgrade) | Warning. The previous views stay if the transaction failed (after `drop` there are none); the audit bronze fails visibly |
| Catalog error | Warning; the existing catalog is left as it is |
| Airflow stopped | The catalog exists, and queries fail with a connection error |

# Rules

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

# Entities

| Entity | Fields | Lives in |
|---|---|---|
| TlsTarget | host, prefix, ca_name, label; derived CA key/cert, server cert/key paths | `scripts/setup/postgres_tls.py` |
| HbaRule | type, database, users, address, method | `infra/airflow/pg_hba.conf` |
| ReaderLogin | `airflow_audit_reader`, password file, attributes, grants | Postgres role; `.runtime/credentials/airflow-audit-reader-password` |
| OwnerPgpass | `airflow-postgres:5432:airflow:airflow:<pw>` | `.runtime/credentials/airflow-audit-pgpass` |
| ExportView | name, source table, columns (AR-1, AR-2) | schema `audit_export` in database `airflow` |
| ExportRun | mode (`drop`/`apply`), outcome, exit code (0, 2 bad mode, 3 tables missing, other SQL) | one-shot log |
| CatalogSpec | name, reader, host, database, ca_file, password_file, state_file, export_database | `infra/starrocks/audit_catalogs.py` (`POLARIS`, `AIRFLOW`) |
| DriverLock | unchanged | `infra/starrocks/drivers/postgresql.lock` |
| PlatformSourceGrant | product, role, source (`polaris_audit`, `airflow_audit`), level | product files → StarRocks grants |

## Relationships
- ExportView *reads* `dag_run`, `task_instance`, `task_instance_history`, `log`; ReaderLogin *selects* ExportView over HbaRule `hostssl`.
- CatalogSpec(AIRFLOW) *uses* ReaderLogin, DriverLock, TlsTarget(airflow-postgres).CA; PlatformSourceGrant *grants* CatalogSpec.
- ExportRun(apply) *creates* ExportView and *updates* ReaderLogin; ExportRun(drop) *removes* ExportView.

## PBT-01 properties (Partial: pure functions)
| Function | Property |
|---|---|
| `catalog_properties` → `render_catalog_properties` → `parse_catalog_properties` | round trip for both specs (non-secret properties) |
| `fingerprint(spec, …)` | stable for equal inputs; changes with password, driver hash or spec name; `POLARIS` value equals the pre-change function's |
| `plan` | absent → create; any differing non-secret property → recreate; equal properties → unchanged iff stored == current |
| `role_grants` | for random product models: each role gets catalog grants exactly for the sources it reads; never grants on a catalog it doesn't read |
| `TlsTarget` paths | distinct targets never share a file; Polaris paths equal today's constants |
