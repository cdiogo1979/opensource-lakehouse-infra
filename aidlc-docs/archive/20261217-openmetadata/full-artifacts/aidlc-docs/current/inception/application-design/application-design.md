# Application Design: OpenMetadata Catalog (`20261217-openmetadata`)

Consolidates `components.md`, `component-methods.md`, `services.md` and `component-dependency.md`. Inputs: `../requirements/requirements.md`, `../plans/execution-plan.md`, `../plans/application-design-plan.md` (answers: configurations built at run time; the platform bundle always configured; a domain per product; the lineage publish and team sync in the ingestion image).

## Decisions
- **New component** OpenMetadata module (services, bootstrap, ingestion runner, access sync, lineage publish); existing components extended: Airflow workflows (first platform-owned DAG bundle, always configured, the DAG paused while the module is stopped), StarRocks SQL access (two service users), identity (two Keycloak clients, an Airflow Viewer), Metabase (an ingestion account), host scripts.
- **The 2026-11-09 decision** not to adopt a local platform bundle concerned product DAGs; it stays for them. Platform-owned DAGs get one local bundle `platform`.
- **Configurations as code**, built at run time from the product files and secret files; nothing is configured in the OpenMetadata UI.
- **Two core-declared internal networks** (`openmetadata-identity`, `openmetadata-ingest` with a fixed subnet for the host-restricted StarRocks users), so services in other module files can join them; the UI port on `openmetadata-web` only.
- **Order inside the DAG**: profiler and sample rows run only after the access sync, so data values never appear before the policies that hide them.
- **To be settled in the trial**: the release and image pins; the StarRocks connector on Iceberg catalogs; the admin mapping and break-glass path; the Airflow 3.3.2 connector; the lineage API's source marking and deletion; policies on sample data and profiles; memory. *Settled in Code Generation step 1: see `construction/openmetadata/trial/trial-findings.md`; the functional design's business rules name each mechanism.*

## Requirement mapping
| Requirement | Components |
|---|---|
| FR-1 module, commands, bootstrap | C1, C2, C10 |
| FR-2 sign-in | C1, C8, S5 |
| FR-3 teams, permissions, data values | C4, S3 order |
| FR-4 platform DAGs | C6, C3 |
| FR-5 StarRocks | C3, C7 |
| FR-6 Metabase | C3, C9 |
| FR-7 Airflow | C3, C8 |
| FR-8 latest lineage | C5, C7 |
| FR-9 status | C10 (S4) |
| FR-10 docs | Code Generation step 6 |
| NFR-1 to NFR-6 | C1 pins and networks, C10 secrets and scan list, idempotent C2 to C5, tests in Code Generation |

## Components

New component: **OpenMetadata module** (C1 to C5). Changed existing components: C6 to C10.

### C1 OpenMetadata services (`compose.openmetadata.yml`, profile `openmetadata`)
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

### C2 OpenMetadata bootstrap (`infra/openmetadata/bootstrap-openmetadata.py`)
- **Purpose**: make a running server match the platform, idempotently, at each `start-openmetadata`.
- **Responsibilities**: the ingestion bot and its token file; the services (`starrocks_prod`, `starrocks_uat`, `metabase`, `airflow`); the domains, teams, roles and policies (by calling C4); unpausing `platform-openmetadata_sync`.
- **Interfaces**: OpenMetadata API (a 10-minute `admin` token signed with the platform-generated server key; trial T-3); Airflow API (pause and unpause).

### C3 Ingestion runner package (`infra/openmetadata/lakehouse_openmetadata/`, mounted read-only into the ingestion containers)
- **Purpose**: one entry point per DAG task, run inside the pinned OpenMetadata ingestion image.
- **Responsibilities**: build each workflow configuration at run time from the product files (mounted read-only) and the secret files (Q1); run OpenMetadata's workflow for StarRocks metadata and profiler (per environment), Metabase and Airflow; report a skip (Metabase not running) with its reason; exit non-zero on failure.
- **Interfaces**: CLI `python -m lakehouse_openmetadata <task> [--environment prod|uat]`; OpenMetadata's Python workflow API; product files; secret files.

### C4 Team and policy sync (`lakehouse_openmetadata.access`)
- **Purpose**: OpenMetadata domains, teams, memberships, ownership and policies derived from the product files and Keycloak groups (FR-3).
- **Responsibilities**: one domain and one team per product; sub-teams per product role; the product's assets assigned to its domain and owned by its team; edit policy for owners and developers; data-value visibility per environment; removal and report of what no product file or group describes.
- **Interfaces**: Keycloak admin API (service account `openmetadata-sync`: view users, query groups); OpenMetadata API (bot token).

### C5 Lineage publish (`lakehouse_openmetadata.lineage`)
- **Purpose**: each table's latest lineage in OpenMetadata (FR-8).
- **Responsibilities**: read `lineage_table_latest` and `lineage_column_latest` from the audit product's prod namespace through StarRocks as `srv-openmetadata-lineage`; keep prod and uat rows; map them to lineage requests with column lineage and the pipeline; add the edges; remove the edges it published before that are no longer current; report tables not found.
- **Interfaces**: StarRocks (MySQL protocol, TLS verified); OpenMetadata lineage API.

### C6 Platform DAG bundle (`infra/airflow/platform_dags/`, Airflow workflows component)
- **Purpose**: platform-owned DAGs, independent of the products (Q2: always configured, local, read-only).
- **Responsibilities**: DAG `platform-openmetadata_sync` (daily, `max_active_runs` 1); each task starts one ingestion container (Docker socket, as `create_cluster` does) with C3 mounted read-only, the product files and secret files mounted read-only from host paths, on `openmetadata-ingest` and `openmetadata-identity`; removes the container afterwards; logs redacted.
- **Interfaces**: Docker API; Airflow.

### C7 StarRocks SQL access (existing)
- New service logins, native password, host-restricted to `OPENMETADATA_INGEST_SUBNET`:
  - `srv-openmetadata`: SELECT on each product's prod and uat namespaces and MV databases;
  - `srv-openmetadata-lineage`: SELECT on the audit product's prod `lineage_table_latest` and `lineage_column_latest` only.
- Created, granted and dropped by the user reconciler with the products while the module is enabled.

### C8 Identity (existing)
- Keycloak realm bootstrap: client `openmetadata` (OIDC, loopback redirect on `OPENMETADATA_HOST_PORT`) and service-account client `openmetadata-sync` (view users, query groups), while the module is enabled.
- Airflow: Viewer user `openmetadata-ingest`, created by `airflow-init`.

### C9 Metabase module (existing)
- The Metabase bootstrap creates a read-only account for the ingestion (a group that views every collection, no data access) while OpenMetadata is enabled.

### C10 Host scripts (existing)
- `scripts/setup/`: secrets (Postgres, the OpenMetadata JWT keys, the two StarRocks passwords, the Metabase and Airflow ingestion passwords, the `openmetadata-sync` client secret), staged in `.runtime/container-mounts/openmetadata/` (600).
- `scripts/lakehouse.sh`: `start-openmetadata`, `stop-openmetadata`, `openmetadata-status [--sync-now]`; `stop` and `reset` cover the module; the `OPENMETADATA_COMPOSE` file list.
- `scripts/operations/openmetadata-status.py`: the status report (FR-9).
- Vulnerability scan list: the OpenMetadata, OpenSearch and ingestion images.

## Component Methods

Signatures and purposes only; the rules are designed in Functional Design. Python 3, standard types; `Product` is the platform's parsed product file (`infra/products/data_products.py`).

### C2 Bootstrap (`bootstrap-openmetadata.py`)
| Method | Purpose |
|---|---|
| `main(argv: list[str]) -> int` | Run all steps; non-zero on failure |
| `wait_ready(api: OmClient, timeout_s: int) -> None` | Wait for the server's health endpoint |
| `ensure_bot(api: OmClient, token_path: Path) -> None` | Ingestion bot and its token file (600), rotated only on request |
| `ensure_services(api: OmClient, settings: ModuleSettings) -> list[str]` | The StarRocks, Metabase and Airflow services; returns names created or changed |
| `set_dag_paused(airflow: AirflowClient, dag_id: str, paused: bool) -> None` | Unpause at start, pause at stop |

### C3 Ingestion runner (`lakehouse_openmetadata`)
| Method | Purpose |
|---|---|
| `main(argv: list[str]) -> int` | `<task> [--environment]`; 0 done, 0 with a logged skip, non-zero failure |
| `load_secrets(root: Path) -> Secrets` | Read the mounted secret files; never logged |
| `starrocks_metadata_config(products: list[Product], env: str, secrets: Secrets) -> dict` | Metadata workflow configuration for one environment |
| `starrocks_profiler_config(products: list[Product], env: str, secrets: Secrets) -> dict` | Profiler and sample-row workflow configuration |
| `metabase_config(secrets: Secrets) -> dict` | Metabase workflow configuration |
| `airflow_config(secrets: Secrets) -> dict` | Airflow REST API workflow configuration |
| `run_workflow(config: dict) -> WorkflowResult` | Run OpenMetadata's workflow; result with counts, warnings and failures |
| `metabase_available(url: str) -> bool` | Skip decision for the Metabase task |

### C4 Access sync (`lakehouse_openmetadata.access`)
| Method | Purpose |
|---|---|
| `desired_access(products: list[Product], groups: dict[str, set[str]]) -> AccessModel` | Pure: domains, teams, memberships, policies from product files and Keycloak group members |
| `current_access(api: OmClient) -> AccessModel` | Read the same from OpenMetadata |
| `plan_access(desired: AccessModel, current: AccessModel) -> list[Change]` | Pure: creates, updates and removals |
| `assign_assets(api: OmClient, products: list[Product]) -> AssetReport` | Assets to their product's domain and owner team |
| `apply_changes(api: OmClient, changes: list[Change]) -> None` | Apply in order; idempotent |
| `keycloak_groups(kc: KeycloakClient) -> dict[str, set[str]]` | Group name to member usernames |

### C5 Lineage publish (`lakehouse_openmetadata.lineage`)
| Method | Purpose |
|---|---|
| `read_latest(conn, audit_namespace: str) -> tuple[list[TableRow], list[ColumnRow]]` | Read the two gold tables |
| `to_edges(tables: list[TableRow], columns: list[ColumnRow], catalogs: dict[str, str]) -> list[Edge]` | Pure: rows for `lakehouse` and `lakehouse_uat` to edges (from table, to table, column lineage, pipeline), keyed by target |
| `stale_edges(published: list[Edge], latest: list[Edge]) -> list[Edge]` | Pure: platform-published edges whose target has a newer, different lineage |
| `resolve(api: OmClient, edges: list[Edge]) -> tuple[list[ResolvedEdge], list[Missing]]` | Edge names to OpenMetadata IDs; missing tables reported |
| `publish(api: OmClient, add: list[ResolvedEdge], remove: list[ResolvedEdge]) -> PublishReport` | Add and remove edges, marked with the platform's source |

### C6 Platform DAG (`infra/airflow/platform_dags/openmetadata_sync.py`)
| Method | Purpose |
|---|---|
| `build_dag() -> DAG` | `platform-openmetadata_sync`, daily, `max_active_runs` 1 |
| `run_ingestion_container(task: str, environment: str \| None) -> None` | Start, stream logs (redacted), wait, remove; raise on non-zero exit |

### C7 StarRocks reconciler (existing, extended)
| Method | Purpose |
|---|---|
| `openmetadata_users(products: list[Product], enabled: bool, subnet: str) -> list[ServiceUser]` | Pure: the two service users and their grants, none when disabled |

### C10 Status (`scripts/operations/openmetadata-status.py`)
| Method | Purpose |
|---|---|
| `main(argv: list[str]) -> int` | Print the report; `--sync-now` triggers a DAG run |
| `collect(api: OmClient, airflow: AirflowClient) -> StatusReport` | Health, last run per task, counts, skips |

## Services and Orchestration

### S1 `start-openmetadata`
1. Checks that Keycloak, StarRocks and Airflow are enabled and healthy; refuses otherwise with the reason.
2. Prepares secrets (`scripts/setup/`) and stages them for the containers (600).
3. Runs the Keycloak realm bootstrap (clients `openmetadata`, `openmetadata-sync`) and the StarRocks user reconciler (the two service users).
4. Starts `openmetadata-db`, `openmetadata-search`, then `openmetadata` (migrate, then serve); waits for health.
5. Runs the bootstrap (C2): bot, services, access sync (C4), unpause the DAG.
6. Prints the URL and the next scheduled run.

### S2 `stop-openmetadata`
Pauses the DAG, waits for a running sync to end or times out (and then stops its containers), stops the three services. Volumes, core services and data stay. `stop` calls it first.

### S3 `platform-openmetadata_sync` (daily; on demand with `openmetadata-status --sync-now`)

| Task | Depends on | Runs (C3 task) |
|---|---|---|
| `starrocks_metadata_prod`, `starrocks_metadata_uat` | none | StarRocks metadata workflow per environment |
| `airflow` | none | Airflow REST API workflow |
| `metabase` | `starrocks_metadata_*` (dashboard lineage needs the tables) | Metabase workflow; skip when Metabase isn't running |
| `access` | `starrocks_metadata_*`, `airflow`, `metabase` | Team and policy sync and asset assignment (C4) |
| `starrocks_profiler_prod`, `starrocks_profiler_uat` | `access` (values are visible only once policies apply) | Profiler and sample rows per environment |
| `lineage` | `starrocks_metadata_*`, `airflow` | Lineage publish (C5) |

- Each task is one container from the pinned ingestion image, removed at the end; the task fails when the container exits non-zero.
- The profiler waits for `access` so that sample rows never appear before the policies that hide them.
- `access` and `lineage` run even when `metabase` is skipped (`trigger_rule` that accepts skipped upstream tasks, but not failed ones for `profiler`).

### S4 `openmetadata-status [--sync-now]`
Health of the three services; the DAG's paused state and last run per task with time and outcome; counts (tables per environment, dashboards, pipelines, platform lineage edges); skips and missing tables from the last run's logs. `--sync-now` triggers a run.

### S5 Sign-in
Browser to `127.0.0.1:8585`, redirected to Keycloak (`keycloak.localhost`), back with the ID token; OpenMetadata validates it with Keycloak's JWKS over `openmetadata-identity`. Admins: `role-platform-admin` (mechanism from the trial: admin principals list kept in sync by C4, or a claim mapping).

### S6 Upgrade and reset
- Upgrade: Airflow is recreated once (the bundle list gains `platform`); `start-openmetadata` runs migrations.
- `reset`: removes the module's volumes, networks and staged secrets.

## Component Dependencies

### Dependency matrix

| From | To | Protocol | Identity |
|---|---|---|---|
| Browser | C1 `openmetadata` | HTTP, `127.0.0.1:8585` | Keycloak OIDC |
| C1 `openmetadata` | Keycloak | HTTPS (JWKS, discovery) over `openmetadata-identity` | none |
| C1 `openmetadata` | `openmetadata-db`, `openmetadata-search` | Postgres, HTTP over `openmetadata` | generated passwords |
| C2 bootstrap (host, through `docker compose exec` or the published port) | C1 API; Airflow API | HTTP | break-glass admin; Airflow admin |
| C6 DAG (Airflow scheduler) | Docker daemon | Docker socket (already mounted) | none |
| C3 ingestion container | C1 API | HTTP over `openmetadata-ingest` | ingestion bot token |
| C3 (StarRocks tasks) | StarRocks FE | MySQL protocol, TLS verified, over `openmetadata-ingest` | `srv-openmetadata` |
| C3 (Airflow task) | Airflow API server | HTTP over `openmetadata-ingest` | Viewer `openmetadata-ingest` |
| C3 (Metabase task) | Metabase | HTTP over `openmetadata-ingest` | Metabase ingestion account |
| C4 access sync | Keycloak admin API | HTTPS over `openmetadata-identity` | client `openmetadata-sync` |
| C5 lineage | StarRocks FE | MySQL protocol, TLS verified | `srv-openmetadata-lineage` |
| C5 lineage | C1 lineage API | HTTP | bot token |

No component of the module needs internet access; images are pulled by the Docker daemon.

### Data flow

```mermaid
flowchart LR
    KC[Keycloak]
    SR[StarRocks FE]
    AF[Airflow API server]
    MB[Metabase]
    SCH[Airflow scheduler: platform-openmetadata_sync]
    ING[Ingestion containers: lakehouse_openmetadata]
    OM[OpenMetadata server]
    DB[(openmetadata-db)]
    OS[(openmetadata-search)]
    GOLD[(audit prod gold: lineage_table_latest, lineage_column_latest)]
    U[Browser]

    SCH -->|Docker socket| ING
    ING -->|metadata, profiler, samples| SR
    ING -->|DAGs, tasks, runs| AF
    ING -->|dashboards, questions| MB
    ING -->|groups| KC
    SR --- GOLD
    ING -->|entities, lineage, teams, policies| OM
    OM --> DB
    OM --> OS
    U -->|sign-in| KC
    U --> OM
    OM -->|JWKS| KC
```

Text alternative: the Airflow scheduler starts ingestion containers through the Docker socket. They read metadata, statistics and samples from StarRocks, DAGs and runs from the Airflow API, dashboards and questions from Metabase, groups from Keycloak, and the audit product's latest-lineage gold tables through StarRocks, and write entities, lineage, teams and policies to the OpenMetadata server, which stores them in its Postgres and indexes them in OpenSearch. People sign in through Keycloak; the server checks tokens with Keycloak's keys.

### Coupling notes
- The module depends on core, StarRocks and Airflow; nothing in them depends on the module (the core networks exist whatever its state, the DAG is paused, the service users exist only while it is enabled).
- The audit data product is read only; a change to its gold table contracts breaks C5, which is detected by a schema check at the start of the task (fails with the missing columns).
- Metabase is optional: its absence is a skip, not a failure.
