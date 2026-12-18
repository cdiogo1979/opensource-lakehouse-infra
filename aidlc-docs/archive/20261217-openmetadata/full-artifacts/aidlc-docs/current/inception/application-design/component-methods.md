# Component Methods: OpenMetadata Catalog

Signatures and purposes only; the rules are designed in Functional Design. Python 3, standard types; `Product` is the platform's parsed product file (`infra/products/data_products.py`).

## C2 Bootstrap (`bootstrap-openmetadata.py`)
| Method | Purpose |
|---|---|
| `main(argv: list[str]) -> int` | Run all steps; non-zero on failure |
| `wait_ready(api: OmClient, timeout_s: int) -> None` | Wait for the server's health endpoint |
| `ensure_bot(api: OmClient, token_path: Path) -> None` | Ingestion bot and its token file (600), rotated only on request |
| `ensure_services(api: OmClient, settings: ModuleSettings) -> list[str]` | The StarRocks, Metabase and Airflow services; returns names created or changed |
| `set_dag_paused(airflow: AirflowClient, dag_id: str, paused: bool) -> None` | Unpause at start, pause at stop |

## C3 Ingestion runner (`lakehouse_openmetadata`)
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

## C4 Access sync (`lakehouse_openmetadata.access`)
| Method | Purpose |
|---|---|
| `desired_access(products: list[Product], groups: dict[str, set[str]]) -> AccessModel` | Pure: domains, teams, memberships, policies from product files and Keycloak group members |
| `current_access(api: OmClient) -> AccessModel` | Read the same from OpenMetadata |
| `plan_access(desired: AccessModel, current: AccessModel) -> list[Change]` | Pure: creates, updates and removals |
| `assign_assets(api: OmClient, products: list[Product]) -> AssetReport` | Assets to their product's domain and owner team |
| `apply_changes(api: OmClient, changes: list[Change]) -> None` | Apply in order; idempotent |
| `keycloak_groups(kc: KeycloakClient) -> dict[str, set[str]]` | Group name to member usernames |

## C5 Lineage publish (`lakehouse_openmetadata.lineage`)
| Method | Purpose |
|---|---|
| `read_latest(conn, audit_namespace: str) -> tuple[list[TableRow], list[ColumnRow]]` | Read the two gold tables |
| `to_edges(tables: list[TableRow], columns: list[ColumnRow], catalogs: dict[str, str]) -> list[Edge]` | Pure: rows for `lakehouse` and `lakehouse_uat` to edges (from table, to table, column lineage, pipeline), keyed by target |
| `stale_edges(published: list[Edge], latest: list[Edge]) -> list[Edge]` | Pure: platform-published edges whose target has a newer, different lineage |
| `resolve(api: OmClient, edges: list[Edge]) -> tuple[list[ResolvedEdge], list[Missing]]` | Edge names to OpenMetadata IDs; missing tables reported |
| `publish(api: OmClient, add: list[ResolvedEdge], remove: list[ResolvedEdge]) -> PublishReport` | Add and remove edges, marked with the platform's source |

## C6 Platform DAG (`infra/airflow/platform_dags/openmetadata_sync.py`)
| Method | Purpose |
|---|---|
| `build_dag() -> DAG` | `platform-openmetadata_sync`, daily, `max_active_runs` 1 |
| `run_ingestion_container(task: str, environment: str \| None) -> None` | Start, stream logs (redacted), wait, remove; raise on non-zero exit |

## C7 StarRocks reconciler (existing, extended)
| Method | Purpose |
|---|---|
| `openmetadata_users(products: list[Product], enabled: bool, subnet: str) -> list[ServiceUser]` | Pure: the two service users and their grants, none when disabled |

## C10 Status (`scripts/operations/openmetadata-status.py`)
| Method | Purpose |
|---|---|
| `main(argv: list[str]) -> int` | Print the report; `--sync-now` triggers a DAG run |
| `collect(api: OmClient, airflow: AirflowClient) -> StatusReport` | Health, last run per task, counts, skips |
