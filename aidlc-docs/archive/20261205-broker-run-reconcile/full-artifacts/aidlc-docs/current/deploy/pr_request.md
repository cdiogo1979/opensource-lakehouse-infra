# Broker: release the slots of finished runs, and list held slots

Intent `20261205-broker-run-reconcile`.

## Problem

From about 19:00 UTC on 2026-12-04 to 18:41 UTC on 2026-12-05, every Airflow run failed at `create_cluster`. The token broker answered `429 capacity_exhausted` (126 refusals).

The broker allows 10 active runs (`AIRFLOW_BROKER_MAX_ACTIVE_RUNS`). It freed a slot only on a `DELETE` from the run's cleanup, or after the 24-hour expiry. During a night of host sleep, tasks were killed by heartbeat timeouts and a `create_cluster` died after registering, so ten runs never sent their `DELETE`. Their slots stayed held until the broker was restarted.

Nothing showed the cause:
- the broker logged nothing for a 429;
- it couldn't list its registrations;
- the task log only said "request failed".

## Solution

- **Reconcile against Airflow.** The broker asks the Airflow API, with the read-only Viewer it already uses for the bundle check (`GET /api/v2/dags/{dag}/dagRuns/{run}`), about each active registration older than 60 seconds. It releases those whose run is `success`, `failed` or gone (404). A released run behaves like a revoked one: renewal answers 404 and a replay answers 409. Its status is the new `RELEASED`.
- **When.**
  - Before refusing a new run for capacity.
  - Every `AIRFLOW_BROKER_RECONCILE_SECONDS` (default 300; 0 keeps only the check before a refusal).
- **Fail safe.**
  - `queued` or `running` runs keep their slots.
  - Any Airflow error, or a timeout, keeps the slot.
  - The Airflow calls happen outside the state lock, so renewals never wait on them.
  - The 24-hour expiry stays as the last resort.
- **Visibility.**
  - `GET /v1/runs`, behind the control credential, lists the capacity and the held slots (`dag_id`, `run_id`, `created_at`, `expires_at`), with no handle, capability or token.
  - `/metrics` adds `airflow_broker_active_runs` and `airflow_broker_reconciled_total{reason}`.
  - A 429 logs the oldest held run, and each release is logged.
  - `create_cluster` fails with "all its active-run slots are held" for a 429. Every other broker error keeps the suppressed message.

## Main changes

- `infra/airflow-token-broker/app.py`:
  - `_airflow_get` (the existing Viewer retry, now shared), `_run_state`, `_reconcile` and the lifespan sweep;
  - `GET /v1/runs`, the gauge and counter, the logs, and the `list` request-metrics label.
- `infra/airflow-token-broker/openapi.yaml`: `GET /v1/runs` and `RunListing`.
- `compose.airflow.yml`: `AIRFLOW_BROKER_RECONCILE_SECONDS` on `airflow-token-broker`.
- `infra/airflow/lakehouse_dags/factory.py`: the named 429 message.
- Tests:
  - new `tests/airflow/test_token_broker_reconcile.py` (17);
  - `tests/airflow/test_dag_factory.py` (3 cases);
  - `tests/airflow/test_token_broker_writers.py` (loads the broker module once per session);
  - `scripts/verify/broker-unit-tests.sh` runs both broker files.
- Docs and knowledge:
  - `docs/reference/airflow.md` (Run slots), `docs/reference/operations.md` (Broker run slots), `docs/security.md`;
  - `aidlc-docs/knowledge/.../application-design.md`, `functional-design/airflow-workflows.md`.

## Verification

- **Host:** `pytest tests`, 850 passed and 4 skipped. `tests/jupyterhub/test_unit2_token_broker.py` can't be collected on a host without `tornado`; the same happens on main.
- **Broker image** built from the branch (`:reconcile-test`): `scripts/verify/broker-unit-tests.sh`, 30 passed.
- **Airflow image:** `scripts/verify/dag-factory-tests.sh`, 142 passed.
- **Docs links:** clean.
- **Not yet run:** the live check against the running platform. It's part of the deploy (`deploy_instructions.md`, step 4).

## Deployment

Ordered steps are required: [`deploy_instructions.md`](deploy_instructions.md). In short:
1. merge;
2. with no run in flight, fast-forward the main checkout;
3. run `./scripts/lakehouse.sh start-airflow`, which rebuilds and recreates the broker;
4. run the live check.

## Risks and limitations

- **Recreating the broker drops every registration.** Do it with no run in flight, or a running Spark job loses token renewal.
- **A wrong release would cut off a live run.** Guarded: only `success`, `failed` and 404 release, any error keeps the slot, and a 60-second grace period applies.
- **Registrations are still held only in memory.** A broker restart still drops them, which is safe for runs.
- **Airflow load is small:** at most 10 reads per reconcile, every 5 minutes or before a refusal.
- **Not addressed:** the Airflow 3.3.2 DAG-processor re-parse loop seen after the same host sleep. A processor restart cleared it.
