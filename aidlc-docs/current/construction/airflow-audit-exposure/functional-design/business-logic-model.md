# Business Logic Model — `airflow-audit-exposure`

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
