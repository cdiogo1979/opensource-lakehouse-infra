# Domain Entities — Polaris Audit Capture

| Entity | Fields | Lives in |
|---|---|---|
| CaptureProperties | the six managed keys (F1), `RECORDED_EVENT_TYPES` (147 names) | `prepare-runtime.py` → Polaris properties |
| PolarisDbTls | CA cert (public), CA key, server cert, server key, SAN, expiry | `.runtime/credentials/`, `.runtime/container-mounts/polaris-db-ca.crt` |
| HbaRule | type (`local`/`host`/`hostssl`), database, user list, address, method | `infra/polaris/pg_hba.conf` |
| ExportLogin | name (`polaris_audit_reader` / `polaris_audit_purge`), password file, attributes, grants | Postgres roles; `.runtime/credentials/polaris-audit-*-password` |
| ExportView | name, source table, columns (AD-1), realm | `audit_export` schema |
| PurgeRun | started_at, cutoff_ms, deleted per table, batches, outcome | log line, `/tmp/purge-last-success` |
| DriverLock | file, version, sha256, url | `infra/starrocks/drivers/postgresql.lock` |
| CatalogSpec | name `polaris_audit`, properties (BR-19), fingerprint | StarRocks; `.runtime/state/polaris-audit-catalog.sha256` |
| PlatformSourceGrant | product, role, source `polaris_audit`, level | product file → StarRocks grants |

## Relationships
- ExportView *reads* Polaris tables (`events`, `scan_metrics_report`, `commit_metrics_report`, `entities`); ExportLogin(reader) *selects* ExportView; ExportLogin(purge) *deletes from* the source tables.
- CatalogSpec *uses* ExportLogin(reader), DriverLock, PolarisDbTls(CA); PlatformSourceGrant *grants* CatalogSpec.
- HbaRule *admits* ExportLogin only with TLS.

## PBT-01 properties (Partial: pure functions)
| Function | Property |
|---|---|
| `merge_managed_properties` with `POLARIS_AUDIT_PROPERTIES` | idempotent (twice = once); every unrelated line kept in order; the removed key absent; each managed key exactly once |
| `RECORDED_EVENT_TYPES` | equals the 1.8.0 list (149 types) minus exactly the two `CHECK_EXISTS_TABLE` types; no duplicates |
| `parse_driver_lock` / render | round trip; rejects any non-hex or wrong-length SHA-256 |
| `polaris_audit_catalog_properties` → `render_catalog_properties` → `parse_catalog_properties` | round trip (non-secret properties) |
| `platform_source_grants` for `polaris_audit` | `none` → no grant; `read` → only grants on catalog `polaris_audit` for that role; never other catalogs |
| `catalog_fingerprint` | changes when the password or driver hash changes, stable otherwise |
