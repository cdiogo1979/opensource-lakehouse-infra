# Requirements — Airflow Audit Exposure (`20261130-airflow-audit-exposure`)

## Intent analysis
- **Request**: platform side of the audit data product's Airflow source ("start a new aidlc intent (both on audit-dp and infra if needed) for the aiflow jobs").
- **Type**: enhancement (new read-only exposure of an existing database). **Scope**: Airflow module (`airflow-postgres`, `start-airflow`), core networks and certificates, StarRocks bootstrap, product model, docs. **Complexity**: moderate; every mechanism exists for Polaris (`functional-design/polaris-audit-export.md`).
- **Consumer**: opensource-lakehouse-audit-dp `20261130-airflow-job-audit`, Application Design AD-1 (the views contract below), approved 2026-11-30.
- **Decisions**: Q1:A new `airflow-audit` network, Q2:A drop–migrate–recreate on `start-airflow`, Q3:A generalize the Polaris catalog and certificate code; Security on, Resiliency off (PoC), PBT Partial.

## Functional requirements

### FR-1 Export views (`airflow` database, schema `audit_export`)
1. Four views, columns exactly as AD-1:
   - `airflow_dag_runs` over `dag_run`;
   - `airflow_task_instances` over `task_instance`;
   - `airflow_task_instance_history` over `task_instance_history` (`task_instance_id` plus the same columns as `airflow_task_instances`);
   - `airflow_log` over `log`.
2. `timestamp with time zone` columns become UTC `timestamp` (`AT TIME ZONE 'UTC'`); `jsonb` becomes `text`; uuids become `text`. `updated_at_ms` (runs, task instances, history) and `dttm_ms` (log) are epoch milliseconds (`bigint`).
3. Excluded: binary and internal columns (`executor_config`, `context_carrier`, `span_status`, `next_kwargs`, `next_method`, `trigger_*`, `pid`, `unixname`, job ids, `external_executor_id`, `dag_version_id`, ...).
4. Re-created by the export bootstrap in one transaction (a failure leaves the previous state).

### FR-2 Reader login `airflow_audit_reader`
1. Password generated at `start` into `.runtime/credentials/airflow-audit-reader-password` (0600), so StarRocks can create the catalog before Airflow first runs.
2. `NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS CONNECTION LIMIT 5`, read-only transactions by default.
3. Only `CONNECT ON DATABASE airflow`, `USAGE ON SCHEMA audit_export`, `SELECT` on the four views; nothing on `public` or Airflow's tables.

### FR-3 TLS on `airflow-postgres` (for the reader only)
1. A local CA and a server certificate with SAN `DNS:airflow-postgres`, made and renewed like `polaris-db`'s; private keys 0600 under `.runtime/credentials/`, only the CA certificate under `.runtime/container-mounts/` (made at `start`, since the StarRocks FE and BE mount it).
2. `ssl=on`, TLS 1.2 or newer.
3. `pg_hba.conf`: local and loopback rules as today; `hostssl airflow airflow_audit_reader all scram-sha-256`; `host all airflow_audit_reader all reject`; `host all all all scram-sha-256`. Airflow's own connections are unchanged.

### FR-4 Network (Q1:A)
A new internal network `airflow-audit` (`lakehouse-local_airflow-audit`), defined in `compose.core.yml`. `airflow-postgres` joins it beside `airflow-internal`; the StarRocks FE and BE join it. Nothing else joins.

### FR-5 StarRocks catalog `airflow_audit`
1. JDBC catalog: user `airflow_audit_reader`, `jdbc:postgresql://airflow-postgres:5432/airflow?sslmode=verify-full&sslrootcert=/run/certs/airflow-db-ca.crt`, the vendored, locked PostgreSQL driver (unchanged).
2. Same lifecycle as `polaris_audit`: create if missing; recreate when a property or the fingerprint (password, driver) changes (state `.runtime/state/airflow-audit-catalog.sha256`); grants re-applied after.
3. Created by the StarRocks bootstrap whether or not Airflow runs (queries fail until it does).
4. A failure warns; the bootstrap continues.

### FR-6 Product model and grants
1. `platform_sources.airflow_audit` (`none` or `read` per role).
2. `read` grants `USAGE ON CATALOG airflow_audit` and `SELECT ON ALL TABLES IN DATABASE audit_export` in that catalog, to that product role only.
3. `data-products/audit.yaml`: owner, developer, writer `read`; analyst `none`. `infra/products/template.yaml` documents it.

### FR-7 `start-airflow` sequence (Q2:A)
1. `up -d airflow-postgres` and wait for health.
2. `DROP SCHEMA IF EXISTS audit_export CASCADE` as `airflow` (local socket).
3. Start the rest as today (`airflow-init` migrates).
4. Run the export bootstrap (one-shot): login, grants, views.

A failure in steps 2 or 4 warns, and `start-airflow` continues (Airflow is unaffected). The views are absent for about a minute each `start-airflow`, and an audit bronze run in that window fails and catches up the next hour.

### FR-8 Code reuse (Q3:A)
1. Catalog lifecycle (lock, properties, fingerprint, plan, ensure, status) parametrized by a source spec; `polaris_audit` keeps its name, properties and state file.
2. The certificate script parametrized by host, file prefix and CA name; `polaris-db` file names unchanged.

### FR-9 Status, reset, docs
- `status`: catalog `airflow_audit` present.
- `airflow-status`: `audit_export` views present.
- `reset` removes the `airflow-audit` network, the TLS material, the reader password and the state file.
- Docs:
  - `docs/reference/airflow.md` (audit exposure, upgrades now automatic), `operations.md`, `security.md`, the product template;
  - knowledge: `application-design.md`, `starrocks-sql-access.md`, `lakehouse-product-access.md`, and a new `functional-design/airflow-audit-export.md`.

## Non-functional requirements
- **NFR-1 Security** (Security Baseline):
  - TLS with server verification for the reader (SECURITY-01);
  - no password in logs, command lines or environment variables visible to `docker inspect` (SECURITY-03, -12);
  - least privilege (SECURITY-06);
  - driver integrity by lock (SECURITY-13, unchanged).
- **NFR-2 Data exposure**: `dag_run.conf` and `log.extra` are exposed as Airflow stores them. Airflow masks known secret values in `log.extra`, but `conf` holds what the trigger sent. Readers are only roles granted `platform_sources.airflow_audit: read`; documented in `security.md`.
- **NFR-3 Isolation**: the reader can't reach Airflow's tables. `airflow-postgres` stays unpublished to the host; the new network is internal.
- **NFR-4 Performance**: the views are plain views, and the watermark predicates scan the tables. That's acceptable at PoC volume (268 runs, 5107 log rows today); documented as a limitation.
- **NFR-5 Testing**:
  - contract tests for the SQL, Compose, `pg_hba`, `lakehouse.sh` and product model;
  - unit tests for the generalized catalog and certificate code (existing Polaris tests keep passing);
  - PBT Partial on the pure functions: properties render and parse, fingerprint, grants;
  - live checks in Build and Test.
- **Resiliency**: baseline off (PoC).

## Out of scope
- Airflow retention or purge (none today; audit-dp FR-1).
- Indexes on Airflow's tables.
- Exposing Airflow's other tables.
