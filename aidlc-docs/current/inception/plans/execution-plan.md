# Execution Plan — Airflow Run Hygiene

Small intent: requirements carry the functional detail. User Stories, Application Design, Units, Functional Design (separate), NFR and Infrastructure Design are skipped. Code Generation, Build and Test (live) and Deploy run.

| Step | Files |
|---|---|
| FR-1 heartbeat | `compose.airflow.yml` (common environment) |
| FR-2 leftovers | `infra/airflow/lakehouse_dags/factory.py` (`stale_run_containers`, `_created_at`, `_remove_stale_run_containers`, labels); `scripts/lakehouse.sh` (`airflow-status`) |
| FR-3 logs | `compose.airflow.yml` (volume `airflow-logs`, service `airflow-log-cleanup`), `infra/airflow/airflow-log-cleanup.sh`, `scripts/lakehouse.sh` (start, stop), `scripts/operations/reset-lakehouse.py` |
| FR-4 refusals | `scripts/lakehouse.sh` (`status` line `rustfs-auth`), `docs/reference/limitations.md` |
| Docs and tests | `docs/reference/airflow.md` (Run hygiene), knowledge application design; `tests/airflow/test_run_hygiene.py`, `tests/airflow/test_dag_factory.py`, `tests/operations/test_reset_lakehouse.py` |

Risk: low. `start-airflow` recreates the Airflow services (new environment and volume). Logs written before the change stay in the old containers' layers and are lost with them, as today.
