# Requirements — Airflow Run Hygiene (`20261130-airflow-run-hygiene`)

Small intent; findings in `aidlc-state.md`. User decisions (2026-11-30, all recommended):
- heartbeat timeout 30 min;
- sweep leftover run containers at each run;
- task logs on a volume with 30-day cleanup;
- detect and document credential refusals.

Extensions: Security on, Resiliency off (PoC), PBT off (small).

## FR-1 Tolerate host sleep (heartbeat)
1. Airflow's `[scheduler] task_instance_heartbeat_timeout` = 1800 s (env `AIRFLOW__SCHEDULER__TASK_INSTANCE_HEARTBEAT_TIMEOUT` in the common Airflow environment).
2. A task frozen by a sleep shorter than 30 minutes resumes instead of being killed. A truly dead task is failed after 30 minutes (documented in `limitations.md`).

## FR-2 Leftover Spark run containers
1. **Labels:** new run containers also carry `lakehouse-local.dag-id` and `lakehouse-local.run-id`, besides the role and run-handle labels, so operators can see what a container belongs to.
2. **Sweep:** `create_cluster` first removes every `airflow-spark-run` container created more than **24 hours** ago, whatever its DAG.
   - **Why 24 hours:** the broker's maximum run lifetime (`AIRFLOW_BROKER_MAX_RUN_SECONDS`, 86400). Past it, a run's token can't be renewed, so such a container can't be serving a live run.
   - **Failures:** a failed removal is logged and doesn't fail the run.
   - **Pure function:** the age decision is a pure function, `stale_run_containers(containers, now, max_age)`, so it can be tested.
3. **Visibility:** `airflow-status` prints the number of run containers and how many are older than 24 hours.
4. **One-off:** the seven existing leftovers (2026-11-27 to 2026-11-30, `sleep infinity`, their runs failed) are removed once during Build and Test. They were listed and checked first.
5. **Limit (documented):** a leftover lingers up to 24 hours, and its broker registration counts against the broker's 10 active runs until it expires.

## FR-3 Keep task logs
1. **Volume:** a named volume `airflow-logs` (`lakehouse-local_airflow-logs`) at `/opt/airflow/logs` for `airflow-scheduler`, `airflow-api-server`, `airflow-dag-processor` and `airflow-triggerer`, so logs survive recreation and the UI reads them.
2. **Cleanup:** a small service `airflow-log-cleanup` (Airflow image, profile `airflow`) deletes files older than 30 days, and then empty directories, once a day; it logs the count.
3. **Reset and status:** `reset` removes the volume; `airflow-status` shows the cleanup service.

## FR-4 Storage credential refusals (detect and document)
1. **`status`** prints `rustfs-auth` with the number of RustFS `ExpiredToken` / `InvalidAccessKeyId` / `AccessDenied` errors in the last hour, read from the RustFS container log. It prints only the count, never a key.
2. **`limitations.md`:**
   - **Symptom:** Spark writes fail at once, and `rustfs-auth` is above 0.
   - **Seen:** 2026-11-26 to 2026-11-30.
   - **Remedy:** `./scripts/lakehouse.sh start`; restart Polaris if it persists.
   - **Status:** the trigger is unproven; with task logs kept, the next occurrence shows its error.

## Non-functional
- **Security:** no secret in labels, logs or status. The cleanup service has only the logs volume. Run ids in labels are not secret (they're visible in Airflow).
- **Tests:**
  - contract tests for Compose (volume, cleanup service, heartbeat env), `lakehouse.sh` status lines and reset;
  - unit tests for `stale_run_containers` and the labels;
  - live checks: the volume survives a scheduler recreate, the sweep runs, status lines show.

## Out of scope
- Root-causing the credential refusals (FR-4 makes the next one traceable).
- `max_active_runs`.
- The `lakehouse_starrocks` port finding.
- `api_key` redaction.
