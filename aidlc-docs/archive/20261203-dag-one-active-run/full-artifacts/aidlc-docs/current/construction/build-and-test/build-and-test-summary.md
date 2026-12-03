# Build and Test — `20261203-dag-one-active-run`

| Check | Result |
|---|---|
| `scripts/verify/dag-factory-tests.sh` (Airflow image): factory, workflow spec, MV promotion, task args | 139 passed (golden workflow DAG and the MV DAG assert `max_active_runs == 1`) |
| Live platform (2026-12-03) | Main checkout moved from `spark-openlineage-capture` to `main` (3443d0a) in one step; `lakehouse_dags` is a directory mount, so dag-processor and scheduler see the new factory without restarts; `airflow dags details`: all 36 product DAGs `max_active_runs` 1; no import errors; containers healthy |
