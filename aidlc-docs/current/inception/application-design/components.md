# Components — Airflow Audit Exposure

| Id | Component | Responsibility | Files |
|---|---|---|---|
| K1 | Airflow DB TLS material | Create, renew and validate a CA and a server certificate (SAN `DNS:airflow-postgres`) | `scripts/setup/postgres_tls.py` (new, shared), `prepare-airflow-db-certificates.py` (new wrapper), `prepare-polaris-db-certificates.py` (now a wrapper) |
| K2 | `airflow-postgres` TLS start | Stage the certificate and key, start Postgres with `ssl=on`, TLS 1.2 or newer, and the repository's `pg_hba.conf` | `infra/airflow/airflow-postgres-entrypoint.sh`, `infra/airflow/pg_hba.conf`, `compose.airflow.yml` |
| K3 | Export SQL | Mode `apply`: reader login, revokes, schema `audit_export`, four views, grants, in one transaction. Mode `drop`: `DROP SCHEMA IF EXISTS audit_export CASCADE` | `infra/airflow/audit-export.sql`, `infra/airflow/audit-export-drop.sql` |
| K4 | Export one-shot | `airflow-audit-export-init {drop\|apply}`: wait for the database (and Airflow's tables for `apply`), run K3 as `airflow` | `infra/airflow/audit-export-init.sh`, service in `compose.airflow.yml` |
| K5 | Network `airflow-audit` | Internal network shared by `airflow-postgres` and the StarRocks FE and BE | `compose.core.yml`, `compose.airflow.yml`, `compose.starrocks.yml` |
| K6 | Secrets | Reader password at `start` (`prepare-runtime.py`); owner pgpass at `start-airflow` (`provision-airflow-secrets.sh`) | as named |
| K7 | Audit catalogs | Lifecycle of JDBC catalogs over audit exports, per `CatalogSpec` (`polaris_audit`, `airflow_audit`): driver lock, properties, fingerprint, plan, ensure, status | `infra/starrocks/audit_catalogs.py` (replaces `polaris_audit_catalog.py`) |
| K8 | Grants and model | `platform_sources.airflow_audit`; model readers per source; grants per catalog | `infra/products/data_products.py`, `starrocks_common.py`, `bootstrap-starrocks.py`, `data-products/audit.yaml`, `infra/products/template.yaml` |
| K9 | Orchestration | `start-airflow`: Postgres first → `drop` → services (migrate) → `apply`, failures warn; `status`/`airflow-status` lines | `scripts/lakehouse.sh` |
| K10 | Reset and docs | Reset removes the `airflow-audit` network. Reference, operations, security and knowledge docs | `scripts/operations/reset-lakehouse.py`, `docs/`, `aidlc-docs/knowledge/` |
