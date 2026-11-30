# Build and Test Summary — Airflow Run Hygiene

## Automated
- **Host pytest:** 815 passed, 3 skipped. One existing failure, unrelated: `test_workflow_spec.py::test_p5…`, where Hypothesis names that differ only in case collide on the Mac's case-insensitive filesystem; it passes on Linux. One known deselection: the `lakehouse_starrocks` port finding. Both are follow-ups.
- **Airflow image:** `scripts/verify/dag-factory-tests.sh` reports 123 passed, including the sweep, label, time-parsing and failure-isolation tests.
- **Static checks:** flake8 (long lines excluded), `bash -n` and `docker compose config` are clean.

## Live (2026-11-30)
| Id | Check | Result |
|---|---|---|
| L-0 | Sweep in real runs, before `start-airflow` (the factory is a live directory mount, so the edited code ran at 16:20) | The 16:20 `starrocks_audit` runs removed the five leftovers older than 24 h. Every run 15:51–16:50 succeeded. One run logged `not checked: APIError` (main and uat removing the same container at once), which led to per-container error handling: a failure no longer skips the remaining containers |
| L-1 | `start-airflow` | exit 0 (16:58–17:00); `airflow-log-cleanup running`; `spark-run-containers 2 (0 older than 24h)` |
| L-2 | Heartbeat | `airflow config get-value scheduler task_instance_heartbeat_timeout` = 1800 |
| L-3 | Log volume | `lakehouse-local_airflow-logs` mounted at `/opt/airflow/logs` in the scheduler, API server, DAG processor, triggerer and cleanup service |
| L-4 | Logs survive recreation | A marker written in the scheduler was still there after `docker rm -f` of the scheduler and its recreation by `start-airflow` (container 21d522be1662 → b3a9ade07223); the marker was then removed |
| L-5 | Cleanup service | First pass at start: `0 file(s) older than 30 days deleted`; network `none`; no secret mounts |
| L-6 | `rustfs-auth` | `0 credential refusal(s) in the last hour`. The pattern counts each refusal once: 79 on 11-29, matching the error tally |
| L-7 | Runs under the new settings | `audit-uat-starrocks_audit` and `audit-main-starrocks_audit` triggered manually at 17:04: success; 11 task logs written to the volume (for example `create_cluster` with `Started reusable Spark container …`); their containers removed by `stop_cluster`; no heartbeat timeout since 17:00 |
| L-8 | Labels | Verified by the factory tests (Airflow image). Docker's event history isn't available on this engine, so the live labels of finished runs couldn't be read |

## Note
The factory is mounted as a live directory (`infra/airflow/lakehouse_dags`), so edits run in the next task without a restart. This intent's sweep therefore ran in real runs before review. It removed only containers more than 24 h old, and all runs succeeded. It's recorded here as a property of the platform, already documented for single-file mounts in `limitations.md`.
