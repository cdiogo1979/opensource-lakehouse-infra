# Component Methods — Polaris Audit Capture

Signatures and purpose; rules in Functional Design.

## U1
| Where | Signature / interface | Purpose |
|---|---|---|
| `prepare-runtime.py` | `POLARIS_AUDIT_PROPERTIES: str` merged by `merge_managed_properties` | Four managed keys (FR-1.1) |
| `lakehouse.sh` | `restart_polaris_if_changed()` | Compares `sha256` of the staged properties with `.runtime/state/polaris-properties.sha256`; restarts Polaris and waits for health when different |
| `lakehouse_spark.py` | `catalog_settings()` (existing) | Without the reporting override |

## U2
| Where | Signature / interface | Purpose |
|---|---|---|
| `prepare-polaris-db-certificates.py` | `ensure_materials() -> None`, `validate() -> None` | Create once; verify chain, SAN, modes |
| `polaris-db-entrypoint.sh` | `exec docker-entrypoint.sh postgres -c ssl=on -c ssl_cert_file=… -c ssl_key_file=… -c hba_file=/opt/lakehouse/pg_hba.conf` | TLS with a key Postgres accepts (owner postgres, 0600) |
| `audit-export.sql` | psql variables `:'reader_password'`, `:'purge_password'`, `:'realm'` | Idempotent DDL: roles (`\gexec` for create-if-missing, `ALTER ROLE … PASSWORD`), `REVOKE ALL` then explicit grants, schema, views |
| `audit-export-init.sh` | exit 0 ready / non-zero with a message | Waits for `polaris-db` and for Polaris's tables, runs the SQL with `ON_ERROR_STOP` |
| `audit-purge.sql` | `:retention_days`, `:batch_size` | Batched `DELETE … WHERE ctid IN (SELECT ctid … WHERE timestamp_ms < cutoff LIMIT n)` per table until none; returns counts |
| `audit-purge.sh` | loop: run, write `/tmp/purge-last-success`, sleep `PURGE_INTERVAL_SECONDS` (86400) | Service body |
| healthcheck | last success younger than 2 intervals + 1 h | Unhealthy on repeated failure |

## U3
| Where | Signature / interface | Purpose |
|---|---|---|
| `bootstrap-starrocks.py` | `verify_driver(lock: Path) -> DriverInfo` | SHA-256 of the vendored jar equals the lock; else stop before catalog changes |
| `bootstrap-starrocks.py` | `polaris_audit_catalog_properties(password, driver) -> dict[str, str]` | `type=jdbc`, `user`, `password`, `jdbc_uri`, `driver_url=file:///opt/lakehouse/drivers/<jar>`, `driver_class=org.postgresql.Driver` |
| `bootstrap-starrocks.py` | `ensure_polaris_audit_catalog(runner, props) -> str` | `created` / `unchanged` / `recreated` (compare `SHOW CREATE CATALOG`, password compared by a stored hash since StarRocks masks it) |
| `bootstrap-starrocks.py` | `platform_source_grants(product, source) -> set[Grant]` (existing, extended) | `polaris_audit` → `Grant(role, "USAGE", "polaris_audit", "CATALOG")` (plus table `SELECT` if StarRocks requires it for JDBC catalogs: verified in Build and Test) |
| `data_products.py` | `PLATFORM_SOURCES = ("starrocks_audit", "polaris_audit")` | Validation of the product block |
