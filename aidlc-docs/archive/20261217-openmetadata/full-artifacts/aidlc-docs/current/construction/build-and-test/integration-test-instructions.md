# Integration Test Instructions: `openmetadata`

A live run on the platform. It recreates Keycloak, the StarRocks FE, Airflow's API server, scheduler and DAG processor, and Metabase once (about a minute of paused sign-ins, queries and runs).

## Setup
The branch lives in the worktree `infra-openmetadata`, and the platform's `.runtime/` lives in the main checkout. To test without merging, run the commands from the worktree with its `.runtime` pointing at the main checkout's (`ln -s ../opensource-lakehouse-infra/.runtime .runtime` in the worktree). Compose then mounts the worktree's files. After the merge, rerun `start-airflow` and `start-openmetadata` from the main checkout so the mounts point back there.

```sh
./scripts/lakehouse.sh start-airflow         # platform bundle and mounts
./scripts/lakehouse.sh start-metabase        # optional, for scenario 4
./scripts/lakehouse.sh start-openmetadata
./scripts/lakehouse.sh openmetadata-status
```

## Scenarios
| # | Scenario | Pass when |
|---|---|---|
| 1 | Start | The three services are healthy; bots created; the DAG is unpaused and its first run starts |
| 2 | StarRocks metadata | `starrocks_prod` and `starrocks_uat` list the products' namespaces and MV databases, nothing else |
| 3 | Airflow | Every DAG with its tasks and runs, as the Viewer `openmetadata-ingest` |
| 4 | Metabase | Product collections' dashboards and charts, with lineage to StarRocks tables; skipped (not failed) when Metabase is stopped |
| 5 | Access | Domains, teams with Keycloak members, `role-platform-admin` admins, owners and tags on assets; default edit rule narrowed |
| 6 | Data values | An analyst of a product with `access.analyst.uat: none` sees uat metadata but no sample rows or profile; with `read` sees them; MVs follow `materialized_views` |
| 7 | Profiler and samples | Profiles (no median or quartiles) and 20 sample rows on in-scope tables |
| 8 | Lineage | Edges from the audit product's gold tables with column lineage and pipeline; a rerun changes nothing; an edge added by hand is kept |
| 9 | Sign-in | A realm user signs in through Keycloak at `http://localhost:8585` and `http://127.0.0.1:8585` |
| 10 | Logs | No token, password or sample row in the task logs |
| 11 | Stop | `stop-openmetadata` stops the services and pauses the DAG; data kept |

## Cleanup
`./scripts/lakehouse.sh stop-openmetadata`. Remove the worktree's `.runtime` link after the merge.
