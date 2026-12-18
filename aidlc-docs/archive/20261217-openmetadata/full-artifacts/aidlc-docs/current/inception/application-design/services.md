# Services and Orchestration: OpenMetadata Catalog

## S1 `start-openmetadata`
1. Checks that Keycloak, StarRocks and Airflow are enabled and healthy; refuses otherwise with the reason.
2. Prepares secrets (`scripts/setup/`) and stages them for the containers (600).
3. Runs the Keycloak realm bootstrap (clients `openmetadata`, `openmetadata-sync`) and the StarRocks user reconciler (the two service users).
4. Starts `openmetadata-db`, `openmetadata-search`, then `openmetadata` (migrate, then serve); waits for health.
5. Runs the bootstrap (C2): bot, services, access sync (C4), unpause the DAG.
6. Prints the URL and the next scheduled run.

## S2 `stop-openmetadata`
Pauses the DAG, waits for a running sync to end or times out (and then stops its containers), stops the three services. Volumes, core services and data stay. `stop` calls it first.

## S3 `platform-openmetadata_sync` (daily; on demand with `openmetadata-status --sync-now`)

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

## S4 `openmetadata-status [--sync-now]`
Health of the three services; the DAG's paused state and last run per task with time and outcome; counts (tables per environment, dashboards, pipelines, platform lineage edges); skips and missing tables from the last run's logs. `--sync-now` triggers a run.

## S5 Sign-in
Browser to `127.0.0.1:8585`, redirected to Keycloak (`keycloak.localhost`), back with the ID token; OpenMetadata validates it with Keycloak's JWKS over `openmetadata-identity`. Admins: `role-platform-admin` (mechanism from the trial: admin principals list kept in sync by C4, or a claim mapping).

## S6 Upgrade and reset
- Upgrade: Airflow is recreated once (the bundle list gains `platform`); `start-openmetadata` runs migrations.
- `reset`: removes the module's volumes, networks and staged secrets.
