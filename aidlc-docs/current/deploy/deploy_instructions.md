# Deploy Instructions — Broker Run Reconcile (`20261205-broker-run-reconcile`)

Target: the local platform. Repository: `opensource-lakehouse-infra`, main checkout `~/code_repo/opensource-lakehouse-infra`. Every step is manual, run by the operator.

## 1. Merge the PR into main

- **Prerequisites:** PR review. CI is green if it runs.
- **Execution:** merge on GitHub.
- **Validation:** `git fetch origin && git log --oneline -1 origin/main` shows the merge.
- **Failure handling:** none needed; nothing is deployed yet.

## 2. Wait until no Airflow run is in flight

- **Why:** step 3 recreates `airflow-token-broker`, which drops every registration. A running Spark job would lose token renewal.
- **Execution:** in the Airflow UI, check that no DAG run is `running` or `queued`. Or run:
  ```sh
  docker exec lakehouse-local-airflow-postgres-1 sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Atc "select count(*) from dag_run where state in (\$\$running\$\$, \$\$queued\$\$)"'
  ```
  The audit DAGs run hourly at :05, :20, :35 and :50 and take a few minutes, so pick a gap between them.
- **Validation:** the count is 0.
- **Failure handling:** wait for the runs to finish.

## 3. Fast-forward the main checkout and apply

- **Prerequisites:** step 2. No local changes in the main checkout (`git status` clean, apart from untracked runtime files).
- **Execution:**
  ```sh
  cd ~/code_repo/opensource-lakehouse-infra
  git fetch origin && git merge --ff-only origin/main
  ./scripts/lakehouse.sh start-airflow
  ```
  - The changed platform files are `compose.airflow.yml`, `infra/airflow-token-broker/*` (built into the image) and `infra/airflow/lakehouse_dags/factory.py`. The factory is directory-mounted, not a single-file mount, so the fast-forward is safe for running containers.
  - `start-airflow` rebuilds `local/lakehouse-airflow-token-broker:1.0.0` (`up --build`) and recreates the broker, because its environment gained `AIRFLOW_BROKER_RECONCILE_SECONDS`. It recreates the other Airflow services only where their configuration changed, then verifies the DAGs.
- **Validation:** `start-airflow` exits 0, and `docker ps` shows `airflow-token-broker` healthy, created just now.
- **Failure handling:** if the broker doesn't become healthy, run `git -C ~/code_repo/opensource-lakehouse-infra reset --hard <previous main commit>`, then `start-airflow` again, which rebuilds the old broker. A reset is safe here because it rewrites only tracked files from this change, and step 2 ensures no run is in flight. Check the broker logs: `docker logs lakehouse-local-airflow-token-broker-1`.

## 4. Live check

- **Execution:**
  1. List the held slots, which should be empty right after the recreate:
     ```sh
     docker exec lakehouse-local-airflow-scheduler-1 python -c "import json; from lakehouse_dags.factory import _broker_request, _read_broker_control_token as t; print(json.dumps(_broker_request('GET', '/v1/runs', None, t()), indent=2))"
     ```
     Expect `{"capacity": 10, "active": []}`.
  2. During the next scheduled audit run (or trigger `audit-uat-airflow_audit` by hand), run the same command: its `dag_id` and `run_id` are listed.
  3. After the run succeeds, the command shows it gone. `stop_cluster` revokes it; the reconcile is the fallback.
  4. Metrics:
     ```sh
     docker exec lakehouse-local-airflow-scheduler-1 python -c "import ssl,urllib.request; print([l for l in urllib.request.urlopen('https://airflow-token-broker:8443/metrics', context=ssl.create_default_context(cafile='/run/certs/airflow-token-broker-ca.crt')).read().decode().splitlines() if l.startswith('airflow_broker_active_runs')])"
     ```
     Expect a line such as `airflow_broker_active_runs 0.0`.
- **Validation:** all four checks match. Record the result in `aidlc-docs/current/audit.md` at closure.
- **Failure handling:**
  - If audit runs fail at `create_cluster`, read the task log; a capacity refusal now names itself.
  - If the listing call fails with "request failed", check that the broker was rebuilt (`docker image inspect local/lakehouse-airflow-token-broker:1.0.0 --format '{{.Created}}'`).

## Cleanup (optional)

`docker image rm local/lakehouse-airflow-token-broker:reconcile-test`: the Build and Test image, which nothing uses.
