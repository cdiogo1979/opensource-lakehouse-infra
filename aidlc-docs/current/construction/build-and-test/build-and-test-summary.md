# Build and Test — `20261203-dag-one-active-run`

| Check | Result |
|---|---|
| `scripts/verify/dag-factory-tests.sh` (Airflow image): factory, workflow spec, MV promotion, task args | 139 passed (golden workflow DAG and the MV DAG assert `max_active_runs == 1`) |
| Live platform | Takes effect when the main checkout, which the dag-processor and scheduler mount, has this commit; then every product DAG shows "Max Active Runs 1" |
