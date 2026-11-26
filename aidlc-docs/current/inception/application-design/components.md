# Components — Polaris Audit Capture

Decisions: [application-design-plan.md](../plans/application-design-plan.md) Q1–Q3 (all A). Paired contract: `opensource-lakehouse-audit-dp` Application Design AD-1 (P1–P7).

| Id | Component | Location | Responsibility | Unit | FR |
|---|---|---|---|---|---|
| K1 | Polaris capture properties | `scripts/setup/prepare-runtime.py` (managed properties) | Adds the listener and persisting-reporter keys to the generated Polaris properties (credentials copy, staged to the mount) | U1 | FR-1.1 |
| K2 | Polaris restart on change | `scripts/lakehouse.sh start` | Restarts Polaris when its staged properties changed (content hash under `.runtime/`), so a replaced single-file mount is picked up | U1 | FR-1.1 |
| K3 | Spark reporting | `infra/workload-python/python/lakehouse_spark.py`; Spark runtime and Jupyter images | Drops the `rest-metrics-reporting-enabled=false` override | U1 | FR-1.2 |
| K4 | `polaris-db` TLS material | `scripts/setup/prepare-polaris-db-certificates.py` (new, like the StarRocks one) | Local CA (`polaris-db-ca`), server certificate with SAN `DNS:polaris-db`; CA public file in `.runtime/container-mounts/polaris-db-ca.crt`, key and cert in `.runtime/credentials/` | U2 | FR-2.1 |
| K5 | `polaris-db` TLS and access rules | `compose.core.yml` (polaris-db command, mounts), `infra/polaris/polaris-db-entrypoint.sh` (new), `infra/polaris/pg_hba.conf` (new) | Entrypoint copies the key to a postgres-owned 0600 file, then starts Postgres with `ssl=on` and `hba_file`; rules: `hostssl` + scram for `polaris_audit_reader` and `polaris_audit_purge`, `host … reject` for them without TLS, existing rules otherwise unchanged | U2 | FR-2.1, FR-2.2 |
| K6 | Export bootstrap | `compose.core.yml` service `polaris-audit-export-init` (one-shot, profile `audit-export-init`), `infra/polaris/audit-export.sql`, `infra/polaris/audit-export-init.sh` | Creates or updates logins (passwords from secret files, `psql` variables), schema `audit_export`, the three views (`CREATE OR REPLACE`), grants; fails loudly on a mismatch (Q2:A, Q3:A) | U2 | FR-3 |
| K7 | Credentials | `prepare-runtime.py` | `polaris-audit-reader-password`, `polaris-audit-purge-password` generated once (0600) | U2 | FR-3.4 |
| K8 | Purge service | `compose.core.yml` service `polaris-audit-purge`, `infra/polaris/audit-purge.sh`, `infra/polaris/audit-purge.sql` | Daily loop: batched deletes older than 30 days over TLS (`verify-full`); last-success file and health check, as the reconciler | U2 | FR-5 |
| K9 | Network path | `compose.core.yml` (network `polaris-audit`, internal, `polaris-db` only), `compose.starrocks.yml` (FE and BE join it) | FE and BE reach `polaris-db:5432`; revised in Build and Test (PD-1) | U3 | FR-4.2 |
| K10 | JDBC driver | `infra/starrocks/drivers/postgresql-<version>.jar`, `infra/starrocks/drivers/postgresql.lock` (SHA-256, source URL); mounted read-only at the same path in FE and BE | Vendored and verified before the catalog is created | U3 | FR-4.1 |
| K11 | Catalog `polaris_audit` | `infra/starrocks/bootstrap-starrocks.py` (+ CA mount `polaris-db-ca.crt` in FE and BE) | Create, compare, recreate the JDBC catalog (`jdbc_uri` with `sslmode=verify-full`, reader login) | U3 | FR-4.2 |
| K12 | Platform source `polaris_audit` | `infra/products/data_products.py` (`PLATFORM_SOURCES`), `bootstrap-starrocks.py` (grant planning), `data-products/audit.yaml` | `read` → `USAGE ON CATALOG polaris_audit` for the product role; declared, so kept and revoked by `plan_grants` | U3 | FR-4.3, FR-4.4 |
| K13 | Status | `scripts/lakehouse.sh status` | Purge state and last success; catalog present | U2, U3 | FR-5.2 |
| K14 | Docs | `docs/` | Polaris capture, `polaris-db` TLS, logins, purge, upgrade procedure (drop `audit_export` first), driver update, limitations | all | FR-6 |
