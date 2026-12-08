# Deploy Instructions: DAG Processor Callback Stats (`20261206-dag-processor-callback-stats`)

- **Target:** the local platform.
- **Repository:** `opensource-lakehouse-infra`; main checkout `~/code_repo/opensource-lakehouse-infra`.
- **Who runs it:** every step is manual, run by the operator.

## 1. Merge the PRs into main

- **Prerequisite:** merge PR #17, the closure of `20261205-broker-run-reconcile`, first. This branch starts from it, so after #17 is merged the PR shows only this change.
- **Execution:** merge #17, then this PR, on GitHub.
- **Validation:** `git fetch origin && git log --oneline -2 origin/main` shows both merges.
- **Failure handling:** none needed. Nothing is deployed yet.

## 2. Wait until no Airflow run is in flight

- **Why:** step 3 rebuilds the Airflow image and recreates every Airflow service that uses it, including the scheduler and the DAG processor. A running task would be cut off.
- **Execution:** in the Airflow UI, check that no DAG run is `running` or `queued`. Or run:
  ```sh
  docker exec lakehouse-local-airflow-postgres-1 sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Atc "select count(*) from dag_run where state in (\$\$running\$\$, \$\$queued\$\$)"'
  ```
  The audit DAGs start hourly at :05, :20, :35 and :50, so pick a gap between them.
- **Validation:** the count is 0.
- **Failure handling:** wait for the runs to finish.

## 3. Fast-forward the main checkout and apply

- **Prerequisites:** step 2 is done, and the main checkout has no local changes (`git status` clean, apart from untracked runtime files).
- **Execution:**
  ```sh
  cd ~/code_repo/opensource-lakehouse-infra
  git fetch origin && git merge --ff-only origin/main
  ./scripts/lakehouse.sh start-airflow
  ```
- **What changes:**
  - The changed platform files are `infra/airflow/Dockerfile` and the new `infra/airflow/airflow_local_settings.py`. Both are built into the image and neither is mounted, so the fast-forward is safe for running containers.
  - `start-airflow` rebuilds `local/lakehouse-airflow:3.3.2` and recreates the Airflow services on the new image, then verifies the DAGs.
- **Validation:** `start-airflow` exits 0, and `docker ps` shows the Airflow services created just now and healthy.
- **Failure handling:** if Airflow doesn't come up:
  1. Read the DAG processor's logs: `docker logs lakehouse-local-airflow-dag-processor-1`.
  2. If you need to roll back, `git -C ~/code_repo/opensource-lakehouse-infra reset --hard <previous main commit>` and run `start-airflow` again, which rebuilds the old image. This is safe because the reset rewrites only tracked files, and step 2 ensures no run is in flight.
  3. A failure to install the patch never stops Airflow; the module only logs a warning. A start failure therefore points elsewhere.

## 4. Live check

1. **The patch is active:**
   ```sh
   docker logs lakehouse-local-airflow-dag-processor-1 2>&1 | grep 'callback-stats patch'
   ```
   Expect one line: `DAG processor callback-stats patch installed for Airflow 3.3.2`.
2. **Parsing is normal:** in the minute after start-up, the processor parses each bundle file about every 30 seconds.
   ```sh
   docker logs --since 60s lakehouse-local-airflow-dag-processor-1 2>&1 | grep -c 'Bulk-writing'
   ```
   Expect a handful (four bundles, about twice a minute each), not hundreds. `docker stats --no-stream lakehouse-local-airflow-dag-processor-1` should show a few percent CPU at most.
3. **After the next sleep that fails a task** by heartbeat timeout, for example a night with the Mac asleep during runs:
   ```sh
   docker logs --since 12h lakehouse-local-airflow-dag-processor-1 2>&1 | grep 'Dropped callback-only parse stats'
   ```
   Expect a line per affected bundle file, while the parse rate and CPU from check 2 stay normal. This is the check that shows the fix. Until such a sleep happens, the intent stays at `VERIFICATION_PENDING`.
4. **Clean-up:** remove the test image built during Build and Test:
   ```sh
   docker image rm local/lakehouse-airflow:callback-stats-test
   ```
