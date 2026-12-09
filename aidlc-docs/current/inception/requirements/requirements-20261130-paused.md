# Requirements — Metabase Semantic Model (`20261130-metabase-semantic-model`)

## Intent analysis
- **Request**:
  - "go ahead with option 1. use the tpch data product first to create the initial model file";
  - "the model should be the star schema with all tables, correct descriptions and typical metrics".
- **Type**: new platform component (BI) plus a new product contract (semantic model as code).
- **Scope**:
  - this repository: the Metabase module, the model contract and deployer, the service users, grants and the product model;
  - paired with `opensource-lakehouse-sample-dp` `20261130-tpch-semantic-model`, the first model file.
- **Complexity**: moderate to high. There's a new service and a new deploy path, but the MV promotion and app access are patterns to copy.
- **Decisions**: Q1:A uat and prod; Q2:A own YAML; Q3:A Metabase metrics from YAML; Q4:A read-only native-password service users. Security on, Resiliency off, PBT Partial.

## FR-1 Metabase module
1. **Module:** `compose.metabase.yml`, enabled by `METABASE_ENABLED` (default true, like Jupyter and Jenkins).
   - **Image:** `metabase/metabase:v0.65.4`, pinned by digest (multi-arch).
   - **UI:** `127.0.0.1:${METABASE_HOST_PORT:-3000}`.
2. **Application database:** a dedicated `metabase-db` (Postgres 17, the image already used) on an internal network. The built-in H2 is never used.
   - `MB_ENCRYPTION_SECRET_KEY` (generated, a secret file) encrypts the connection passwords stored in it.
3. **Sign-in:** LDAP over LDAPS (the platform's LDAP, its CA trusted), with the user's own username and password, the same as for StarRocks.
   - **Groups:** Metabase groups are mapped from the product groups and `role-platform-admin`, which maps to Metabase admins.
   - **No other sign-in:** password sign-in is off for everyone except a break-glass local admin, whose password is generated and kept in `.runtime/credentials`.
4. **Product access:** a product file declares `apps.metabase`, per role, the environments it sees: `none`, `prod` or `uat_prod`.
   - **Default:** owner and developer `uat_prod`, analyst `prod`, writer `none`.
   - **Effect:** the platform's bootstrap creates one Metabase group per product role and grants it the matching connections.
5. **Lifecycle:**
   - `lakehouse.sh start` brings it up with core and the other modules;
   - `status` shows it;
   - `reset` removes its volume, network and secrets;
   - a bootstrap script sets up Metabase idempotently through its API: setup, LDAP, admin, groups, connections and permissions.

## FR-2 Connections and identities
1. **Connections:** one per product and environment (uat, prod), named `<product> (prod)` and `<product> (uat)`.
   - **Driver and TLS:** Metabase's MySQL driver to `starrocks-fe:9030` over TLS, verifying the StarRocks CA.
   - **Scope:** the catalog and namespace of that environment.
2. **Identity:** each connection logs in as `srv-<product>-bi` (prod) or `srv-<product>-bi-uat` (uat). These are platform-managed StarRocks users with native passwords, held in secret files and changed only when rotated.
   - **Grants:** `SELECT` on that environment's namespace (tables) and its MV database, nothing else; no write, no other product, no audit sources.
   - **Lifecycle:** created, granted and removed with the product.
3. **Who ran a query:** StarRocks' audit log shows the service user. Metabase's query remark (`-- Metabase:: userID: …`) is checked in the trial; if StarRocks records it, the link to the person can be recovered later.

## FR-3 Semantic model contract (product repositories)
The model is **tool-neutral**: the single source for the BI tool (FR-4) and for an AI text-to-SQL agent (FR-6). It is never a tool's own format.

1. **Location:** `semantic_models/<project>/<name>.yml` in the product repository, same subproject rules as `materialized_views/`, validated by the platform validator (`lakehouse-validate-workflows`) in CI.
2. **Contract v1** (`apiVersion: lakehouse.local/semantic-model/v1`):
   - `name`, `description`.
   - `tables[]`: `name` (a table or view in the environment's namespace, resolved by the platform), `display_name`, `description`, `role` (`fact` or `dimension`), **`grain`** (what one row is), **`primary_key`** (one or more columns), optional **`synonyms`**, and `columns[]`.
   - `columns[]`: `name`, `display_name`, `description`, `semantic_type` (fixed vocabulary: `primary_key`, `foreign_key`, `name`, `category`, `currency`, `quantity`, `percentage`, `score`, `creation_date`, `date`, `comment`), `visibility` (`normal`, `details_only`, `hidden`), optional **`synonyms`**, and optional **`values`** (code → meaning, for coded columns).
   - **`relationships[]`**: `name`, `from` (table), `to` (table), `columns` (one or more `{from, to}` pairs, so composite keys are allowed), `cardinality` (`many_to_one` or `one_to_one`). These are the only source of join paths; there are no per-column references.
   - `metrics[]`: `name`, `display_name`, `description`, `table`, `aggregation` (`sum`, `avg`, `count`, `count_distinct`, `min`, `max`), optional `expression` (arithmetic of the table's columns and numbers: `+ - * /`, parentheses), optional `filters` (`<column> <op> <value or column>`; `= != < <= > >=`, `in`), optional **`synonyms`**.
   - **`verified_queries[]`**: `question` and `sql` (StarRocks SQL over `${catalog}.${namespace}.<table>`, like the MV files), optionally the `metrics` it uses. These are the agent's few-shot examples and its accuracy test set.
3. **Validation** (CI and before any change):
   - unknown keys or values are refused;
   - names are consistent: tables, columns, keys, relationship columns, metric columns, synonyms unique per kind;
   - relationship key columns match in count;
   - expressions are parsed by a small grammar, never evaluated or passed as SQL;
   - `verified_queries` SQL is read-only (a single `SELECT` or `WITH`) and uses only placeholders and the model's tables;
   - one invalid file blocks only that product's model deploy.
4. **Compilation:** one compiler turns a validated file into a **compiled model** for an environment:
   - resolved names;
   - each metric as a SQL snippet and as the BI tool's metric;
   - join paths from the relationships, with fan-out warnings where a sum crosses a one-to-many path.

   Every consumer uses it.

## FR-4 Deploy
1. **Task:** each bundle DAG gets a platform task `deploy_semantic_model` (beside `deploy_materialized_views`), plus a manual `<bundle>-deploy_semantic_model` DAG when the branch has model files. It applies the bundle's files to that environment's connection.
2. **What it applies:** it re-syncs the connection's schema, then from the compiled model:
   - for each table and column, sets the display name, description, semantic type, visibility, and the foreign-key target of single-column many-to-one relationships;
   - creates or updates each metric.

   Composite relationships the BI tool can't express stay in the model for the agent. The BI tool is a deploy target; switching tools changes only this step.
3. **Ownership:**
   - objects the platform manages carry a marker, so a removed file's metrics are archived;
   - metadata and metrics made by hand in the UI are never touched;
   - managed objects edited in the UI are overwritten by the next deploy, since the repository is the source of truth.
4. **Failures:**
   - a table that doesn't exist yet is skipped and reported, and a later run applies it (as for MVs);
   - a failed deploy fails its task without affecting the workloads.
5. **Identity:** the deployer calls Metabase's API with a platform API key, a secret held by the scheduler, never by product code.

## FR-5 First model (paired intent)
The TPC-H star schema:
- **Facts:** `tpch_lineitem` and `tpch_orders`.
- **Dimensions:** `tpch_customer`, `tpch_part`, `tpch_supplier`, `tpch_partsupp`, `tpch_nation` and `tpch_region`. Nation and region serve both customer and supplier.
- **Content:** correct business descriptions, semantic types, foreign keys and typical metrics:
  - revenue, gross sales, quantity, average discount and charge (with tax);
  - order count, order value and average order value;
  - late line items and returned revenue;
  - inventory value and supply cost;
  - customer count.
- **Not modelled:** the `mv_tpch_*` views. StarRocks' query rewrite uses them transparently.

## FR-6 AI readiness (the agent itself is a later intent)
1. **Artifact:** the deploy also publishes the compiled model per product and environment as a JSON artifact (tables, columns, values, synonyms, relationships and join paths, metric SQL, verified queries), for an AI text-to-SQL agent.
2. **Later intent:** an MCP server offering `describe_model`, `metric_sql` and a read-only `run_sql` with limits and a timeout. It connects to StarRocks **as the asking user**, with their own LDAP password through `lakehouse_starrocks.connect()`, so per-person grants and audit apply. Its accuracy test is the verified queries.

## Non-functional requirements
- **NFR-1 Security:**
  - TLS to StarRocks with CA verification;
  - LDAPS for sign-in;
  - every secret (encryption key, admin, API key, service-user passwords, app database password) in `.runtime/credentials` files, never in logs, Compose environment values, or `docker inspect` output where avoidable (`*_FILE` variables or entrypoint reading);
  - least privilege for the service users;
  - the UI bound to loopback;
  - the image pinned by digest and added to the vulnerability scan.
- **NFR-2 Data exposure:** analysts see through Metabase only what their product role already reads in StarRocks; the connection's grants bound it. Per-person StarRocks audit is replaced by the service user (documented).
- **NFR-3 Resources:** Metabase's JVM heap is capped (for example `JAVA_OPTS=-Xmx1g`). Memory use alongside the running stack is measured in the trial.
- **NFR-4 Testing:**
  - unit and property tests for the contract parser and validator, the expression compiler (YAML → Metabase query), and the deploy planner (desired against existing, ownership);
  - contract tests for Compose, secrets and the product model;
  - live checks in Build and Test: sign-in, connections, the deployed TPC-H model and metrics, and access per role.

## Trial (first stage of Construction; findings may adjust the design)
1. The MySQL driver over TLS (`VERIFY_IDENTITY` with the StarRocks CA) as a native-password user; browsing `catalog.database`.
2. The Metabase 0.65 API calls for field metadata (`PUT /api/field/:id`), table metadata, metrics (cards of type `metric`), schema sync, API keys and LDAP settings.
3. LDAP group mapping in OSS.
4. The `-- Metabase:: userID` remark in StarRocks' audit log.
5. Memory.

## Out of scope
- Dashboards as code.
- Keycloak SSO (paid).
- Per-person StarRocks identity (impersonation is paid).
- Models for the audit product (a later intent).
