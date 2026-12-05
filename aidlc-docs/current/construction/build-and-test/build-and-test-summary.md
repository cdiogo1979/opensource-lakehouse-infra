# Build and Test Summary — Broker Run Reconcile (`20261205-broker-run-reconcile`)

Run on 2026-12-05 from the worktree `../infra-broker-reconcile` (branch `broker-run-reconcile`). The running platform was not touched.

## Build

| Step | Command | Result |
|---|---|---|
| Broker image | `docker build -t local/lakehouse-airflow-token-broker:reconcile-test infra/airflow-token-broker` | Built. `/app/app.py` holds the new code. Dependencies are unchanged (`requirements.txt` not modified). |

The test tag doesn't replace `local/lakehouse-airflow-token-broker:1.0.0`, which the running broker uses. The deploy rebuilds that tag from main after the merge.

## Tests

| Suite | Command | Result |
|---|---|---|
| Host | `python3 -m pytest -q --continue-on-collection-errors tests` | 850 passed, 4 skipped. `tests/jupyterhub/test_unit2_token_broker.py` can't be collected on the host (no `tornado`); the same happens on main. |
| Broker image (new build) | `AIRFLOW_BROKER_IMAGE=local/lakehouse-airflow-token-broker:reconcile-test scripts/verify/broker-unit-tests.sh` | 30 passed: 17 in `test_token_broker_reconcile.py`, 13 in `test_token_broker_writers.py`. |
| Airflow image (DAG factory) | `scripts/verify/dag-factory-tests.sh` | 142 passed, including the 3 `_broker_request` cases (429 named; 503 and 403 suppressed). |
| Docs links | `python3 scripts/verify/docs-links.py` | 26 files, no broken links. |

## Requirement coverage

| Requirement | Covered by |
|---|---|
| FR-1, release on `success`, `failed` or 404; release behaves like a revoke | `test_a_finished_or_vanished_run_is_released`: renewal 404, replay 409, counter, URL-encoded run ID |
| FR-2, reconcile before a 429 | `test_a_full_broker_releases_finished_runs_before_refusing` |
| FR-2, reconcile on a timer | `test_the_sweep_releases_on_its_own`; lifespan start and cancel exercised by both fixtures |
| FR-3, fail safe and grace period | `test_an_unfinished_run_keeps_its_slot`, `test_an_airflow_error_keeps_the_slot`, `test_an_unreachable_airflow_keeps_the_slot`, `test_a_young_registration_is_not_checked` |
| FR-4a, listing behind the control credential, no secrets | `test_the_listing_needs_the_control_credential_and_shows_no_secret`, `test_the_listing_is_documented_and_carries_no_secret` |
| FR-4b, gauge and counter | `test_the_gauge_follows_the_held_slots`; counter asserted in the release tests |
| FR-4c, logs without secrets | `test_release_and_refusal_logs_carry_no_secret`, `test_refusals_are_logged_without_secrets` |
| FR-4d, `create_cluster` 429 message | `test_a_full_broker_is_named_and_other_refusals_stay_suppressed` |
| FR-5, OpenAPI, docs, knowledge | contract test on `openapi.yaml`; DOC-01 sweep clean |

## Not run here (deploy verification)

The live check runs after the merge and is listed in the deploy instructions:
- recreate `airflow-token-broker` from main with no run in flight;
- `GET /v1/runs` returns `active: []`;
- the next scheduled audit run appears in the listing while it runs and is gone once it finishes;
- `/metrics` shows `airflow_broker_active_runs`.

## Noted, not part of this change

The main checkout showed 2 host test failures (`test_workflow_spec.py::test_p5_flat_and_subproject_repositories_round_trip`, `test_lakehouse_starrocks.py::test_settings_are_complete_or_refused_without_echoing_values`). Both pass on this branch, which comes from the same commit.
