# Requirements — Polaris Audit Capture

Intent `20261126-polaris-audit-capture`. Depth: **Standard**. Answers: [requirement-verification-questions.md](requirement-verification-questions.md) (Q1–Q4 A). Probe P-2: below.

## Intent analysis
| Item | Value |
|---|---|
| User request | "approve and continue" (the paired intent's Application Design, whose plan starts this platform intent) |
| Consumer | `opensource-lakehouse-audit-dp` intent `20261126-polaris-catalog-audit`: its bronze task reads `polaris_audit.audit_export.{polaris_events, polaris_scan_reports, polaris_commit_reports}` through `lakehouse_starrocks.connect()`, in Airflow (prod, uat) as `srv-audit-writer` and in Jupyter (dev) as the signed-in owner or developer. Contract: its Application Design AD-1 |
| Request type | New feature (platform capability) |
| Scope | Polaris configuration (`prepare-runtime.py`), `lakehouse_spark` reporting (image rebuilds), Polaris database (TLS, schema `audit_export`, two logins), a purge service, StarRocks bootstrap (JDBC catalog, driver, grants), product model (`platform_sources`), docs |
| Complexity | Moderate |

## Functional requirements

### FR-1 Capture (paired P1)
- FR-1.1 `scripts/setup/prepare-runtime.py` writes into the Polaris properties: `polaris.event-listener.type=persistence-in-memory-buffer`, `…persistence-in-memory-buffer.buffer-time=5000ms`, `…max-buffer-size=5` (the defaults: short buffer, NFR-8 of the paired intent), and `polaris.iceberg-metrics.reporting.type=persisting`. Existing runtimes get them on the next `prepare-runtime` without replacing other properties (managed-properties merge, in place: single-file mount caveat).
- FR-1.2 Spark reports to Polaris: `lakehouse_spark` (workload Python set) stops setting `rest-metrics-reporting-enabled=false` on its catalogs, so Airflow runs and Jupyter send scan and commit reports (Iceberg's default; P-2 found the override). The Spark runtime and Jupyter images are rebuilt. Accepted side effect, documented: the report of a table-creating write reaches Polaris before the table exists, so Polaris logs a WARN and that one report is not stored (the table's creation is still in the events). Within the paired intent's FR-1.3.

### FR-2 TLS on `polaris-db` (paired P4; Q3:A)
- FR-2.1 A platform CA and server certificate for `polaris-db` (prepared like the StarRocks and LDAP certificates), mounted read-only; Postgres runs with `ssl=on`.
- FR-2.2 `pg_hba` requires `hostssl` with password (`scram-sha-256`) for the new logins (FR-3); Polaris's own login keeps its current rule (unchanged path, platform exception per the paired security decision).
- FR-2.3 Clients of the new logins verify the server certificate (`sslmode=verify-full` or the JDBC equivalent).

### FR-3 Export views and logins (paired P2, P3)
- FR-3.1 Schema `audit_export` owned by the Polaris database owner, with three views per the paired AD-1 (all columns except `realm_id`, filtered to realm `lakehouse`; `jsonb` as text; names added by LEFT JOIN on `entities`):
  - `polaris_events` over `events`; its `catalog_id` already holds the catalog name (P-2), exposed as `catalog_name` too;
  - `polaris_scan_reports`, `polaris_commit_reports`: `catalog_name`, `namespace_name` (dotted path), `table_name` from `entities` (bigint ids kept).
- FR-3.2 Login `polaris_audit_reader`: `CONNECT` on the database, `USAGE` on `audit_export`, `SELECT` on the three views, nothing on `polaris_schema`.
- FR-3.3 Login `polaris_audit_purge` (Q2:A): `USAGE` on `polaris_schema` and `DELETE` (with the `SELECT` a `WHERE` needs on `timestamp_ms`) on the three source tables only.
- FR-3.4 Passwords generated once into `.runtime/credentials/` (0600), never printed, logged or committed. Created or checked idempotently at every start after the Polaris schema is ready.

### FR-4 StarRocks JDBC catalog (paired P5, P6)
- FR-4.1 The Postgres JDBC driver (version pinned, from Maven Central) is vendored with its SHA-256 in a lock file, verified before use, and mounted read-only into the FE and BE containers; `driver_url` points to it.
- FR-4.2 Catalog `polaris_audit` (`type=jdbc`) over `polaris_audit_reader`, TLS-verified (FR-2.3), created if missing and checked at every StarRocks bootstrap; a changed password or driver updates it.
- FR-4.3 New platform source `polaris_audit` in the product model: `read` grants `USAGE` on catalog `polaris_audit` to the product role; declared grants only (the bootstrap keeps and revokes it like `starrocks_audit`).
- FR-4.4 `data-products/audit.yaml` declares `polaris_audit: {owner: read, developer: read, analyst: none, writer: read}`, with the justification comment (FR-6.2 of the paired intent).

### FR-5 Purge (paired P7, Q2:A)
- FR-5.1 Service `polaris-audit-purge` (the digest-pinned Postgres image, `psql`, a loop with a daily run, profile like the scheduled reconciler) deletes rows with `timestamp_ms` older than **30 days** from the three tables, in bounded batches, over TLS as `polaris_audit_purge`.
- FR-5.2 Logs one line per run with deleted counts (no data); exits non-zero / reports unhealthy if a run fails; `lakehouse.sh status` shows the last successful run.

### FR-6 Docs and knowledge
- FR-6.1 Polaris reference (capture settings, event volume, the in-memory buffer limit), security (TLS on `polaris-db`, the two logins, platform exceptions), data products reference (`polaris_audit` source), operations (purge, password rotation, driver update), components, limitations; canonical knowledge at closure.

## Non-functional requirements
- NFR-1 **Security** (blocking): least privilege for both logins and the catalog grant (SECURITY-06); TLS with verification on the new connections (SECURITY-01); generated credentials, 0600, StarRocks masks the catalog password in `SHOW CREATE CATALOG` (verified for Iceberg catalogs, to confirm for JDBC) (SECURITY-12); driver pinned and checksum-verified (SECURITY-10, -13); no data in purge logs (SECURITY-03); misuse cases: a product reads Polaris internals through the catalog, an analyst reads catalog events, a leaked reader password (read-only, three views, TLS only), a tampered driver. Platform exceptions with owner (platform team): encryption at rest of RustFS and Postgres, TLS on Polaris's own database connection, alerting on authentication failures.
- NFR-2 **Robustness** (Resiliency Baseline off since 2026-11-26; kept as plain requirements): idempotent bootstrap steps; a purge failure never deletes more than its window; Polaris keeps working if `audit_export`, the logins or the purge are missing (they are read-only add-ons).
- NFR-3 **Compatibility**: Polaris behavior, existing products, logins and MV deploys unchanged; products without `platform_sources.polaris_audit` get no new grant.
- NFR-4 **Volume**: the listener records BEFORE and AFTER events for every catalog call, including StarRocks' frequent table-existence checks; the 30-day purge bounds the table size (sized in Application Design).
- NFR-5 **Testing**: unit tests for pure parts (properties merge, view and grant SQL rendering, product parsing, purge SQL, driver lock check), Hypothesis for pure functions (PBT Partial); live checks on the running platform.

## Resiliency decisions (Q4:A) — SUPERSEDED 2026-11-26: Resiliency Baseline turned off by the user (PoC); kept for the record only
| Decision | Answer |
|---|---|
| RTO/RPO, DR (RESILIENCY-02, -11) | Hours, Backup & Restore: re-run `lakehouse.sh start` from git; source rows within 30 days survive in `polaris-db` (its volume) |
| Change management (RESILIENCY-03) | Branch → PR to `main` |
| CI/CD and rollback (RESILIENCY-04) | Existing repository checks and `lakehouse.sh`; rollback by reverting the commit and restarting the affected services |
| Deployment style, topology (RESILIENCY-04, -08) | Direct, single host |
| Incident response (RESILIENCY-15) | Lightweight runbook proposed in the Deploy handoff |
| Resiliency testing (RESILIENCY-14) | Deferred; scenarios captured at design |

## Probe P-2 (live, 2026-11-26, Q1:A)
Settings of FR-1.1 appended in place to the running `.runtime/container-mounts/polaris-application.properties` and Polaris restarted (10:13Z, healthy after about 10 s). Then `scripts/bootstrap/smoke-spark.sh` (Spark as `srv-default-writer`, three catalogs) and the hourly `starrocks_audit` runs.
- **Events**: recorded in BEFORE/AFTER pairs per call, for example `GET_CONFIG` (resource `REALM`), `LOAD_TABLE`, `REFRESH_TABLE`, `CHECK_EXISTS_TABLE` (resource `TABLE`); `resource_identifier` is `<namespace>.<table>`; `catalog_id` holds the **catalog name** (`lakehouse_uat`), empty for realm-level calls; `request_id` pairs BEFORE and AFTER.
- **Principals**: `srv-default-writer` (Spark writer), `service-account-srv-starrocks` (StarRocks' Iceberg catalogs: frequent `CHECK_EXISTS_TABLE`).
- **`additional_properties`** keys: `catalog_name`, `namespace`, `table_name`, `table_identifier`, `warehouse`, and for `AFTER_LOAD_TABLE` `table_uuid`, `table_location`, `table_schema`, `table_current_snapshot_id`, `table_format_version`, `table_last_updated_ms`; `AFTER_GET_CONFIG` holds the whole config response text. No credential found in any event (pattern check over all rows).
- **Scan reports**: one per Spark scan, `principal_name` set, `filter_expression` `true` for a full scan, `projected_field_names` comma-separated (`id,environment`), `metadata` with engine name and version and the Spark app id.
- **Commit reports and the writers' scans**: none from the 10:20Z `starrocks_audit` runs (prod and uat), although `srv-audit-writer` committed (`BEFORE/AFTER_UPDATE_TABLE` events, 6 each) and loaded tables: `lakehouse_spark` disables REST metrics reporting (`rest-metrics-reporting-enabled=false`, with a comment on the misleading WARN). The smoke job, which doesn't use `lakehouse_spark`, did report. Hence FR-1.2. Commit reports themselves are checked in Build and Test.
- **Writer events**: `REFRESH_TABLE`, `LOAD_TABLE`, `UPDATE_TABLE` (a commit), `GET_CONFIG`; so commits are visible in events even without reports.
- **Not yet seen**: create, rename, drop of tables and namespaces, views, grants (to check in Build and Test without touching product data); a Jupyter user (expected: the Keycloak username).
