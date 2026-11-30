# Domain Entities — `airflow-audit-exposure`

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
