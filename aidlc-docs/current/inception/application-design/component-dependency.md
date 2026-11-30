# Component Dependencies — Polaris Audit Capture

## Data and access flow
```text
Spark (K3 reporting on), StarRocks --REST--> Polaris (K1, K2) --listener / reporter--> polaris_schema.{events, scan_metrics_report, commit_metrics_report}
polaris-audit-export-init (K6) --DDL as owner--> audit_export.{polaris_events, polaris_scan_reports, polaris_commit_reports}
StarRocks FE/BE --network starrocks (K9), TLS verify-full (K4, K5), polaris_audit_reader--> audit_export views
  catalog polaris_audit (K10 driver, K11) --USAGE (K12, audit.yaml)--> srv-audit-writer, audit owners, developers
polaris-audit-purge (K8) --TLS, polaris_audit_purge, DELETE only--> the three source tables (30 days)
```

## Dependency matrix
| Component | Depends on | Why |
|---|---|---|
| K5 | K4 | certificates |
| K6 | K5, K7, Polaris tables (realm bootstrap) | TLS rules, passwords, objects to view |
| K8 | K5, K6 (purge login), K7 | login and TLS |
| K11 | K6 (reader login, views), K9, K10, K4 (CA) | catalog target |
| K12 | K11, product model | grants |
| K3 | image rebuild | runtime |
| Paired bronze task | K11, K12, AD-1 | reads |

## Concrete AD-1 (views)
- `polaris_events`: `event_id, request_id, event_type, timestamp_ms, principal_name, catalog_id AS catalog_name, resource_type, resource_identifier, additional_properties::text` (+ `catalog_id` kept) `WHERE realm_id = :'realm'`.
- `polaris_scan_reports`, `polaris_commit_reports`: every column except `realm_id`; `metadata::text`; `catalog_name` = `entities.name` (type 4, id `catalog_id`); `table_name` = `entities.name` (id `table_id`, same realm and catalog); `namespace_name` = dotted path of the table's parent namespaces (type 6) up to the catalog, via a recursive CTE; LEFT JOINs, so purged entities give nulls.
- Grants: `polaris_audit_reader`: `CONNECT ON DATABASE polaris`, `USAGE ON SCHEMA audit_export`, `SELECT` on the three views; views owned by `polaris` (owner rights reach the base tables; the reader gets none on `polaris_schema`).

## Coupling notes
- Polaris doesn't depend on any new component; removing them leaves Polaris unchanged (NFR-2).
- The audit product depends only on AD-1 names and columns; a Polaris upgrade is absorbed in K6.
