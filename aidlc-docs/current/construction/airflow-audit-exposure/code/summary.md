# Code Summary — `airflow-audit-exposure`

## Created
| File | Purpose |
|---|---|
| `scripts/setup/postgres_tls.py` | Shared TLS material logic (`TlsTarget`: `POLARIS_DB`, `AIRFLOW_DB`) |
| `scripts/setup/prepare-airflow-db-certificates.py` | Wrapper for `airflow-postgres` |
| `infra/airflow/airflow-postgres-entrypoint.sh` | TLS start of `airflow-postgres` |
| `infra/airflow/pg_hba.conf` | Reader only over `hostssl`, others unchanged |
| `infra/airflow/audit-export.sql` | Mode apply: login, revokes, schema, four views, grants (one transaction) |
| `infra/airflow/audit-export-drop.sql` | Mode drop: `DROP SCHEMA IF EXISTS audit_export CASCADE` |
| `infra/airflow/audit-export-init.sh` | One-shot `drop\|apply` |
| `tests/airflow/test_audit_export.py` | Views contract, types, grants, pg_hba, TLS start, network members, one-shot, secrets, start order, product source |
| `tests/operations/test_postgres_tls.py` | Certificates for both targets (moved from the Polaris tests), Polaris paths unchanged |

## Modified
| File | Change |
|---|---|
| `infra/starrocks/polaris_audit_catalog.py` → `audit_catalogs.py` | `CatalogSpec` (`POLARIS`, `AIRFLOW`); functions take a spec; `--status` for all, `--catalog` |
| `infra/starrocks/bootstrap-starrocks.py` | Catalog step loops over specs (each non-fatal); grants per catalog; missing catalog skips only its grants |
| `infra/starrocks/starrocks_common.py` | `Model.catalog_readers` by source; `AUDIT_CATALOG_SOURCES` |
| `infra/products/data_products.py`, `template.yaml`, `data-products/audit.yaml` | `platform_sources.airflow_audit` |
| `compose.core.yml` | Network `airflow-audit` (internal) |
| `compose.airflow.yml` | `airflow-postgres` TLS entrypoint, mounts, network; service `airflow-audit-export-init` |
| `compose.starrocks.yml` | FE and BE: Airflow DB CA, network `airflow-audit` |
| `scripts/setup/prepare-polaris-db-certificates.py` | Wrapper over `postgres_tls.py` |
| `scripts/setup/prepare-runtime.py` | Reader password; Airflow DB certificates |
| `scripts/setup/provision-airflow-secrets.sh` | Owner pgpass `airflow-audit-pgpass` |
| `scripts/lakehouse.sh` | `start-airflow`: postgres → drop → services → apply; `airflow-status` views; `status` both catalogs |
| `scripts/operations/reset-lakehouse.py` | Network `airflow-audit` |
| Tests | `test_audit_catalogs.py` (renamed; both specs; Polaris invariants; PBT over both), compose, reset, product, Polaris test updates |
| Docs | `airflow.md` (Audit exposure), `starrocks.md` (Audit catalogs), `data-products.md`, `polaris.md`, `operations.md`, `limitations.md`, `security.md` |

## Checks run
- **pytest:** 808 passed, 3 skipped. One existing PBT case was deselected: `tests/workload_env/test_lakehouse_starrocks.py` fails because `lakehouse_starrocks` accepts `"¹"` as a port digit. That code is not touched here; it's a follow-up.
- **flake8** (no project config; long lines excluded, as in the existing code): clean on the changed Python.
- **`sh -n` / `bash -n`:** clean. **`docker compose config`:** valid with and without StarRocks.
- **Throwaway Postgres loaded with a schema-only copy of the live Airflow database:**
  - apply ran twice (idempotent), and the columns and types match AD-1;
  - the reader selects the views, is refused on `public.dag_run`, and can't create anything;
  - while the views exist, an `ALTER COLUMN` on a used column fails; after drop it succeeds;
  - the role survives drop.
