# Components: OpenMetadata Catalog

New component: **OpenMetadata module** (C1 to C5). Changed existing components: C6 to C10.

## C1 OpenMetadata services (`compose.openmetadata.yml`, profile `openmetadata`)
- **Purpose**: the catalog: UI, API, search and storage.
- **Services**:
  - `openmetadata`: the server (pinned 2.1.x, chosen in the trial), with its migrate step before start; heap capped.
  - `openmetadata-db`: Postgres 17 (the image already used), volume `openmetadata-db-data`.
  - `openmetadata-search`: OpenSearch (the version the release supports), single node, volume `openmetadata-search-data`.
- **Networks**:
  - `openmetadata` (internal): the three services;
  - `openmetadata-web`: the published port `127.0.0.1:${OPENMETADATA_HOST_PORT:-8585}` only, no outbound NAT (the Metabase pattern);
  - `openmetadata-identity` (declared in core, internal): the server and Keycloak (token validation, JWKS), and the ingestion tasks (the team sync reads groups);
  - `openmetadata-ingest` (declared in core, internal, fixed subnet `OPENMETADATA_INGEST_SUBNET`): the server, the StarRocks FE, the Airflow API server, Metabase (when running) and the ingestion task containers.
- **Interfaces**: OpenMetadata REST API (`/api/v1/...`, including lineage), OIDC sign-in through Keycloak.

## C2 OpenMetadata bootstrap (`infra/openmetadata/bootstrap-openmetadata.py`)
- **Purpose**: make a running server match the platform, idempotently, at each `start-openmetadata`.
- **Responsibilities**: the ingestion bot and its token file; the services (`starrocks_prod`, `starrocks_uat`, `metabase`, `airflow`); the domains, teams, roles and policies (by calling C4); unpausing `platform-openmetadata_sync`.
- **Interfaces**: OpenMetadata API (a 10-minute `admin` token signed with the platform-generated server key; trial T-3); Airflow API (pause and unpause).

## C3 Ingestion runner package (`infra/openmetadata/lakehouse_openmetadata/`, mounted read-only into the ingestion containers)
- **Purpose**: one entry point per DAG task, run inside the pinned OpenMetadata ingestion image.
- **Responsibilities**: build each workflow configuration at run time from the product files (mounted read-only) and the secret files (Q1); run OpenMetadata's workflow for StarRocks metadata and profiler (per environment), Metabase and Airflow; report a skip (Metabase not running) with its reason; exit non-zero on failure.
- **Interfaces**: CLI `python -m lakehouse_openmetadata <task> [--environment prod|uat]`; OpenMetadata's Python workflow API; product files; secret files.

## C4 Team and policy sync (`lakehouse_openmetadata.access`)
- **Purpose**: OpenMetadata domains, teams, memberships, ownership and policies derived from the product files and Keycloak groups (FR-3).
- **Responsibilities**: one domain and one team per product; sub-teams per product role; the product's assets assigned to its domain and owned by its team; edit policy for owners and developers; data-value visibility per environment; removal and report of what no product file or group describes.
- **Interfaces**: Keycloak admin API (service account `openmetadata-sync`: view users, query groups); OpenMetadata API (bot token).

## C5 Lineage publish (`lakehouse_openmetadata.lineage`)
- **Purpose**: each table's latest lineage in OpenMetadata (FR-8).
- **Responsibilities**: read `lineage_table_latest` and `lineage_column_latest` from the audit product's prod namespace through StarRocks as `srv-openmetadata-lineage`; keep prod and uat rows; map them to lineage requests with column lineage and the pipeline; add the edges; remove the edges it published before that are no longer current; report tables not found.
- **Interfaces**: StarRocks (MySQL protocol, TLS verified); OpenMetadata lineage API.

## C6 Platform DAG bundle (`infra/airflow/platform_dags/`, Airflow workflows component)
- **Purpose**: platform-owned DAGs, independent of the products (Q2: always configured, local, read-only).
- **Responsibilities**: DAG `platform-openmetadata_sync` (daily, `max_active_runs` 1); each task starts one ingestion container (Docker socket, as `create_cluster` does) with C3 mounted read-only, the product files and secret files mounted read-only from host paths, on `openmetadata-ingest` and `openmetadata-identity`; removes the container afterwards; logs redacted.
- **Interfaces**: Docker API; Airflow.

## C7 StarRocks SQL access (existing)
- New service logins, native password, host-restricted to `OPENMETADATA_INGEST_SUBNET`:
  - `srv-openmetadata`: SELECT on each product's prod and uat namespaces and MV databases;
  - `srv-openmetadata-lineage`: SELECT on the audit product's prod `lineage_table_latest` and `lineage_column_latest` only.
- Created, granted and dropped by the user reconciler with the products while the module is enabled.

## C8 Identity (existing)
- Keycloak realm bootstrap: client `openmetadata` (OIDC, loopback redirect on `OPENMETADATA_HOST_PORT`) and service-account client `openmetadata-sync` (view users, query groups), while the module is enabled.
- Airflow: Viewer user `openmetadata-ingest`, created by `airflow-init`.

## C9 Metabase module (existing)
- The Metabase bootstrap creates a read-only account for the ingestion (a group that views every collection, no data access) while OpenMetadata is enabled.

## C10 Host scripts (existing)
- `scripts/setup/`: secrets (Postgres, the OpenMetadata JWT keys, the two StarRocks passwords, the Metabase and Airflow ingestion passwords, the `openmetadata-sync` client secret), staged in `.runtime/container-mounts/openmetadata/` (600).
- `scripts/lakehouse.sh`: `start-openmetadata`, `stop-openmetadata`, `openmetadata-status [--sync-now]`; `stop` and `reset` cover the module; the `OPENMETADATA_COMPOSE` file list.
- `scripts/operations/openmetadata-status.py`: the status report (FR-9).
- Vulnerability scan list: the OpenMetadata, OpenSearch and ingestion images.
