# Build and Test Summary: DAG Processor Callback Stats (`20261206-dag-processor-callback-stats`)

All runs are from 2026-12-06, on branch `dag-processor-callback-stats` in worktree `../infra-dag-processor`.

## Build

- `docker build -t local/lakehouse-airflow:callback-stats-test infra/airflow` succeeded.
- The running image, `local/lakehouse-airflow:3.3.2`, was not touched, and no service was recreated.
- Inside the built image:
  - `/opt/airflow/config` is `drwxr-xr-x airflow:root`;
  - `airflow_local_settings.py` is `-rw-r--r-- airflow:root`;
  - `import airflow` puts the folder on `sys.path` and loads the module from there;
  - `airflow.settings` gains no name from it.

## Tests

| Suite | Command | Result |
|---|---|---|
| Host | `python3 -m pytest -q --ignore=tests/jupyterhub/test_unit2_token_broker.py` | 851 passed, 5 skipped (the ignored file needs `tornado`, which the host lacks; same on main) |
| Airflow image (test tag) | `AIRFLOW_IMAGE=local/lakehouse-airflow:callback-stats-test scripts/verify/dag-factory-tests.sh` | 156 passed, 14 of them new |
| Docs links | `python3 scripts/verify/docs-links.py` | 26 files, none broken |

## Process checks in the test image

These ran against a throwaway SQLite database, never the platform's Postgres:

| Process | Result |
|---|---|
| `airflow dag-processor` | Logs `DAG processor callback-stats patch installed for Airflow 3.3.2 [lakehouse.dag_processor_patch]` on its first loop. |
| `airflow scheduler` | No patch line: the patch isn't installed outside the DAG processor. |
| `install(version="3.4.0")` | Logs `DAG processor callback-stats patch skipped: written for Airflow 3.3.2, running 3.4.0`. Returns False and leaves `_collect_results` unchanged. |

## Defects found and fixed in this stage

1. **The config folder was unreadable.** `/opt/airflow/config` doesn't exist in the base image, so `COPY --chmod=644` created it as mode 644, without the execute bit. Airflow couldn't import the module, because the `airflow` user couldn't enter the folder.
   - The repository-mounted test run couldn't see this.
   - Fix: the Dockerfile's `mkdir` step creates the folder, and the contract test checks it.
2. **The install log line was lost.** Airflow imports local settings before `configure_logging()`, so an INFO line logged at install was dropped.
   - Fix: the wrapper logs "installed" on its first `_collect_results` call. That also shows the running manager uses the patched method.
   - A new test covers it: the announcement comes once, on the first call. Skip warnings still reach stderr through Python's last-resort handler.

## Not verified here

The live check is deferred to deploy verification. It needs a heartbeat-timeout callback from a real run, so it covers:
- the patch in the running DAG processor;
- a "Dropped callback-only parse stats" line after the next sleep that fails a task;
- no parse loop.
