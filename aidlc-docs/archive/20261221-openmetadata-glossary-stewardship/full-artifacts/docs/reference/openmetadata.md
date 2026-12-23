# OpenMetadata catalog

Reference: a metadata catalog of the data products, with their StarRocks tables, views and materialized views, Metabase dashboards, Airflow DAGs and the latest lineage of every table. Back to the [README](../../README.md).

The module is OpenMetadata 2.1.1 with its own Postgres database and OpenSearch index. A platform DAG fills it every day:

| Service | What it does | Reaches |
|---|---|---|
| `openmetadata` | The catalog UI and API, on `localhost` only (network `openmetadata-web` carries the published port and has no outbound NAT). People sign in with Keycloak. | Its database and search, Keycloak (`openmetadata-identity`), the ingestion network |
| `openmetadata-db` | The catalog's data: entities, descriptions, owners, tags, lineage, policies. | Nothing (internal network) |
| `openmetadata-search` | OpenSearch, the catalog's search index. | Nothing (internal network) |
| DAG `platform-openmetadata_sync` | Daily at 03:00 UTC, and on demand. Each task runs in a one-off container of the pinned ingestion image. | StarRocks, Airflow's API, Metabase, Keycloak, OpenMetadata (network `openmetadata-ingest`) |

It is a separate module: `start` never starts it. At rest it uses about 2.8 GiB (server 1.2, OpenSearch 1.5, Postgres 0.1). While the sync runs, one more container uses up to 1.5 GiB. With the platform, Metabase and the audit product's hourly runs, give Docker at least 20 GiB.

## Start, use, stop

1. **Start it** on a running platform with StarRocks and Airflow:

   ```sh
   ./scripts/lakehouse.sh start-openmetadata    # pulls about 8 GB of images the first time
   ./scripts/lakehouse.sh openmetadata-status   # services, the sync DAG's last run, catalog counts
   ```

   `start-openmetadata` does the following, in order:
   - creates the module's secrets;
   - creates the Keycloak clients `openmetadata` and `openmetadata-sync`;
   - creates the StarRocks roles and users;
   - updates Airflow (the platform DAG bundle, and the Viewer `openmetadata-ingest`);
   - gives Metabase its ingestion key, if Metabase is running;
   - starts the module and bootstraps it (`infra/openmetadata/bootstrap-openmetadata.py`);
   - unpauses the sync DAG and triggers its first run.

   The first start after an upgrade recreates Keycloak, the StarRocks FE and Airflow's API server, scheduler and DAG processor once, so they join the module's networks and mounts. Sign-ins, queries and DAG runs pause for about a minute while that happens.

2. **Use it.** Open <http://localhost:8585> (the sign-in callback is registered for `localhost` and `127.0.0.1`) and sign in with Keycloak. Your account is created at your first sign-in.
   - **Explore**: services `starrocks_prod` and `starrocks_uat` hold databases named after the StarRocks catalogs (`lakehouse`, `lakehouse_uat`, `default_catalog` for the MVs), and in them each product's namespace or MV database. `metabase` holds the dashboards and charts of the product collections. `airflow` holds every DAG with its tasks and last 10 runs.
   - **Domains and data products**: each product is a data product, in the domain its product file names (`domain`; the product name when absent). Several products may share a domain. The data product holds the product's prod and uat schemas (its namespaces and MV databases), tables, views and MVs, its Metabase dashboards and charts, and its Airflow DAGs; it is owned by `<product>-owner`. Its assets carry the tags `LakehouseProduct.<product>` and `LakehouseEnvironment.<env>`; MVs and MV databases also carry `LakehouseAssetKind.MaterializedView`. Databases (the StarRocks catalogs) are shared by every product, so they have no domain or data product. See [Domains and data products](#domains-and-data-products).
   - **Lineage**: table-to-table edges with column lineage and the DAG that last wrote the table. Metabase charts and dashboards are linked to the tables they read.

3. **Stop it**:

   ```sh
   ./scripts/lakehouse.sh stop-openmetadata     # pauses the sync DAG; database and index are kept
   ```

   `./scripts/lakehouse.sh stop` stops it too.

To sync now, for example after adding a product: `./scripts/lakehouse.sh openmetadata-status --sync-now`.

## The sync

```mermaid
flowchart LR
    MP["starrocks_metadata_prod"] --> MB["metabase"]
    MU["starrocks_metadata_uat"] --> MB
    MP --> AC["access"]
    MU --> AC
    AF["airflow"] --> AC
    MB --> AC
    MP --> VLP["starrocks_lineage_prod"]
    MU --> VLU["starrocks_lineage_uat"]
    AC --> SP["starrocks_samples_prod"] --> PP["starrocks_profiler_prod"]
    AC --> SU["starrocks_samples_uat"] --> PU["starrocks_profiler_uat"]
    MP --> LN["lineage"]
    MU --> LN
    AF --> LN
    AC --> GR["grants"]
```

Text alternative: the StarRocks metadata tasks (prod, uat) and the Airflow task run first. The Metabase task runs after the StarRocks metadata. The access task runs after all of them, unless one failed. Each environment's view lineage task runs after its metadata task. Each environment's sample task runs only after the access task succeeded, and its profiler task after the sample task succeeded or was skipped. The lineage task runs after the StarRocks metadata and Airflow tasks. The grants task runs after the access task, unless it failed.

| Task | Does | As |
|---|---|---|
| `starrocks_metadata_<env>` | Tables, views and MVs of the products' `<env>` namespaces and MV databases, with columns; removed tables are marked deleted. | StarRocks `srv-openmetadata` |
| `airflow` | Every DAG, its tasks and last 10 runs (REST API v2). | Airflow Viewer `openmetadata-ingest` |
| `metabase` | Dashboards, charts and their lineage to tables in the collections `<product>` and below. It is skipped (not failed) when Metabase isn't running. | Metabase API key `openmetadata-ingest` |
| `access` | Access groups, users, admin flags, value roles, tags, domains, data products and asset ownership (below). | Keycloak `openmetadata-sync`, OpenMetadata `lakehouse-sync-bot` |
| `starrocks_lineage_<env>` | Lineage of views and MVs: table and column edges from each definition into the view or MV (source `ViewLineage`). Only new or changed definitions are parsed. Its log shows an expected ERROR about the StarRocks audit log, which `srv-openmetadata` may not read. | `srv-openmetadata` |
| `starrocks_samples_<env>` | 20 sample rows per changed table (below; no auto-classification). | `srv-openmetadata` |
| `starrocks_profiler_<env>` | Table and column statistics, per changed table, on a 10% sample: counts, nulls, distinct, min, max, mean, sum, standard deviation, lengths. No median, quartiles or histograms (they fail on StarRocks external catalogs). | `srv-openmetadata` |
| `lineage` | The latest lineage (below). | StarRocks `srv-openmetadata-lineage`, `lakehouse-sync-bot` |
| `grants` | The live StarRocks access grants on the products' prod and uat schemas, tables and MVs (below). | StarRocks `srv-openmetadata-grants`, `lakehouse-sync-bot` |

**Changed tables.** The sample and profiler tasks read only tables written since their latest profile (newest Iceberg snapshot, or the MV's last refresh), tables never profiled, and tables last profiled more than 7 days ago. MVs refresh hourly, so they are read every run. A task with nothing to read is skipped. The metadata tasks always read every table.

Only one task runs at a time. Each container gets only its own secret files, read-only. Its logs are redacted before they reach Airflow, and sample rows never appear in them. A container is named `lakehouse-om-<task>[-<env>]-<run hash>`, and a retry replaces it.

## How access works

- **Sign-in**: Keycloak (`custom-oidc`, confidential client `openmetadata`). The browser and the server both use the issuer `http://keycloak.localhost:8080/realms/lakehouse`.
- **Access groups**: per product, the teams `<product>-owner`, `-developer` and `-analyst` (type Group, directly under Organization, with no domain). Their members are the enabled members of the product's Keycloak groups. They only carry access: ownership, editing and data values. Which team of people works on which data products is kept outside the platform: teams you create yourself, and their links to domains or data products, are never touched. People in an access group are created in OpenMetadata from Keycloak (name, email); people without an email are skipped and reported. Writers get no team.
- **Admins**: members of `role-platform-admin` get the admin flag; leaving the group clears it.
- **Everyone signed in reads all metadata**: names, columns, descriptions, tags, owners, lineage, DAGs, dashboards, domains, data products, glossaries. The role `lakehouse-read-all`, a default role of Organization, gives everyone OpenMetadata's full read (`ViewAll`) on every kind of entity except those that hold data values (tables, topics, containers, search indexes, files, worksheets, profiles, test results), query texts and audit logs, people's conversations, and admin entities (bots, users, roles, policies, apps, services, ingestion pipelines). Those keep the narrower default views; data values follow the next points.
- **Owners and developers edit** their product's assets: descriptions, tags, owners and glossary terms. The owner group owns the data product and its assets (OpenMetadata 2.1 allows one owning team); developers edit through the role `<product>-editor`. Nobody else edits anything (OpenMetadata's default lets every user edit descriptions and tags; the platform narrows it).
- **Data values** (sample rows and profiles) of an environment are visible to admins and to the role teams whose role reads that environment in the product file. Tables and views follow `access`; MVs follow `materialized_views`. Everyone else sees none. The mechanism: a role per product, environment and kind (`<product>-values-<env>` for tables and MVs, `-tables` or `-mvs` when a role team reads only one kind) whose policy matches the asset's tags (the product, the environment and, for MVs, the kind).
- **Tables are fully readable by everyone** (role `lakehouse-table-read`): OpenMetadata's schema pages ask for fields that need its full read. A deny rule in the same policy keeps sample rows and profiles to the users whose value role matches the table (bots excepted, for the profiler and sampler).
- **Changes by people are kept**: owners you set yourself, and tags of other classifications, are left alone. The platform sets owners only when there are none or when only platform teams own the asset.
- **What the platform manages** carries `Managed by the lakehouse platform` at the start of its description. The sync removes only such entities, and never removes users.

## Access grants

Each product schema, table, view and MV of `starrocks_prod` and `starrocks_uat` has a custom property **Access grants**: who can do what in StarRocks, read from StarRocks itself each day by the `grants` task, so grants made by hand appear too. Everyone signed in can read it; only the platform writes it.

| Column | Holds |
|---|---|
| Grantee | The StarRocks role (`role_default_analyst`), or `user '<name>'` for privileges given to a user directly, or `<role> via <role>` when a role was granted to another role. People holding a role are not listed. |
| Group or team | For a product role, its Keycloak group and OpenMetadata team (`role-default-analyst / default-analyst`; writers have no team); `Metabase <product> <env>` for a Metabase connection's role; `role-platform-admin`. |
| Privileges | On a table or MV: the privileges the grantee holds on it (`SELECT`, `INSERT`, ...). On a schema: privileges on the catalog (`USAGE (catalog lakehouse)`) and on the schema (`CREATE TABLE`, ...), and the grantee's table and MV privileges with how many of the schema's objects they cover (`SELECT (all 18 tables)`, `INSERT (1 of 18 tables)`). |
| Origin | `product`: given by the product files. `platform`: a platform role or service user (the platform admin role, the OpenMetadata and Metabase service users, the audit loader, StarRocks' built-in roles). `manual`: neither, such as a grant made by hand or a role the platform doesn't manage. When a product role holds more than its file gives, the extra privileges are a separate `manual` row. |
| Grantable | Whether the grantee may grant the privileges on. |

- **Scope is not shown**: StarRocks reports a grant on a whole schema or catalog as one grant per existing table, so a table shows what each grantee holds on it, not how it was granted. Reading the grants' original form would need the `GRANT` privilege on the whole system.
- **When**: daily, and with `openmetadata-status --sync-now`. The product scripts don't refresh it, so a product change shows the next day. Only changed objects are written.
- **The reader** `srv-openmetadata-grants` (role `openmetadata_grants`) may only read StarRocks' grant views (`sys.grants_to_roles`, `sys.grants_to_users`, `sys.role_edges`).
- **If StarRocks can't be read**, the task fails and the stored values stay. Grant rows of a form the task doesn't know are left out and counted in its log.
- `openmetadata-status` shows how many schemas and tables hold the property and how many `manual` rows there are.

## Domains and data products

- **Where they come from**: the product files. One data product per product, named after it; one domain per distinct `domain` value, with the display name as written and a name derived from it (`Sales & Supply Chain` -> `sales-supply-chain`). The platform makes domains of type Source-aligned, owned by the platform admins (the members of `role-platform-admin`), with a description listing their data products.
- **When**: the product scripts update the catalog as their last step (`create-data-product.sh` and `remove-data-product.sh`, through `scripts/operations/openmetadata-product-sync.py`, which runs the `access` task's code from the host in a few seconds). If OpenMetadata is not running, the step says so and the script still succeeds; the next daily sync, or `openmetadata-status --sync-now`, catches up. The daily `access` task keeps everything converged.
- **Moving a product** to another domain: change `domain` and reapply. The data product moves and its assets follow; the old domain is deleted once no product uses it.
- **Respelling a domain** (the same name, such as `Bt-Probe` for `BT Probe`) does not change its display name: OpenMetadata 2.1.1 ignores display name changes on domains. The domain keeps the spelling it was created with, and the sync reports the difference as a note.
- **Removing a product** deletes its data product, and its domain if no other product uses it.
- **Domains or data products you create yourself** are left alone. If a product names a domain that someone created by hand, its data product goes into that domain, which the platform never edits or deletes. A hand-made data product with a product's name is reported (`openmetadata-status`, the script output) and left alone.
- **OpenMetadata's rules** the sync works with: an asset can only be in a data product of its own domain, and deleting a domain deletes the data products in it. So the sync moves data products before it places assets, and deletes a domain only once no data product is left in it.
- **Glossaries**: each domain has a glossary of the same name (`Sales & Supply Chain`), linked to it. Its owners are the members of the owner groups of the domain's products: they edit it and create, edit and delete its terms (role `lakehouse-glossary-owner`, which gives `Create` and `EditAll` on the glossary they own and `Create`, `EditAll`, `Delete` on its terms); everyone else reads it. They can't delete the glossary. When no product uses the domain any more, the glossary is deleted if it has no terms; with terms it stays (without a domain) and the sync says so. A glossary you create yourself with a domain's name is left alone.
- `openmetadata-status` lists the data products per domain and marks the hand-made ones.
- **Glossary model**: the `access` task also adds what glossary terms and their columns need, and keeps it in step with the product files:
  - **Relation types** between terms, each shown with its inverse on the other term: `identifies` / `identifiedBy` (an identifier term and its entity), `measureOf` / `hasMeasure` (a measure or metric and its home entity), `replacedBy` / `replaces` (a deprecated term and its replacements). Derived terms and metric formulas use OpenMetadata's own `calculatedFrom` / `usedToCalculate`.
  - **Term properties**: `termType` (`entity`, `identifier`, `attribute`, `code`, `measure`, `metric`, `technical`), `coreOf` (the product whose core term it is, one value per product), `defaultAggregation` (`sum`, `average`, `min`, `max`, `count`, `countDistinct`, `none`), `formula` (a metric's formula over term names) and `allowedValues` (a code's values, one `code: meaning` per line).
  - **Tags**: `LakehouseColumnStatus` (`NotRelevant`, `Obsolete`) for a column without a term that still counts as covered; give a not-relevant column the description `Not relevant: <reason>`. `LakehouseLayer` (`Bronze`, `Silver`, `Gold`) for the layer of a table, which its owner confirms. `LakehouseLifecycle` (`Active`, `EOL`, `Obsolete`) for the lifecycle of a table, which its owner states: the glossary work improves `Active` tables, and `EOL` (being retired) and `Obsolete` (no longer used) tables are left out unless named. A column or table carries at most one tag of each.
  - **Certified**: the tag `Certified` in OpenMetadata's own `Certification` classification is the one certification level for the glossary rules; `glossary-certify` sets and removes it. OpenMetadata's `Bronze`, `Silver` and `Gold` certification tags are not used (the layer is `LakehouseLayer`).
  - **Deprecation step**: OpenMetadata lets only its approval workflow (`GlossaryTermApprovalWorkflow`) set a term's status, so the `access` task adds a step to it: a term that gets a `replacedBy` relation is set to `Deprecated` a few seconds later. The step's nodes are named `Lakehouse…`; the rest of the workflow is left as it is, and the step is added again if someone resets the workflow.
  - A removed product's `coreOf` value stays while a term uses it; the tags are never removed. Relation types, properties or classifications of the same names that you made yourself are left alone and reported. `openmetadata-status` shows a `Glossary setup` line.
- **Certifying tables (`glossary-certify`)**: `./scripts/lakehouse.sh glossary-certify <product> [--env prod|uat] [--include-retired] [--dry-run]` gives `Certification.Certified` to each table of the product that meets the glossary rules: it is onboarded (a layer, a lifecycle and a description) and `Active`, at least 90% of its columns have a term or are marked `NotRelevant` or `Obsolete` (Iceberg's `_file` and `_pos` don't count), no two live columns share a term, and its entity term, if it has one, holds. A certified table that no longer meets them loses it in the same run, and a certification that expires within 7 days is set again (OpenMetadata expires it after 30 days). `EOL` and `Obsolete` tables are left as they are and listed; with `--include-retired` a certified one loses its certification. It runs with a 10-minute admin token, because owners may not set certification; `--dry-run` only prints the plan. Run it by hand after mapping work, and at least every 30 days.

## The latest lineage

The `lineage` task reads the audit product's prod gold tables `lineage_table_latest` and `lineage_column_latest` (from Spark's OpenLineage events; see the audit product). It publishes, for every table, the edges of its latest write:
- one edge per input table, with column lineage (input columns and their transformations) and the DAG that wrote it;
- task, run and write time in the edge's description.

- **Only the latest write**: an edge into a table whose latest write no longer reads that input is removed, and so are the edges into a table that left the gold rows.
- **Only platform edges are removed**: those with source `SparkLineage` and a description starting with `lakehouse-latest-lineage`. Edges from view definitions, Metabase or people are never touched.
- **Safety**: if the gold read fails or returns no rows, nothing changes and the task fails.
- Inputs outside the products' prod and uat namespaces (for example dev) are skipped. Tables not yet in OpenMetadata are skipped and reported.

## Configuration

| What | Where |
|---|---|
| Port and subnet | `.env`: `OPENMETADATA_HOST_PORT` (8585), `OPENMETADATA_INGEST_SUBNET` (`10.250.252.0/24`; a /8, /16 or /24 that overlaps `STARROCKS_AGENT_SUBNET`, `STARROCKS_BI_SUBNET` and no other network) |
| Memory | `OPENMETADATA_MEMORY_LIMIT` 2560m with `OPENMETADATA_HEAP` 1G; `OPENMETADATA_SEARCH_MEMORY_LIMIT` 2g with `OPENMETADATA_SEARCH_HEAP` 768m; `OPENMETADATA_DB_MEMORY_LIMIT` 512m; one ingestion container `LAKEHOUSE_OPENMETADATA_TASK_MEMORY` 1536m (Airflow scheduler environment). Lower limits were OOM-killed in testing. |
| Disk | OpenSearch uses absolute disk watermarks (low 3 GB, high 2 GB, flood 1 GB free). Its default percentages blocked index creation on a Docker disk at 92%. The ingestion image is 6.8 GB. |
| Secrets | `.runtime/credentials/` (0600): `openmetadata-db-password`, `openmetadata-oidc-client-secret`, `openmetadata-sync-client-secret`, `starrocks-openmetadata-password`, `starrocks-openmetadata-lineage-password`, `starrocks-openmetadata-grants-password`, `openmetadata-airflow-password`, `openmetadata-metabase-api-key` (made by the Metabase bootstrap), `openmetadata-jwt-private.der`, `openmetadata-jwt-public.der` and `openmetadata-jwt-key-id` (the server's token signing key), `openmetadata-ingestion-bot-token`, `openmetadata-sync-bot-token`. Containers mount read-only copies from `.runtime/container-mounts/openmetadata/`; the server's environment values are in `.runtime/container-mounts/openmetadata.env` (0600). Never printed. |
| Images | `docker.getcollate.io/openmetadata/server:2.1.1` and `.../ingestion:2.1.1`, `opensearchproject/opensearch:3.4.0`, `postgres:17.11-alpine3.24`, all pinned by digest and in the vulnerability scan |
| StarRocks | `'srv-openmetadata'@'<subnet pattern>'`, role `openmetadata_reader`: read on every product's prod and uat namespaces and MV databases. `'srv-openmetadata-lineage'@'<subnet pattern>'`, role `openmetadata_lineage`: read on the two gold tables only. `'srv-openmetadata-grants'@'<subnet pattern>'`, role `openmetadata_grants`: read on the three grant views only. |

**Break-glass admin**: there is no password sign-in. To get a 10-minute admin token for the API:

```sh
python3 infra/openmetadata/bootstrap-openmetadata.py --admin-token-file .runtime/credentials/openmetadata-admin-token
```

The script signs the token with the server's key. Use it as `Authorization: Bearer <token>` and delete the file afterwards.

**Data**: the catalog is in volumes `openmetadata-db-data` and `openmetadata-search-data`. `./scripts/lakehouse.sh reset` deletes them with the rest.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `start-openmetadata` says Airflow is not healthy | Start it first: `./scripts/lakehouse.sh start-airflow`. |
| Sign-in loops back to the sign-in page | Use `http://localhost:<port>` or `http://127.0.0.1:<port>`; other host names aren't registered callbacks. |
| The server shows basic sign-in instead of Keycloak | The OIDC settings didn't apply. Check `docker logs lakehouse-local-openmetadata-1` for "Invalid security configuration". |
| Search shows nothing new; the server logs "Forbidden access" for search updates | The Docker disk is nearly full. Free space (for example `docker builder prune`); the watermarks release the block by themselves. |
| A task fails with an OOM kill (exit 137) | Docker's memory is short: stop modules you don't need, or give Docker more memory. |
| `metabase` is skipped | Metabase isn't running. Start it, then run `start-openmetadata` again once, so its ingestion key exists. |
| `lineage` fails with "no rows" | The audit product's gold lineage tables are empty or unreadable. Nothing was changed; check the audit product's `lineage_audit` runs. |
| You see no sample rows or profiles | Your role doesn't read that environment, or the profiler and sample tasks haven't run since the access task. |
| Tests | `tests/openmetadata/` (configurations, access, lineage, runner, DAG, bootstrap token) and the module's contract tests. |
