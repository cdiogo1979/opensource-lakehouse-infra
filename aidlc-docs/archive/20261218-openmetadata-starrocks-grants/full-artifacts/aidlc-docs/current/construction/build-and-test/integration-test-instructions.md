# Integration Test Instructions: openmetadata-starrocks-grants

On the running platform, with the worktree's code (Build and Test) or after deploy (the DAG):
1. Run the `grants` task twice: the first run adds the property to `table` and `databaseSchema` and writes every product schema, table and MV of prod and uat; the second writes nothing (`changed: 0`).
2. Read a table, a schema and an MV (`GET /v1/tables/name/<fqn>?fields=extension`): product roles with their groups and teams, `openmetadata_reader` and `role_platform_admin` as `platform`, no `manual` rows; the schema shows `USAGE (catalog ...)`, schema privileges and `(all N tables)`.
3. Hand-made grant (platform admin, in a StarRocks client): `CREATE ROLE aidlc_trial_grants; GRANT SELECT ON TABLE lakehouse.default_lh.tpch_nation TO ROLE aidlc_trial_grants;` Run the task: the table and its schema get a `manual` row (`SELECT`, `SELECT (1 of 18 tables)`), 2 objects changed. Then `DROP ROLE aidlc_trial_grants;`, run again: the rows are gone, 2 objects changed.
4. `openmetadata-status`: the Access grants line with the manual count.
5. After deploy: the DAG's `grants` task succeeds after `access`.
