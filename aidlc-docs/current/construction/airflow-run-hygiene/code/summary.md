# Code Summary — `airflow-run-hygiene`

## Changes
- **FR-1:** `AIRFLOW__SCHEDULER__TASK_INSTANCE_HEARTBEAT_TIMEOUT: "1800"` in the common Airflow environment.
- **FR-2:**
  - `factory.py`: `stale_run_containers` (pure), `_created_at` (Docker `Created` → aware datetime), `_remove_stale_run_containers` (called first by `create_cluster`; any exception is logged and never fails the run), and the labels `lakehouse-local.dag-id` and `lakehouse-local.run-id`.
  - `lakehouse.sh airflow-status`: `spark-run-containers  <n> (<m> older than 24h)`.
- **FR-3:**
  - The volume `airflow-logs` is mounted at `/opt/airflow/logs` on the scheduler, API server, DAG processor and triggerer.
  - The service `airflow-log-cleanup` (Airflow image, no network, only the volume, settings checked as whole numbers) runs `infra/airflow/airflow-log-cleanup.sh`. Start, stop and status include it, and `reset` removes the volume.
- **FR-4:** `lakehouse.sh status` prints `rustfs-auth  <n> credential refusal(s) in the last hour`. It counts the `S3Error { code: …` line only, so each refusal is counted once; that matches the 11-29 tally of 79. `limitations.md` gives the symptom, the history and the remedy.
- **Docs:** `airflow.md` (Run hygiene), `limitations.md`, and the knowledge application design (ten volumes).

## Checks
- **Host pytest:** 815 passed, 3 skipped, 1 failed, 1 deselected. The failure is the existing `test_workflow_spec.py::test_p5_flat_and_subproject_repositories_round_trip`: Hypothesis generated workflow names differing only in case, which the Mac's case-insensitive filesystem merges. That code is untouched and the test passes on Linux. It's a follow-up. The deselected case is the known `lakehouse_starrocks` port finding.
- **Airflow image** (`scripts/verify/dag-factory-tests.sh`): 123 passed, including the four new factory tests.
- **flake8** (long lines excluded), `bash -n`, `docker compose config`: clean.
- **Live status lines:** `spark-run-containers 7 (5 older than 24h)`, `rustfs-auth 0`.
