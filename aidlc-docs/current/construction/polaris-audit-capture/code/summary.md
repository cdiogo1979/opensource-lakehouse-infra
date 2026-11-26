# Code Summary — Polaris Audit Capture

Intent `20261126-polaris-audit-capture`. Plan: [code generation plan](../../plans/polaris-audit-capture-code-generation-plan.md) (steps 1–18).

| Unit | Change | Files |
|---|---|---|
| U2 | Created | `scripts/setup/prepare-polaris-db-certificates.py`; `infra/polaris/polaris-db-entrypoint.sh`, `pg_hba.conf`, `audit-export.sql`, `audit-export-init.sh`, `audit-purge.sql`, `audit-purge.sh` |
| U2 | Modified | `compose.core.yml` (polaris-db TLS entrypoint and mounts; services `polaris-audit-export-init`, `polaris-audit-purge`); `scripts/setup/prepare-runtime.py` (two login passwords, purge pgpass, certificate script); `scripts/lakehouse.sh` (export after Polaris, purge up, stop, status) |
| U3 | Created | `infra/starrocks/drivers/postgresql-42.7.14.jar`, `postgresql.lock`; `infra/starrocks/polaris_audit_catalog.py` |
| U3 | Modified | `compose.starrocks.yml` (driver and CA mounts on FE and BE; FE and BE on network `polaris-audit`, defined in `compose.core.yml` with `polaris-db`); `infra/starrocks/bootstrap-starrocks.py` (catalog step, `USAGE` grants, grants skipped while the catalog is missing); `infra/starrocks/starrocks_common.py` (catalog property render/parse moved here; `polaris_audit_readers`); `infra/products/data_products.py`, `template.yaml`; `data-products/audit.yaml` |
| U1 | Created | `infra/polaris/polaris_audit_events.py` (149 event types, 147 recorded; capture properties) |
| U1 | Modified | `prepare-runtime.py` (managed capture keys, deprecated key removed); `lakehouse.sh` (`restart_polaris_if_changed` in `start` and `start-airflow`); `infra/workload-python/python/lakehouse_spark.py` (reporting override removed) |
| Tests | Created | `tests/polaris/test_audit_capture_and_export.py` (18), `tests/starrocks/test_polaris_audit_catalog.py` (25), Hypothesis properties included |
| Tests | Modified | `test_compose_modules_contract.py`, `test_platform_sources.py`, `test_audit_capture.py`, `test_starrocks_compose_contract.py`, `test_spark_session.py` |
| Docs | Modified | `docs/reference/polaris.md` (Audit capture), `starrocks.md` (Polaris audit catalog), `data-products.md`, `operations.md`, `workload-python.md`, `limitations.md`, `docs/security.md`, `docs/components.md` |

## Verification (code stage)
| Check | Result |
|---|---|
| `pytest` (host, without `tests/jupyterhub/test_unit2_token_broker.py`, which needs `tornado` and runs in the broker image) | 763 passed, 3 skipped |
| `ruff --select E9,F` | no new finding (4 pre-existing in untouched files) |
| `scripts/verify/docs-links.py` | 24 files, no broken links |
| `bash -n scripts/lakehouse.sh`, `sh -n` of the new scripts; `docker compose config` with all modules | PASS |

## Deviations and decisions (DOC-02)
- **Event types**: Polaris 1.8.0 has 149 event types (not 128 as first counted); 147 are recorded. Functional design updated.
- **Catalog property helpers** moved from `bootstrap-starrocks.py` to `starrocks_common.py` (aliases kept), so `polaris_audit_catalog.py` can use them.
- **Runtime-only grants**: when `start` creates or recreates the catalog, it applies the role grants right away (a recreated catalog has none), if the product files load.
- **Grants on a missing catalog** are skipped with a warning instead of failing the full bootstrap (BR-22).
- **Driver**: 42.7.14, not the newest 42.7.15 (released three days earlier).
- **Export session logging**: the export SQL turns off statement and error-statement logging for its session, so a failed `ALTER ROLE … PASSWORD` can't log the password (BR-17).
