# Domain Entities: openmetadata-starrocks-grants

| Entity | Fields | Source and lifetime |
|---|---|---|
| **GrantRow** (as read) | grantee, grantee kind (`role` or `user`), catalog, database (or none), object name (or none), object type (`CATALOG`, `DATABASE`, `TABLE`, `VIEW`, `MATERIALIZED VIEW`; wide grants come expanded per object), privileges (split from the comma-joined column), grantable | `sys.grants_to_roles` and `sys.grants_to_users` (trial GT-1) |
| **RoleEdge** | parent role, child role (role-to-role only; role-to-user edges are ignored, FR-4) | `sys.role_edges` |
| **CatalogObject** | environment, OpenMetadata FQN, catalog, database, name (none for a schema), kind (`schema`, `table`, `view`, `mv`) | OpenMetadata `starrocks_<env>` service: product namespaces and MV databases already ingested, and their tables |
| **AccessRow** (one property row) | Grantee (`role_x`, `user 'name'`, or `role_y via role_x`), Group or team, Privileges (sorted, comma-separated; on schemas with the qualifier of BR-G3.2), Origin (`product`, `platform`, `manual`), Grantable (`yes`/`no`). No scope (trial D-1) | Derived, pure |
| **AccessGrants property** | name `accessGrants`, displayName "Access grants", type `table-cp` with the five columns above (verified in trial GT-2), on types `table` and `databaseSchema` | Added to the types by the task when missing; never removed by it |
| **Grantee classes** | product role: `role_<product>_<role>` of a product group, `bi_<product>_<env>`; platform: `role_platform_admin`, `openmetadata_reader`, `openmetadata_lineage`, `openmetadata_grants`, built-in roles (`root`, `db_admin`, `user_admin`, `cluster_admin`, `security_admin`), platform service users (`srv-auditloader`, the BI and OpenMetadata users); everything else unknown | `starrocks_common.build_model` over the product files |
| **Service user** `srv-openmetadata-grants` | role `openmetadata_grants`: `SELECT` on `sys.grants_to_roles`, `sys.grants_to_users`, `sys.role_edges` (least privilege, trial GT-1); host pattern as `srv-openmetadata`; password file `.runtime/credentials/starrocks-openmetadata-grants-password` (0600, generated once) | User reconciler and bootstrap, like `srv-openmetadata-lineage` |

Relationships: a CatalogObject has 0..n AccessRows; an AccessRow comes from one or more GrantRows of one grantee, origin and grantable value (privileges merged); a `via` AccessRow comes from a GrantRow of the parent role plus a RoleEdge chain.
