# Code Generation Plan — broker-run-reconcile

Unit: the Airflow writer token broker (`infra/airflow-token-broker/`), plus the `create_cluster` error message in the DAG factory.
Requirements: `inception/requirements/requirements.md` (FR-1 to FR-6). Plan: `inception/plans/execution-plan.md`.
Workspace: worktree `../infra-broker-reconcile`, branch `broker-run-reconcile`. Brownfield: files are modified in place, and no copies are made.

## Design decisions (within FR-1 to FR-4)

- **D1: Registration fields.** `Registration` gains `created_at` (UTC) and `release_reason`. A reconciled registration takes the new status `RELEASED`. It's handled like `REVOKED`:
  - it's removed from `registrations_by_handle` and its capability is wiped;
  - renewal answers 404, and a replay answers 409;
  - it's purged a day after `terminal_at`.
- **D2: One Airflow GET helper.** `_airflow_get(path)` carries the existing Viewer-token retry: a cached token refused with 401 or 403 is dropped, and the request is retried once. `_verify_bundle` uses the helper and keeps its behaviour and messages. `_run_state(dag_id, run_id)` returns the run's `state`, or `"missing"` on 404. It raises on anything else, and the `run_id` is URL-encoded (it contains `:` and `+`).
- **D3: Reconcile without holding the state lock during HTTP.** `_reconcile()` works in three steps:
  - under the lock, it takes the `ACTIVE` registrations created more than `reconcile_grace` ago (60 seconds; kept in `app.state` so tests can set 0);
  - outside the lock, it asks Airflow about each of them;
  - under the lock again, it releases those still `ACTIVE` whose state is `success`, `failed` or `missing`.

  Any error keeps the registration and logs the error type. It returns the number released.
- **D4: When it runs.**
  - **In `register_run`:** if the run is new and every slot is taken, it awaits `_reconcile()` before taking the lock. The existing capacity check then decides.
  - **On a timer:** a lifespan task runs `_reconcile()` every `AIRFLOW_BROKER_RECONCILE_SECONDS` (default 300; 0 turns it off). An error in one sweep is logged and never stops the loop, and the task is cancelled on shutdown.
- **D5: Visibility.**
  - `GET /v1/runs` (control credential) returns `{"capacity": N, "active": [{dag_id, run_id, created_at, expires_at}]}`, oldest first, with no handle, capability or token.
  - `Gauge airflow_broker_active_runs` (`set_function` on the handle map).
  - `Counter airflow_broker_reconciled_total{reason}`, with reasons `success`, `failed` and `missing`.
  - The request-metrics middleware labels `GET /v1/runs` as `list`, not `register`.
  - A 429 logs a warning with the capacity and the oldest active `dag_id`/`run_id`, and each release logs an info line. Neither ever includes a handle, capability or token.
- **D6: Factory message.** `_broker_request` keeps suppressing response bodies, except for a 429, which raises: "The token broker refused the run: all its active-run slots are held (capacity_exhausted). Finished runs are released within AIRFLOW_BROKER_RECONCILE_SECONDS; list them with GET /v1/runs."

## Steps

- [x] 1. `infra/airflow-token-broker/app.py`: D1, the `created_at` and `release_reason` fields and the `RELEASED` status.
- [x] 2. `app.py`: D2, `_airflow_get` and `_run_state`, with `_verify_bundle` refactored onto `_airflow_get`.
- [x] 3. `app.py`: D3, `_reconcile()`.
- [x] 4. `app.py`: D4, reconcile before a capacity refusal in `register_run`; the lifespan sweep task and the `AIRFLOW_BROKER_RECONCILE_SECONDS` setting (validated as 0 or more).
- [x] 5. `app.py`: D5, `GET /v1/runs`, the gauge, the counter, the middleware label and the log lines; module docstring updated.
- [x] 6. `infra/airflow-token-broker/openapi.yaml`: `GET /v1/runs` (security: control bearer; response schema without secrets).
- [x] 7. `compose.airflow.yml`: `AIRFLOW_BROKER_RECONCILE_SECONDS: ${AIRFLOW_BROKER_RECONCILE_SECONDS:-300}` on `airflow-token-broker`.
- [x] 8. `infra/airflow/lakehouse_dags/factory.py`: D6.
- [x] 9. Tests, new file `tests/airflow/test_token_broker_reconcile.py`. Host-side contract tests:
  - the compose setting is present;
  - the listing's code never puts `run_handle`, capability or token into the response;
  - `openapi.yaml` lists `GET /v1/runs`.

  Image-side behavioural tests, with a fake Airflow serving `dagRuns` states and a capacity of 10:
  - (a) `success`, `failed` and 404 are released and counted;
  - (b) `queued`, `running`, an Airflow 500 or a timeout, and the grace period all keep the registration;
  - (c) with 10 active runs, one of them finished, a new registration gets 201; with all 10 still running, it gets 429;
  - (d) a released run's renewal answers 404 and its replay 409;
  - (e) `GET /v1/runs` needs the control credential and returns only the four fields;
  - (f) the gauge follows the active count;
  - (g) a sweep, called directly, releases.

  `scripts/verify/broker-unit-tests.sh` runs the new file too.
- [x] 10. `tests/airflow/test_dag_factory.py`: a 429 raises the capacity message, and other HTTP errors keep the suppressed message.
- [x] 11. Docs:
  - `docs/reference/airflow.md`: the broker lifetime and release, and listing active runs;
  - `docs/reference/operations.md`: how to list broker runs;
  - `docs/security.md`, if it describes run-state expiry.
- [x] 12. Knowledge (DOC-01):
  - `knowledge/opensource-lakehouse-infra/application-design.md`, step 5 and the broker paragraph;
  - `functional-design/airflow-workflows.md`, the `stop_cluster` and paused-DAG notes and the `create_cluster` 429 message.

  Then grep `aidlc-docs/knowledge` and `docs` for "until expiry" and "expires on its own".
- [x] 13. Run the host tests (`pytest tests/airflow`) and the broker image tests (`scripts/verify/broker-unit-tests.sh`, on the current image, since the broker's dependencies are unchanged). Record the results for Build and Test.

## Security baseline check points

- The listing is gated by `require_control` and returns no secret fields; tests (e) and step 9's contract test cover both.
- Airflow access stays read-only, through the existing Viewer, and adds no new credential.
- The log lines carry no tokens, and the existing `test_refusals_are_logged_without_secrets` keeps covering `LOGGER.warning`. Step 9 extends it to `LOGGER.info`.
- The fail-safe rules (D3) mean an error never releases a run.
