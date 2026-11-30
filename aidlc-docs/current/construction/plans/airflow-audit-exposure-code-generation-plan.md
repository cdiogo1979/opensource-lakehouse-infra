# Code Generation Plan — `airflow-audit-exposure`

Workspace root: repository root (brownfield; files modified in place).

- [x] 1. K1 `scripts/setup/postgres_tls.py` (new); `prepare-polaris-db-certificates.py` → wrapper; `prepare-airflow-db-certificates.py` (new wrapper)
- [x] 2. K7 `infra/starrocks/audit_catalogs.py` (new, replaces `polaris_audit_catalog.py`); `bootstrap-starrocks.py`, `starrocks_common.py` (`catalog_readers`)
- [x] 3. K8 `infra/products/data_products.py` (`airflow_audit`), `data-products/audit.yaml`, `infra/products/template.yaml`
- [x] 4. K2–K4 `infra/airflow/airflow-postgres-entrypoint.sh`, `pg_hba.conf`, `audit-export.sql`, `audit-export-drop.sql`, `audit-export-init.sh`
- [x] 5. K5 Compose: `compose.core.yml` (network), `compose.airflow.yml` (airflow-postgres TLS, networks; `airflow-audit-export-init`), `compose.starrocks.yml` (CA mount, network)
- [x] 6. K6 `prepare-runtime.py` (reader password, Airflow certificates), `provision-airflow-secrets.sh` (owner pgpass)
- [x] 7. K9 `scripts/lakehouse.sh` (start-airflow sequence, status lines); K10 `reset-lakehouse.py` (network)
- [x] 8. Tests: `tests/operations/test_postgres_tls.py` (moved from Polaris tests, both targets); `tests/starrocks/test_audit_catalogs.py` (replaces `test_polaris_audit_catalog.py`, both specs, Polaris invariants); `tests/airflow/test_audit_export.py` (SQL, pg_hba, entrypoint, Compose, start sequence, product model)
- [x] 9. Docs (reference, security, limitations); knowledge documents are updated after Build and Test, with the verified state: `docs/reference/airflow.md`, `starrocks.md`, `operations.md`, `security.md`, `limitations.md`; knowledge `application-design.md`, `starrocks-sql-access.md`, `lakehouse-product-access.md`, new `functional-design/airflow-audit-export.md`
- [x] 10. Code summary `construction/airflow-audit-exposure/code/summary.md`
