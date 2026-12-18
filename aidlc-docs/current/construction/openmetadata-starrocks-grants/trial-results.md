# Trial Results: openmetadata-starrocks-grants (Code Generation step 2)

Date: 2026-12-18. Platform: main 9190749, StarRocks 4.1.7, OpenMetadata 2.1.1.

## Setup (step 1 applied live)
`prepare-openmetadata.py` (new file `starrocks-openmetadata-grants-password`, 0600), `bootstrap-starrocks.py --skip-smoke` (role `openmetadata_grants` created; 16 managed roles, 49 idempotent grants, 0 revoked), `reconcile-starrocks-users.py --create-openmetadata` (created `srv-openmetadata-grants`@`10.250.252.%`). Main's scheduled reconciler leaves the user alone (not a BI name, role not managed by main's code).

## GT-1 StarRocks grant views
| Check | Result |
|---|---|
| `SELECT` on the three `sys` views is enough | Yes, from the ingestion network with TLS |
| `SHOW GRANTS FOR ROLE` | Refused (5203): needs `GRANT` on `SYSTEM`; not used |
| Columns | `GRANTEE, OBJECT_CATALOG, OBJECT_DATABASE, OBJECT_NAME, OBJECT_TYPE, PRIVILEGE_TYPE, IS_GRANTABLE`; privileges comma-joined per row; `role_edges`: `FROM_ROLE, TO_ROLE, TO_USER` |
| Forms | `CATALOG` (catalog only), `DATABASE` (catalog, database), `TABLE` and `MATERIALIZED VIEW` (catalog, database, name). 814 role rows, 1 user row (`'srv-auditloader'@'%'` INSERT on the audit staging table) |
| **Schema- and catalog-wide grants** | **Expanded to one row per existing table** (`SELECT ON ALL TABLES IN DATABASE default_lh` appears as 18 `TABLE` rows; the platform admin's catalog-wide `ALL` as rows per table and database). The grant's form (scope) is not visible |
| `information_schema` metadata grants | Not listed at all |
| External (Iceberg) catalogs | Listed like internal ones (`lakehouse`, `lakehouse_uat`, `lakehouse_dev`, the JDBC audit catalogs) |
| Role edges | 28, all role-to-user (`TO_ROLE` empty); no role-to-role inheritance today |
| Views | None in the catalog (prod and uat hold Iceberg tables and MVs only); `VIEW` rows would be handled like tables |

## GT-2 OpenMetadata custom property
`table-cp` exists in 2.1.1. A property with the six columns was added to `table` and `databaseSchema` (admin), written by the sync bot (JSON-patch on `/extension`) and read back equal; 120 rows accepted. Trial values removed, then the property definitions removed from both types (`PATCH /v1/metadata/types/{id}` remove `/customProperties/<i>`): nothing left.

## GT-3 Who can edit
`maria-owner`, `joe-developer`, `peter-analyst` on `starrocks_prod.lakehouse.default_lh.tpch_nation` and its schema: `EditCustomFields` notAllow (and `EditAll` notAllow). Only admins and the sync bot write the property; BR-G8 holds without a restore.

## Design impact (gate)
- D-1 Scope (BR-G3, FR-3): StarRocks reports schema- and catalog-wide grants only as per-table rows, so the scope can't be read with least privilege. Decision needed (wizard).
- D-2 `information_schema` filter (BR-G3.3) is not needed (never listed); kept as a guard.
- D-3 Inheritance (BR-G4.3): no role-to-role edges today; `via` logic kept, tested with generated edges.
- D-4 Privileges are parsed by splitting the comma-joined `PRIVILEGE_TYPE`.

## Gate decision (wizard, 2026-12-18)
D-1: **Drop scope**. No Scope column; tables list privileges as StarRocks reports them; a schema lists per grantee its catalog `USAGE`, its schema privileges, and its table and MV privileges with how many of the schema's objects they cover (`all 18 tables`, `3 of 18 tables`). BR-G3, BR-G6, the entities and FR-3 updated (D-1).
