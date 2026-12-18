# Business Rules: openmetadata-starrocks-grants

Requirements: FR-1 to FR-9. Answers: `construction/plans/openmetadata-starrocks-grants-functional-design-plan.md` (Q1-Q4 = A).

## BR-G1 Reading (FR-1, NFR-1, NFR-2)
1. One read per environment run of `sys.grants_to_roles`, `sys.grants_to_users`, `sys.role_edges` as `srv-openmetadata-grants`; nothing else is read from StarRocks.
2. Rows on catalogs other than the environment's catalog and `default_catalog` are dropped; `default_catalog` rows are kept only for the environment's MV databases (and catalog-wide forms).
3. A row whose form is not understood (unknown `OBJECT_TYPE`, missing names) is shown on no object but counted and printed in the task log (FR-7).

## BR-G2 Objects (FR-2)
1. Objects are those already in OpenMetadata in `starrocks_prod` / `starrocks_uat`: schemas that are product namespaces or MV databases, and their tables, views and MVs. Grants on objects not in the catalog are ignored. Databases (catalogs) get no property.
2. Kind: an MV is a table with the tag `LakehouseAssetKind.MaterializedView`; a view has `tableType` View; others are tables.

## BR-G3 Effective grants (FR-3, Q4; changed by trial D-1)
StarRocks lists schema- and catalog-wide grants as one row per existing object (trial GT-1), so the grant's form (scope) is not shown.
1. A **table, view or MV** lists, per grantee, the privileges of its `TABLE`, `VIEW` or `MATERIALIZED VIEW` rows (privileges that act on it: `SELECT`, `INSERT`, `DELETE`, `UPDATE`, `ALTER`, `DROP`, `REFRESH`, `EXPORT`, ...).
2. A **schema** lists, per grantee:
   - `USAGE` (and other privileges) on its catalog, written `USAGE (catalog lakehouse)`;
   - privileges on the database itself (`CREATE TABLE`, `CREATE MATERIALIZED VIEW`, `ALTER`, `DROP`, ...), written as they are;
   - for each set of table privileges, the objects of the schema they cover in the catalog: `SELECT (all 18 tables)`, `SELECT, INSERT (3 of 18 tables)`, and likewise `(all 2 materialized views)`. The count is over the schema's objects in OpenMetadata.
3. Left out everywhere: `information_schema` (never listed by StarRocks; kept as a guard) and other databases.

## BR-G4 Grantees (FR-4, Q2, Q3)
1. Group or team: a product role `role_<product>_<role>` shows `role-<product>-<role> / <product>-<role>` (Keycloak group, OpenMetadata team; writers have no team: `role-<product>-writer` only); `bi_<product>_<env>` shows `Metabase <product> <env>`; `role_platform_admin` shows `role-platform-admin`; others are empty.
2. A user with direct privileges is shown as `user '<name>'`.
3. Inheritance: for each RoleEdge chain parent -> ... -> child (role-to-role only, cycles cut), the child gets a row `child via parent` with the parent's privileges; origin as for the parent's row unless the edge itself is not the platform's (no platform role is granted to another role today), then `manual`.
4. Role members (people) are never expanded.

## BR-G5 Origin (FR-5, Q1)
1. The platform's grants are `role_grants(model)` over the product files (the same set the StarRocks bootstrap applies). A read privilege on an object is covered when that set holds it, or `ALL`, for the same role and catalog on the object itself or on a form that includes it (`ALL TABLES IN DATABASE <db>`, `ALL MATERIALIZED VIEWS IN DATABASE <db>`, `... IN ALL DATABASES`, `ALL DATABASES`, `CATALOG`).
2. Covered: `product` if the grantee is a product or Metabase role, `platform` if a platform role.
3. Not covered: `platform` if the grantee is a built-in role or a platform service user (their grants are not in the product model: the audit loader's `INSERT`, built-in admin roles); otherwise `manual`. Grants to `public` are `manual`.
4. A grantee's privileges on one object are split by origin: covered ones in one row, the rest in a `manual` row (Q1).

## BR-G6 Property value and refresh (FR-6, NFR-2)
1. Rows sorted by origin (`product`, `platform`, `manual`), then grantee; privileges sorted; identical rows merged.
2. An object with no rows gets an empty list (not left unset), so a revoked grant disappears.
3. Patch (`/extension/accessGrants`) only when the stored value differs; values are compared after normalising (sorted rows, trimmed strings).
4. The property definition is added to `table` and `databaseSchema` when missing; an existing definition is never changed or removed.
5. Run: daily, as the DAG task `grants` (after `access`, trigger `none_failed`), both environments in one container; no product-script refresh (requirement Q6 = B).

## BR-G7 Failures (FR-7)
1. StarRocks unreachable or a `sys` view refused for an environment: that environment is skipped, its values stay; the other environment still runs; the task exits 1 at the end.
2. A patch refused by OpenMetadata: counted and named; others continue; exit 1.
3. Unparsed grant forms: BR-G1.3 (exit 0, warning).

## BR-G8 Who can change it (FR-8)
Everyone reads it (read-all). Only the sync bot writes it. If OpenMetadata 2.1.1 lets owners or editors edit custom properties (trial GT-3), the next run restores the value; the docs say it is managed.

## BR-G9 Status (FR-9)
`openmetadata-status` prints the `grants` task's last run time and state (as for other tasks) and the number of `manual` rows found in the property over all schemas and tables (read with the admin token).
