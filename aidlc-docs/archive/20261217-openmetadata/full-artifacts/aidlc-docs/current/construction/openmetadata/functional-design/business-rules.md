# Business Rules: `openmetadata`

Rules marked **(trial)** named a behaviour whose OpenMetadata mechanism the trial in Code Generation step 1 had to confirm. All were confirmed; each now names its mechanism (details in `../trial/trial-findings.md`).

## BR-1 Scope of ingestion
1. Products: every product file. Environments: `prod` and `uat` only.
2. StarRocks: per environment, the product's namespace in the environment's Iceberg catalog (tables and views) and its MV database in `default_catalog`. Nothing else: no other namespace, no audit catalogs, no `information_schema` assets, no `dev`.
3. Metabase: the collection `<product>` and its sub-collections (`<env> metrics` and what people save there), for each product (Q4). Personal collections and anything outside the products' collections are left out.
4. Airflow: every DAG, with its tasks and the last 10 run statuses.

## BR-2 Configuration generation (`starrocks_*_config`, `metabase_config`, `airflow_config`; pure)
1. Built at run time from the product files and the secret files; nothing written to disk; secrets only in memory.
2. StarRocks connections verify TLS against the StarRocks CA.
3. Database and schema filters are exact names (anchored patterns), built from BR-1.2; a product name that is a prefix of another must not match it.
4. Profiler: 10% sample of each table (Q2; `profileSampleConfig` STATIC, PERCENTAGE), table and column metrics from an explicit list without median, quartiles, inter-quartile range and histogram (their SQL fails on StarRocks external catalogs). Sample rows: a separate AutoClassification workflow storing 20 rows per table (Q1), classification off. Both run only on BR-1.2 assets.
6. StarRocks connection: one workflow per catalog, `databaseName` = the catalog, session `SET CATALOG` through `init_command`.
5. Same products and secrets give the same configuration (deterministic order); a generated configuration parses back to the same structure (round trip).
7. **(Build and Test, user-approved 2026-12-18)** Incremental data values: the sampler and the profiler read only the tables written after their latest profile, never profiled, or whose latest profile is older than 7 days. Last write: newest Iceberg snapshot (`<table>$snapshots`) or the MV's last finished refresh, as an age from StarRocks' own `NOW()`; last profile: `tableProfile/latest`. The selected tables are given as exact FQN patterns (`useFqnForFiltering`); a catalog with none is left out; a task with none exits 3 (skip).
8. **(Build and Test, user-approved 2026-12-18)** View and MV lineage: one `starrocks-lineage` workflow per environment with `processViewLineage`, `incrementalLineageProcessing` (only new or changed definitions) and `overrideViewLineage`; query-log, stored-procedure and cross-database lineage off. Edges have source `ViewLineage` and are never touched by BR-7.

## BR-3 Domains, teams and users (`desired_access`, `plan_access`; pure)
1. One domain and one team `<product>` per product; role teams `<product>-owner`, `<product>-developer`, `<product>-analyst` under it.
2. Role team members are the enabled members of the product's Keycloak group for that role. A person in several groups is in several teams.
3. Users who are in a role team and don't exist in OpenMetadata are created from Keycloak (username, display name, email) (Q3). A user without an email is skipped and reported.
4. Admins: the enabled members of `role-platform-admin` get the user's admin flag (`isAdmin`), set and cleared by the access sync as `lakehouse-sync-bot` **(trial: confirmed)**. `AUTHORIZER_ADMIN_PRINCIPALS` holds only the initial `admin`.
5. Removal: memberships, role assignments, teams, domains and roles the platform manages that no product file or group describes are removed and reported. Users are never deleted (OpenMetadata keeps their edits' history); a user who left every group just has no team.
6. A product being removed: its domain, teams and roles are removed after its assets have left OpenMetadata (its services no longer list them).

## BR-4 Permissions
1. Everyone signed in reads all metadata (names, types, descriptions, tags, owners, lineage, pipelines, dashboards).
2. Owner and developer teams own their product's assets and edit their description, tags, owners and glossary terms (`OrganizationPolicy-Owner-Rule`). Other people edit nothing: the default `DataConsumerPolicy-EditRule` is narrowed to views. Nobody but admins changes services, ingestion, policies, teams or domains.
3. **Data values** (sample rows and profiles) of an asset in `<env>` are visible to admins and to members of `<product>-<role>` where `access.<role>.<env>` isn't `none` (for tables and views) or `materialized_views.<role>.<env>` isn't `none` (for MVs) — never wider than the access levels. Everyone else sees no values **(trial: confirmed)**. Mechanism: `OrganizationPolicy-ViewAll-Rule` is narrowed to `ViewBasic, ViewUsage, ViewTests, ViewQueries, ViewCustomFields, ViewProfilerGlobalConfiguration`; per product and environment a policy and role `<product>-values-<env>` allows `ViewSampleData, ViewDataProfile` on tables with condition `matchAllTags('LakehouseEnvironment.<env>', 'LakehouseProduct.<product>')`, given to the role teams through their default roles. A domain condition isn't used: `hasDomain()` lets assets without a domain through.
4. Two bots **(trial: confirmed)**: `ingestion-bot` (OpenMetadata's ingestion role) runs the connectors, profiler and samples; `lakehouse-sync-bot` (admin flag) runs the access sync and the lineage publish, which change teams, roles, policies, admin flags and lineage. Their tokens are separate secret files.

## BR-5 Asset assignment (`assign_assets`)
1. Tables, views and MVs: by service and schema → product and environment (BR-1.2); domain `<product>`, owners the teams `<product>-owner` and `<product>-developer`, tags `LakehouseEnvironment.<env>` and `LakehouseProduct.<product>` (classification `LakehouseProduct`, mutually exclusive, one tag per product).
2. Dashboards and charts: by their collection → product; same domain and owner.
3. Pipelines: DAG id `<product>-main-*` or `<product>-uat-*` → product; `platform-*` DAGs → no domain, owned by admins.
4. Owners and tags set by people on an asset are kept; the platform sets the owner only when it is empty or is another platform team (an asset moved between products).
5. Assets that match no product are left unassigned and counted in the status.

## BR-6 Lineage mapping (`to_edges`; pure)
1. Rows kept: `catalog` in {`lakehouse`, `lakehouse_uat`} and `(catalog, namespace)` a product's prod or uat namespace. Others are ignored and counted.
2. Input tables: `input_tables` split on `, `; each `catalog.namespace.table` maps to a table name in the environment's service. An input outside BR-1.2 (for example dev) is skipped and reported.
3. One edge per (input table, target table).
4. Column lineage on that edge: for each target column with input columns, the input columns that belong to that input table; `function` = the column's `transformations` string. A column with no input columns adds nothing.
5. Pipeline: when `last_dag_id` is set, the edge carries the pipeline `airflow.<last_dag_id>`; the task (`last_task_id`) and the run (`last_run_id`) go in the edge description.
6. Name mapping **(trial: confirmed)**: a StarRocks table's fully qualified name is `<service>.<catalog>.<namespace>.<table>` (service `starrocks_<env>`); an MV is `<service>.default_catalog.<mv database>.<mv>`. One function.
7. Same rows in any order give the same edges.

## BR-7 Latest lineage and stale edges (`stale_edges`; pure)
1. Every target table in the gold rows gets exactly the edges of its latest write.
2. A platform-published edge into a target is removed when the target's latest write doesn't include its input; when the target is no longer in the gold rows at all, its platform-published edges are removed too.
3. Only edges carrying the platform's source marker are ever removed **(trial: confirmed; `lineageDetails.source` = `SparkLineage` and a description starting with `lakehouse-latest-lineage`)**. Edges from view SQL, Metabase or people are never touched.
4. **Safety**: if the gold read returns no rows, or fails, nothing is added or removed and the task fails.
5. Missing tables (not yet ingested) are skipped: their edges are neither added nor counted as stale, and they are reported.

## BR-8 DAG `platform-openmetadata_sync`
1. Daily; `max_active_runs` 1; on demand by `openmetadata-status --sync-now`.
2. Order: `starrocks_metadata_{prod,uat}` and `airflow` first; `metabase` after the StarRocks metadata; `access` after those when none failed; `starrocks_lineage_<env>` after `starrocks_metadata_<env>`; `starrocks_samples_<env>` only after `access` succeeded, then `starrocks_profiler_<env>` when samples succeeded or skipped (`NONE_FAILED`; samples first because the profiler moves the profile time BR-2.7 reads); `lineage` after the StarRocks metadata and `airflow` succeeded.
7. The DAG has `max_active_tasks=1` (one ingestion container at a time, without a pool to create), each container limited to 1536 MiB (T-9).
3. A task container exits 0 (done), 3 (skip, with the reason as its last log line) or other (failed). Exit 3 becomes an Airflow skip.
4. `metabase` exits 3 when Metabase isn't reachable.
5. Containers are named `lakehouse-om-<task>-<sha256(run_id)[:12]>`, labelled with DAG and run, removed at the end; a container of the same task left by an earlier attempt is removed first.
6. Paused while the module is stopped; `stop-openmetadata` pauses it, `start-openmetadata` unpauses it.

## BR-9 Service users (StarRocks reconciler)
1. Present only while the module is enabled; host part `OPENMETADATA_INGEST_SUBNET`.
2. `srv-openmetadata`: `SELECT` on each product's prod and uat namespaces (Iceberg catalogs) and MV databases, plus the catalog `USAGE` those need. Nothing else.
3. `srv-openmetadata-lineage`: `SELECT` on the audit product's prod `lineage_table_latest` and `lineage_column_latest` only (when the audit product exists; otherwise the lineage task fails with that reason).
4. Passwords generated once into `.runtime/credentials/` (600), changed only by rotation.

## BR-10 Secrets and logs
1. Secret files are mounted read-only into the containers that need them; never in environment variables, command lines or logs.
2. Task logs are redacted with the platform's redaction (tokens, passwords, connection strings).
3. Sample rows never appear in task logs.

## BR-11 Status (`openmetadata-status`)
Health of the three services; DAG paused or not; last run per task with time and outcome; counts (tables per environment, dashboards, pipelines, platform lineage edges, unassigned assets); skips and missing names from the last run.
