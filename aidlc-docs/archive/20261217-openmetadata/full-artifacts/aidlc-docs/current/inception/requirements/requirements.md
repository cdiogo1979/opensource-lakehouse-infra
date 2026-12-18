# Requirements: OpenMetadata Catalog (`20261217-openmetadata`)

## Intent analysis
- **Request**: "create a new intent to add openmetadata as an optional module. it should ingest starrocks metadata, metabase, airflow jobs , and latest lineage of the objects".
- **Type**: a new platform component (metadata catalog), started on demand.
- **Scope** (this repository):
  - the OpenMetadata module (server, database, search);
  - Keycloak sign-in, and teams and policies derived from the products;
  - platform-owned DAGs in the platform's Airflow that run OpenMetadata ingestion containers;
  - StarRocks service accounts and their grants;
  - a lineage publish from the audit product's latest-lineage tables.

  The products in scope are those with product files (today `default` (tpch) and `audit`), in their prod and uat environments.
- **Complexity**: high.
  - New: a Java service with two dependencies (database and search), a platform DAG bundle (Airflow DAGs come only from product bundles today), and two service identities.
  - Patterns reused: the Metabase module lifecycle and bootstrap, the Keycloak clients of the SSO consoles, the native-password StarRocks service users, the DAG factory's container tasks (Docker socket, as for Spark).
- **Answers** (`requirement-verification-questions.md`):
  - Q1: optional module;
  - Q2: DAGs in the platform's Airflow (Q12: platform-owned; Q13: each task runs the ingestion image as a container);
  - Q3: Keycloak SSO;
  - Q4: everyone reads all metadata; product owners and developers edit their product's assets;
  - Q5: prod and uat;
  - Q6: profiler statistics and sample rows (Q14: visible to the asset's product members and admins only);
  - Q7: "a dag should read from the lineage_latest tables for tables and columns" (Q15: through StarRocks, audit prod gold tables only);
  - Q8: latest write per table;
  - Q9: Airflow REST API;
  - Q10: daily, plus on demand;
  - Q11: semantic models and the MCP server are follow-ups;
  - extensions: Security No, Resiliency No, PBT Partial.

## FR-1 OpenMetadata module (on demand)
1. **Compose module**: `compose.openmetadata.yml` (profile `openmetadata`).
   - Services:
     - `openmetadata`: the OpenMetadata server. The 2.1.x release is chosen in a trial: the newest at least two weeks old. Pinned by digest.
     - `openmetadata-db`: Postgres 17, the image already used, on an internal network.
     - `openmetadata-search`: OpenSearch, the version the chosen release supports, pinned by digest, single node, security plugin as the trial finds workable, internal network only.
     - Migrations run by the server's own migrate step before it starts.
   - UI and API: `127.0.0.1:${OPENMETADATA_HOST_PORT:-8585}`.
   - Memory: heaps capped; each service gets a `mem_limit`. Target about 4 GiB for the module (measured in Build and Test), plus about 1 GiB per running ingestion container.
2. **Commands**:
   - `scripts/lakehouse.sh start-openmetadata`, `stop-openmetadata`, `openmetadata-status [--sync-now]`.
   - Plain `start` never starts the module. `stop` stops it first.
   - `start-openmetadata` requires Keycloak, StarRocks and Airflow (enabled and healthy). Metabase is optional (FR-6).
   - `reset` removes its volumes, networks and secrets.
3. **Bootstrap**: idempotent, through OpenMetadata's API, at each `start-openmetadata`:
   - the ingestion bot and its token (stored in `.runtime/credentials/`, 600, never printed);
   - the services: one StarRocks database service per environment, the Metabase dashboard service, the Airflow pipeline service;
   - teams, roles and policies (FR-3);
   - unpausing the platform DAGs (FR-4).

## FR-2 Sign-in
1. Keycloak OIDC single sign-on with a new client `openmetadata` in the `lakehouse` realm, created by the realm bootstrap while the module is enabled.
2. People sign in with their Keycloak account; there is no OpenMetadata password sign-in for people.
3. `role-platform-admin` members are OpenMetadata admins.
4. A break-glass path for admins is decided in the trial (for example an admin principal configured at start), and documented.

## FR-3 Teams, permissions and data values
1. Everyone signed in reads all metadata of all products (names, types, descriptions, tags, owners, lineage, pipelines, dashboards).
2. One team per product; its members are the people in the product's Keycloak groups (`role-<token>-<role>`), synced at `start-openmetadata` and in each daily DAG run.
3. The product's owners and developers may edit descriptions, tags and owners of their product's assets. Nobody but admins may change services, ingestion or policies.
4. **Data values** (profiler statistics and sample rows) of an asset are visible only to admins and to members of the asset's product whose role reads that environment (by the product's access levels; for example analysts read prod only). Everyone else sees no values.
5. The sync removes memberships and grants that no product file or Keycloak group describes, and reports them.

## FR-4 Platform DAGs (ingestion runner)
1. A platform DAG bundle in the platform's Airflow, owned by the module, mounted read-only (not part of any data product).
2. DAG `openmetadata_sync`, **daily**, and on demand with `openmetadata-status --sync-now`. Tasks:
   - StarRocks metadata, per environment (prod, uat);
   - StarRocks profiler and sample rows, per environment;
   - Metabase (FR-6);
   - Airflow (FR-7);
   - lineage publish (FR-8), after the StarRocks metadata tasks;
   - team and permission sync (FR-3).
3. Each ingestion task runs the pinned OpenMetadata ingestion image as a container (through the Docker socket, as the Spark tasks do), on networks that reach only what it needs. Airflow's own packages don't change.
4. Workflow configurations are generated by the platform from the product files; nothing is configured in the OpenMetadata UI.
5. The DAG is paused while the module is stopped; `stop-openmetadata` pauses it and `start-openmetadata` unpauses it.
6. A failed task fails its run visibly in Airflow and in `openmetadata-status`; the other tasks still run where they don't depend on it.

## FR-5 StarRocks ingestion
1. Assets: each product's tables and views in its prod and uat namespaces (Iceberg catalogs `lakehouse` and `lakehouse_uat`), and its materialized views, with columns, types, comments and view SQL.
2. **Metadata and profiler account** `srv-openmetadata`: native-password StarRocks user, managed by the platform, password in `.runtime/credentials/`.
   - It may read and `SELECT` from each product's prod and uat namespaces (needed for statistics and samples, Q6), and nothing else: no write, no dev, no audit catalogs.
   - It is created, granted and dropped with the products by the StarRocks user reconciler.
3. Sample rows: 20 per table; the profiler reads a 10% sample of each table (functional design, Q1 and Q2).
4. Whether the OpenMetadata StarRocks connector reads Iceberg external catalogs is checked in the trial. If it doesn't, the trial proposes the alternative before Workflow Planning ends.

## FR-6 Metabase ingestion
1. When the Metabase module runs: collections, dashboards and questions (cards), with their lineage to the StarRocks tables they query.
2. A dedicated Metabase account for the ingestion, read-only, created by the Metabase bootstrap when OpenMetadata is enabled.
3. When Metabase isn't running, the task is skipped with a reason (not a failure).

## FR-7 Airflow ingestion
1. Through the Airflow REST API, with a read-only Airflow account (viewer).
2. Every DAG and task, with recent run status, including the platform DAGs.
3. Pipelines are linked to the tables they write through the lineage's DAG and task (FR-8).

## FR-8 Latest lineage
1. The lineage publish reads the audit product's production gold tables `lineage_table_latest` and `lineage_column_latest` through StarRocks, as `srv-openmetadata-lineage`, a native-password user allowed `SELECT` on those two tables only.
2. Rows for the prod and uat catalogs (`lakehouse`, `lakehouse_uat`) are published; others (dev) are ignored.
3. For each table, OpenMetadata shows the lineage of its **latest write**:
   - table edges from each input table, with the column lineage (input columns and transformations) of `lineage_column_latest`;
   - the pipeline (Airflow DAG and task) of the write, when it has one.
4. Edges the platform published before that the latest rows no longer contain are removed. Edges from other sources (view SQL, Metabase) are never removed by the publish.
5. Tables not yet in OpenMetadata are skipped and reported in the run log and in `openmetadata-status`.
6. The mapping from gold rows to OpenMetadata lineage requests is pure code (no I/O), tested with property-based tests (PBT Partial).

## FR-9 Status
`openmetadata-status` prints:
- the health of each service;
- the DAG's last run per task, with its time and outcome;
- counts of tables, dashboards, pipelines and published lineage edges;
- skips with reasons (missing tables, Metabase not running).

`--sync-now` triggers a DAG run and reports that it started.

## FR-10 Documentation
- New `docs/reference/openmetadata.md`.
- Updates: README (diagram, modules), `docs/components.md`, `docs/security.md`, `docs/reference/identity.md`, `operations.md`, `scripts.md`, `airflow.md`, `starrocks.md`, `docs/journeys/platform-admin.md`.
- `CHANGELOG.md` "Unreleased" lines.
- `docs/future-work.md`: the semantic models in OpenMetadata (glossary, metrics, ontology) and OpenMetadata's MCP server for the LibreChat agent.

## Non-functional requirements
- **NFR-1 Supply chain**: images pinned by digest; any image built here upgrades its OS packages and is added to the vulnerability scan.
- **NFR-2 Secrets**: generated into `.runtime/credentials/` (600), passed to containers as files, never printed or logged; rotation commands for the two StarRocks users and the bot token.
- **NFR-3 Isolation**: internal networks except the published UI port; the module's stop and start never affect core services or data.
- **NFR-4 Idempotence**: bootstrap, syncs and DAG runs are repeatable with no duplicates and no drift.
- **NFR-5 Resources**: memory measured live and documented; the module fits beside the current stack.
- **NFR-6 Tests**: host contract tests for Compose, commands, bootstrap, configuration generation, permissions and the lineage mapping; property-based tests for the lineage mapping (PBT Partial); live verification in Build and Test.

## Risks and open points (checked in the trial)
- The StarRocks connector and Iceberg external catalogs (FR-5.4).
- Keycloak SSO and group or role mapping in the chosen OpenMetadata release.
- The OpenMetadata Airflow connector against Airflow 3.3.2's REST API.
- **Data exposure**: with sample rows (Q6), OpenMetadata stores data values from every product's prod and uat, read by one account; FR-3.4 limits who sees them in OpenMetadata.
- The ingestion image's size and vulnerabilities.

## Out of scope
- Semantic models, glossary, metrics and ontology in OpenMetadata (follow-up).
- OpenMetadata's MCP server for the LibreChat agent (follow-up).
- The dev environment, Polaris as a direct source, and Jupyter-only lineage.
- Data quality tests and alerts in OpenMetadata.
