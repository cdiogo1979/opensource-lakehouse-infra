# Functional Design — OpenMetadata catalog

Since 2026-12-17 (intent 20261217-openmetadata); data products, domains from the product files and teams as access groups since 2026-12-18 (intent 20261218-openmetadata-data-products, trials T-1 to T-6). Reference for users: `docs/reference/openmetadata.md`. Every rule that depends on OpenMetadata behaviour was checked against a live OpenMetadata 2.1.1 before the code was written (trial T-1 to T-9; the notes are in the intent's archive).

## Responsibility
A searchable catalog of the data products:
- what it covers: their StarRocks tables, views and MVs (prod and uat), the Metabase dashboards and charts in their collections, every Airflow DAG with its runs, profiles and sample rows (refreshed only for tables that changed), the latest table and column lineage from Spark, and the lineage of views and MVs from their definitions;
- access: domains, data products, access groups, admins, owners and who sees data values follow the product files and Keycloak groups. Which team of people works on which data products is kept outside the platform.

It is an optional Compose module (`compose.openmetadata.yml`, profile `openmetadata`), run with `lakehouse.sh start-openmetadata | openmetadata-status [--sync-now] | stop-openmetadata`. `stop` stops it too. It needs StarRocks and Airflow. The catalog is filled by the platform DAG `platform-openmetadata_sync`, not by OpenMetadata's own pipeline service, which is turned off (`PIPELINE_SERVICE_CLIENT_ENABLED=false`).

## Components
| Service | Image | Networks | Memory |
|---|---|---|---|
| `openmetadata` | `docker.getcollate.io/openmetadata/server:2.1.1` (digest) | openmetadata, openmetadata-identity, openmetadata-ingest, openmetadata-web; port `127.0.0.1:${OPENMETADATA_HOST_PORT:-8585}` | 2560m (heap 1G) |
| `openmetadata-migrate` | same image, `./bootstrap/openmetadata-ops.sh migrate`, one-shot | openmetadata | — |
| `openmetadata-db` | `postgres:17.11-alpine3.24` (digest) | openmetadata (internal) | 512m |
| `openmetadata-search` | `opensearchproject/opensearch:3.4.0` (digest), security plugin off, absolute disk watermarks 3gb/2gb/1gb | openmetadata (internal) | 2g (heap 768m) |
| sync task containers | `docker.getcollate.io/openmetadata/ingestion:2.1.1` (digest; `LAKEHOUSE_OPENMETADATA_INGESTION_IMAGE` overrides) with `infra/openmetadata/lakehouse_openmetadata` mounted | openmetadata-ingest (+ openmetadata-identity for `access`) | 1536m each, one at a time |

- **Networks**: the `openmetadata` network is internal. `openmetadata-identity` (core, internal) is joined by Keycloak with the alias `keycloak.localhost`, so the server reaches the browser's issuer `http://keycloak.localhost:8080/realms/lakehouse`. `openmetadata-ingest` (core, internal, `OPENMETADATA_INGEST_SUBNET`, default `10.250.252.0/24`) is joined by the StarRocks FE, the Airflow API server, Metabase, the server and the task containers. `openmetadata-web` carries only the published port, with outbound NAT off.
- **Volumes**: `openmetadata-db-data`, `openmetadata-search-data`; reset deletes them.
- **Sign-in**: Keycloak OIDC (`AUTHENTICATION_PROVIDER=custom-oidc`, confidential client `openmetadata`, `OIDC_TENANT` must be non-empty or the settings are ignored; callbacks `/callback` on `localhost` and `127.0.0.1`). `AUTHORIZER_ADMIN_PRINCIPALS=[admin]`; no password sign-in.
- **Token key**: an RSA pair generated locally (`openmetadata-jwt-private.der`, `-public.der`, `openmetadata-jwt-key-id`), mounted read-only; the server signs bot tokens with it, and `bootstrap-openmetadata.py` mints a 10-minute admin token (`sub` admin, `tokenType` `OM_USER`, issuer `open-metadata.org`) with `openssl dgst -sha256 -sign` for the bootstrap and break-glass.
- **Setup**: `scripts/setup/prepare-openmetadata.py` (secrets, key pair, `openmetadata.env`), `bootstrap-realm.py --openmetadata-secret-file --openmetadata-sync-secret-file` (clients `openmetadata`, `openmetadata-sync`), `reconcile-starrocks-users.py --create-openmetadata` (BR-9), `ensure-broker-viewer.py` run in `airflow-init` with `AIRFLOW_BROKER_VIEWER_USERNAME=openmetadata-ingest` (an Airflow Viewer), `bootstrap-metabase.py` step 6 (group "OpenMetadata ingestion", API key `openmetadata-ingest`, when the module's secrets exist), `infra/openmetadata/bootstrap-openmetadata.py` (bots and default rules, BR-4).

## 1. Domain entities

| Input | Source | Fields used |
|---|---|---|
| Product | `data-products/*.yaml` (`data_products.py`) | `name`; `description`; `domain` (display name; slug via `domain_slug`, the name when absent); prod and uat namespace (catalog `lakehouse` / `lakehouse_uat`) and MV database (`default_catalog`); `groups`; `access.<role>.<env>`; `materialized_views.<role>.<env>` |
| Keycloak membership | `openmetadata-sync` (client credentials; `view-users`, `query-groups`) | enabled, non-service-account members of the role groups and `role-platform-admin`: username, name, email |
| Latest table row | audit prod gold `lineage_table_latest` | `catalog, namespace, table_name, last_written_at, last_run_id, last_dag_id, last_task_id, input_tables` |
| Latest column row | audit prod gold `lineage_column_latest` | `catalog, namespace, table_name, column_name, input_columns, transformations` |

| OpenMetadata entity | Name | Managed by |
|---|---|---|
| Database services | `starrocks_prod`, `starrocks_uat` (databases = catalogs, schemas = namespaces or MV databases) | metadata tasks |
| Dashboard service | `metabase` | `metabase` task |
| Pipeline service | `airflow` (REST API v2, Viewer `openmetadata-ingest`) | `airflow` task |
| Domain `<slug>` (Source-aligned; displayName as written when created, later spellings only noted since 2.1.1 ignores displayName changes; owners the platform admins; description lists its data products, patched because PUT keeps a non-empty one) | one per distinct product `domain`; a hand-made domain with the slug is used, never changed | access sync, product scripts |
| Data product `<product>` (owner `<product>-owner`) | in its product's domain; assets = the product's assets (BR-5) | access sync, product scripts |
| Glossary `<slug>` (displayName the domain's; owners the users of the domain's `<product>-owner` groups; description `... glossary of the domain <display>.`) | one per domain; deleted with its domain only without terms; a hand-made one with the slug is left alone (BR-D11) | access sync, product scripts |
| Policy and role `lakehouse-glossary-owner` (default role of Organization): `Create`/`EditAll` on `glossary` (the UI's "Add term" asks for `Create` on the glossary itself), `Create`/`EditAll`/`Delete` on `glossaryTerm`, both `isOwner()`; terms inherit the glossary's owners | | access sync |
| Policy and role `lakehouse-read-all` (default role of Organization; BR-4.3) | | access sync |
| Access groups `<product>-owner`, `-developer`, `-analyst` (Group, parent Organization, no domain) | members from Keycloak; default roles. No Department teams (removed by the 2026-12-18 migration) | access sync |
| Classifications `LakehouseEnvironment` (`prod`, `uat`), `LakehouseProduct` (one tag per product, mutually exclusive), `LakehouseAssetKind` (`MaterializedView`) | | access sync |
| Policy and role `<product>-values-<env>` (tables and MVs), `-tables` or `-mvs` (one kind only) | one per grant kind: a shared name made one policy overwrite the other (fixed 2026-12-18) | access sync |
| Policy and role `lakehouse-table-read` (default role of Organization): allow `ViewAll` on `table`; deny `ViewSampleData`, `ViewDataProfile` on `table` with `!isBotUser() && !(<value condition> && hasAnyRole('<value role>') || ...)` | BR-4.4 | access sync |
| Lineage edges with `lineageDetails.source=SparkLineage`, description starting `lakehouse-latest-lineage` | | lineage task |
| Custom property `accessGrants` ("Access grants", type `table-cp`, columns Grantee, Group or team, Privileges, Origin, Grantable) on `table` and `databaseSchema` | added when missing, never changed or removed; values on the product schemas, tables, views and MVs of prod and uat (BR-11) | grants task |
| Bots `ingestion-bot` (OpenMetadata's) and `lakehouse-sync-bot` (admin flag) | tokens in `.runtime/credentials/openmetadata-{ingestion,sync}-bot-token` | bootstrap |

Everything the platform manages (domains, data products, teams, policies, roles) has a description starting with `Managed by the lakehouse platform`; only those are ever removed. Users are never deleted. `admin`, `ingestion-bot` and `lakehouse-sync-bot` are never changed by the access sync.

## 2. Business rules

### BR-1 Scope
1. Every product file; environments `prod` and `uat`; never `dev`, the audit catalogs or `information_schema`.
2. StarRocks: per environment, one workflow per catalog (`databaseName` = the catalog, `SET CATALOG` through the connection's `init_command`); exact, anchored schema filters for the products' namespaces and MV databases, so a product name that prefixes another never matches it. Fully qualified name: `<service>.<catalog>.<namespace>.<table>`; MVs `<service>.default_catalog.<mv database>.<mv>`.
3. Metabase: collections `<product>` and below (exact project filter), with `lineageInformation.dbServicePrefixes` pointing at the StarRocks services; deleted charts marked; data models included.
4. Airflow: every DAG, its tasks and the last 10 runs.

### BR-2 Configurations (`configs.py`, pure)
Built at run time from the product files and secret files, deterministic, secrets only in memory. Each catalog's workflow has an exact `databaseFilterPattern` for its catalog (the profiler and sampler walk the service's tables in OpenMetadata, which hold both catalogs) and runs in its own spawned process (`workflows.py`): OpenMetadata caches SQLAlchemy engines by URL, and the catalogs differ only in `init_command`, so a second workflow in one process kept the first one's catalog. A workflow with any failed record fails its task (OpenMetadata's own status passes below its success threshold; a table left out would wait for its next write), naming only the first failed entity. StarRocks verifies TLS against its CA. Profiler: `profileSampleConfig` STATIC with 10% PERCENTAGE and an explicit metric list without median, quartiles, inter-quartile range and histogram (their SQL fails on StarRocks external catalogs), and `threadCount` 1 (five threads with the audit product's hourly runs pushed the FE past its 3 GiB limit in Build and Test). Sample rows: an AutoClassification workflow with `storeSampleData`, 20 rows, classification off.

Incremental data values (`freshness.py`): the sampler and the profiler read only tables written after their latest profile (`tableProfile/latest`), never profiled, or last profiled more than 7 days ago. Last write is the newest Iceberg snapshot (`<table>$snapshots`) or the MV's `LAST_REFRESH_FINISHED_TIME`, both as ages against StarRocks' `NOW()` (no time zone involved). The selection is passed as exact FQN patterns (`useFqnForFiltering`); a catalog with nothing selected is left out and a task with nothing selected skips (exit 3). MVs refresh hourly, so they are read on every run. Metadata ingestion stays a full pass (58 tables per environment; OpenMetadata only versions what changed).

View and MV lineage: `starrocks_lineage_<env>` runs the `starrocks-lineage` source with `processViewLineage`, `incrementalLineageProcessing` (only definitions that are new or changed) and `overrideViewLineage`; query-log, stored-procedure and cross-database lineage are off. It parses the DDL the metadata workflow stored (`schemaDefinition`) and adds table and column edges with source `ViewLineage`, which the Spark lineage publish never touches. Its connection test logs an ERROR about the StarRocks audit log: `srv-openmetadata` has no access to it on purpose. The SQL parsers' loggers (sqlfluff, sqlglot, sqllineage) are set to ERROR: they dump whole parse trees.

### BR-3 Domains, teams, users (`access.py`)
1. One domain and team per product; role teams for owner, developer and analyst; their members are the enabled members of the Keycloak groups. Writers get no team.
2. Missing users are created from Keycloak (name, display name, email); one without an email is skipped and reported.
3. Members of `role-platform-admin` get `isAdmin`, set and cleared by `lakehouse-sync-bot` (the ingestion bot gets 403 on it).
4. Managed domains, teams, policies and roles that no product describes are removed; a removed product's domain and teams go once its assets have left.

### BR-4 Permissions
1. Everyone reads metadata. OpenMetadata's defaults are narrowed (`DEFAULT_RULES`, by `bootstrap-openmetadata.py` and again each access run): `OrganizationPolicy-ViewAll-Rule` loses `ViewSampleData` and `ViewDataProfile`; `DataConsumerPolicy-EditRule` keeps only views; `OrganizationPolicy-Owner-Rule` lets owners (the owner team's members) edit description, tags, owners and glossary terms; developers get the same through `<product>-editor` (BR-5).
2. Data values: per product and environment, a policy and role `<product>-values-<env>` allows `ViewSampleData`, `ViewDataProfile` on tables matching `matchAllTags('LakehouseProduct.<product>', 'LakehouseEnvironment.<env>')`. For tables and views (`access` not `none`) the condition adds `&& !matchAnyTag('LakehouseAssetKind.MaterializedView')`; for MVs (`materialized_views` not `none`) the MV tag is part of `matchAllTags`. The role is a default role of each qualifying role team. A domain condition is not used: `hasDomain()` lets assets without a domain through.
3. Everyone reads all metadata: policy and role `lakehouse-read-all` (`READ_ALL`), a default role of Organization added by each access run (other default roles kept), allows `ViewAll` on the resources of `GET /v1/policies/resources` that have no `ViewSampleData` or `ViewDataProfile` operation, minus `READ_ALL_EXCLUDED` (profiles, test results, queries, audit logs, conversations, admin entities) and every `*Service`. Without it a data product or domain page fails with 403: its fields (assets, experts, followers) need `ViewAll`, which step 1 removes from the defaults (found after the data products release, 2026-12-18).
4. Tables: everyone gets `ViewAll` (role `lakehouse-table-read`); the UI's schema table list asks for `certification`, which 2.1.1 maps to `ViewAll` (not configurable). `ViewAll` matches every view operation, so a deny rule mirrors the value roles: sample rows and profiles are denied unless the table matches a value role's condition and the user holds that role, or the user is a bot. Checked live: the same users see the same values as with the value roles alone.
5. Two bots: `ingestion-bot` runs connectors, profiler and samples; `lakehouse-sync-bot` (admin) runs access and lineage.

### BR-5 Asset assignment (`access_model.asset_patch`, pure)
Schemas (`databaseSchema`: a product's namespace or MV database, same lookup as tables) and tables, views and MVs by service and schema; databases are shared StarRocks catalogs and get nothing; dashboards by collection, with their charts; pipelines by DAG id prefix `<product>-main-` / `<product>-uat-` (`platform-*` DAGs get no domain). One JSON-patch: the product's domain (slug); tags `LakehouseProduct.<product>`, `LakehouseEnvironment.<env>`, plus `LakehouseAssetKind.MaterializedView` for MVs, keeping tags of other classifications; owner the team `<product>-owner` only when the asset has no owners or only platform teams. One team: OpenMetadata 2.1's entity rule "Multiple Users or Single Team Ownership" refuses two owning teams (400). Developers edit through the role `<product>-editor` (policy: `EditDescription`, `EditTags`, `EditOwners`, `EditGlossaryTerms` on tables, schemas, dashboards, charts and pipelines with `matchAnyTag('LakehouseProduct.<product>')`), a default role of `<product>-developer`. Unmatched assets are counted.

### BR-D Domains, data products and access groups (`access_model.desired_catalog`, `plan_catalog`, pure; `access.py` applies)
1. One managed domain per distinct domain slug of the product files; one managed data product per product, in its domain, owned by `<product>-owner`, holding exactly the product's assets (prod and uat schemas, tables, views, MVs, dashboards, charts, pipelines; databases are shared and never assigned).
2. Run order: users, admins, access groups (re-parented to Organization, domains removed, then managed Department teams without children deleted, no `recursive`); domains (create, update; a hand-made domain is `use`d); data products (create; move by `PATCH /domains`, the assets follow; a hand-made one with the name is a `conflict`, left alone); asset patches (an asset in another product's managed data product leaves it first; a 400 from the domain rule is counted as a conflict); data product asset lists (`PUT /v1/dataProducts/{name}/assets/add|remove`, read from `GET /v1/dataProducts/name/{name}/assets`); deletes of data products no file describes (emptied first); deletes of managed domains no product uses, only when no data product is left in them (`keep` otherwise).
3. OpenMetadata 2.1.1 facts behind the order (trials): an asset joins a data product only in the data product's domain, and can't change domain while in a data product of another; moving a data product moves its assets; deleting a domain, even without `recursive`, deletes its data products and clears its assets' domain; a Group may sit directly under Organization.
4. The product scripts run the whole access sync from the host as their last step (`scripts/operations/openmetadata-product-sync.py`: OpenMetadata at `127.0.0.1:${OPENMETADATA_HOST_PORT}`, Keycloak at `keycloak.localhost:8080`, tokens from `.runtime/credentials`; about 2 s). OpenMetadata not running or not installed: a notice, exit 0. A failure: exit 1, other components stay applied. `--dry-run` prints the plan; `--exclude` leaves the product being removed out.
5. Nothing hand-made (domains, data products, teams and their links) is changed or deleted; notes report hand-made domains used, conflicts, kept domains and Departments with child teams.
6. Glossaries: one per domain, slug and displayName the domain's, owned by the users of the domain's `<product>-owner` groups (one owning team is the 2.1.1 limit, so users, not teams), applied after the catalog deletes. A domain delete keeps its glossary; the sync deletes it only when it has no terms, otherwise a note. Creating a glossary stays with admins (the UI offers owners no way to create one).

### BR-6 Latest lineage (`lineage.py`)
1. Rows kept: prod or uat namespaces of products; others counted. Inputs outside scope (dev) are skipped and reported.
2. One edge per (input table, target table), with column lineage (input columns of that input table, `function` = transformations), pipeline `airflow.<last_dag_id>` when set, task, run and time in the description.
3. Existing platform edges into each target are found with `GET /v1/lineage/table/{id}?upstreamDepth=1&downstreamDepth=0`; latest edges are PUT; platform edges not in the latest set (or into targets that left the gold rows) are deleted by table pair. Only edges with the platform marker are touched.
4. Safety: an empty or failed gold read changes nothing and fails the task. Tables not yet in OpenMetadata are skipped and reported.

### BR-7 DAG `platform-openmetadata_sync` (`infra/airflow/platform_dags/openmetadata_sync.py`)
1. Local bundle `platform` (first in the bundle list; `LocalDagBundle` at `/opt/airflow/platform_dags`); created paused; `start-openmetadata` unpauses it and triggers the first run, `stop-openmetadata` and `stop` pause it.
2. Schedule `0 3 * * *`; `max_active_runs=1`; `max_active_tasks=1` (one ingestion container at a time; T-9 memory); retries 1.
3. Order: `starrocks_metadata_{prod,uat}` and `airflow` first; `metabase` after the metadata tasks (`ALL_DONE`); `access` after metadata, airflow and metabase when none failed (`NONE_FAILED`); `starrocks_lineage_<env>` after `starrocks_metadata_<env>`; `starrocks_samples_<env>` after `access` succeeded, then `starrocks_profiler_<env>` (`NONE_FAILED`: after samples succeeded or skipped; samples run first because the profiler moves the profile time the selection reads); `lineage` after metadata and airflow succeeded; `grants` after `access` (`NONE_FAILED`).
4. Each task runs `python -m lakehouse_openmetadata <task> [--environment]` in a container through the Docker SDK: name `lakehouse-om-<task>[-<env>]-<sha256(run_id)[:12]>` (every other sync container of the DAG is removed first: a task Airflow killed leaves its container running; the container is also removed on SIGTERM), read-only mounts of the package, `data_products.py`, `data-products/`, the StarRocks CA and only that task's secret files (`TASK_SECRETS`); `grants` also gets `infra/starrocks` and the `infra/products` directory (volumes are keyed by host path: binding `data_products.py` a second time replaced its first bind and broke the first deployed run, 2026-12-18). Output is redacted (`lakehouse_dags.redact`) before it reaches the task log. Exit 0 done, 3 skip (`AirflowSkipException`), other failed. `metabase` exits 3 when Metabase isn't reachable. Paths on the host come from `LAKEHOUSE_HOST_ROOT`.

### BR-8 StarRocks service users (reconciler)
`'srv-openmetadata'@'<ingest subnet>'`, role `openmetadata_reader`: catalog USAGE and SELECT on each product's prod and uat namespaces and MV databases. `'srv-openmetadata-lineage'@'<ingest subnet>'`, role `openmetadata_lineage`: SELECT on the audit product's two gold lineage tables. `'srv-openmetadata-grants'@'<ingest subnet>'`, role `openmetadata_grants`: SELECT on `sys.grants_to_roles`, `sys.grants_to_users`, `sys.role_edges` only (through `Model.table_readers`). Created only by `--create-openmetadata`; the scheduled sync keeps their grants and never drops them. The ingest subnet must not overlap the agent or BI subnets.

### BR-9 Secrets and logs
Secrets in `.runtime/credentials/` (0600); containers mount staged read-only copies from `.runtime/container-mounts/openmetadata/`; the server's values only in `openmetadata.env` (0600). Never in environment variables of task containers, command lines or logs. The runner prints configurations with input values hidden. Sample rows never appear in logs.

### BR-11 Access grants (`grants_model.py` pure, `grants.py`; intent 20261218-openmetadata-starrocks-grants)
1. One read per run of `sys.grants_to_roles`, `sys.grants_to_users`, `sys.role_edges` as `srv-openmetadata-grants`. StarRocks 4.1.7 lists schema- and catalog-wide grants as one row per existing object and never lists the `information_schema` grants; `SHOW GRANTS` needs `GRANT` on `SYSTEM`, so the grant's form (scope) is not shown (trial, decision D-1). Rows of an unknown form are left out and counted.
2. Objects: the product schemas (namespaces, MV databases) of `starrocks_prod` / `starrocks_uat` already in OpenMetadata, and their tables, views and MVs. A table lists per grantee the privileges of its own rows; a schema lists catalog privileges (`USAGE (catalog c)`, only for grantees with something in the schema), schema privileges, and per grantee the table and MV privileges with coverage (`SELECT (all 18 tables)`, `INSERT (1 of 18 tables)`).
3. Grantees: product role `role_<product>_<role>` labelled `role-<product>-<role> / <product>-<role>` (writers: group only); `bi_<product>_<env>` `Metabase <product> <env>`; users `user '<name>'`; role-to-role inheritance as `<child> via <parent>` (role-to-user edges, the people, never expanded).
4. Origin: `product` or `platform` when `role_grants(build_model(products))` (the StarRocks bootstrap's own set, imported) holds the privilege or `ALL` on the object or a form that includes it; built-in roles and platform service users (audit loader, BI and OpenMetadata users) `platform`; everything else `manual`, inherited rows included. Extra privileges of a product role are a separate `manual` row.
5. Write: the property is added to the types when missing; an object is patched only when its normalised rows differ; no rows is an empty list. A failed read fails the task and changes nothing; a refused patch is listed, the rest continue, exit 1.
6. Only admins and the sync bot write it (owners, developers, analysts have no `EditCustomFields`, trial GT-3); everyone reads it.

### BR-12 Glossary setup (`glossary_setup_model.py` pure, `glossary_setup.py`; intent 20261221-openmetadata-glossary-stewardship)
Run by the access task after its classifications: relation types with inverses, `glossaryTerm` custom properties, the classifications `LakehouseColumnStatus`, `LakehouseLayer`, `LakehouseLifecycle`, the tag `Certification.Certified`, and a deprecation step in OpenMetadata's `GlossaryTermApprovalWorkflow` (a term with a `replacedBy` relation is set to `Deprecated`; only that workflow may change a term's status). Managed objects carry the marker; others are kept and reported; a second run writes nothing. Details and the rules they serve: `glossary-stewardship.md`.

### BR-10 Status (`openmetadata-status`, `scripts/operations/openmetadata-status.py`)
Service health, DAG paused state, last runs and task states (through the scheduler's CLI), catalog counts, the Access grants count (schemas and tables holding it, `manual` rows), the `Glossary setup` line (missing items and conflicts), and data products per domain with hand-made ones marked (through a minted admin token). `--sync-now` triggers a run.

## 3. Testable properties (PBT partial: PBT-02, -03, -07, -08, -09)
| Function | Properties |
|---|---|
| Configurations | Round trip; product order doesn't change the output; filters match exactly the in-scope names (prefix products included) |
| Value grants and conditions | A role team gets `<product>-values-<env>` iff its access (tables) or MV access (MVs) for `<env>` isn't `none` |
| `asset_patch` | Applying it gives the target tags and domain; other classifications kept; people's owners kept |
| `domain_slug` | Always a clean name (`^[a-z][a-z0-9-]{1,63}$`, no `--`, no edge hyphen); a product name is its own slug; idempotent; a file's `domain` round-trips |
| `plan_catalog` | Converges and a second plan has only notes; hand-made entities only `use`d or in `conflict`; a domain is deleted only after the moves out of it and never while a data product would stay in it; no hand-made data product lost |
| `data_product_asset_changes` | Applying them gives exactly the wanted assets |
| Table selection (`needs_profile`) | Never profiled or older than 7 days: always read; otherwise read iff written after the profile |
| Lineage publish | Permutation invariance; `latest ∩ stale = ∅`; only marked edges deleted; empty read changes nothing |
| Admin token | Verifies with the public key (openssl) |
| Access grants (`grants_model`) | Rows sorted, unique and independent of input order; rows only on their own object; the bootstrap's grants alone give no `manual` row (oracle); one extra privilege adds exactly one `manual` row; schema coverage counts exact; inheritance ends on cycles; property round trip; a second run writes nothing |

Tests: `tests/openmetadata/` and the module contract tests (Compose, bundle list, StarRocks grants, Metabase, reset).

## 4. Errors and edge cases
| Case | Behaviour |
|---|---|
| OpenMetadata down | Tasks fail at their first call; nothing removed. The product scripts' OpenMetadata step prints a notice and succeeds |
| Hand-made data product with a product's name, or a managed domain still holding one | Left alone and reported; the task succeeds |
| StarRocks down | Metadata tasks fail; access, view lineage, profiler, samples and lineage don't run |
| Table written but snapshot read fails | Its write time is unknown: read again only when never profiled or after 7 days |
| Metabase stopped | `metabase` skipped; the rest runs |
| Audit gold empty or changed | `lineage` fails; existing edges kept |
| Docker disk above OpenSearch watermarks | Index writes blocked until space is freed (absolute watermarks keep this rare) |
| Memory short | A task is OOM-killed (137) and retried once; recommend 20 GiB for Docker |
