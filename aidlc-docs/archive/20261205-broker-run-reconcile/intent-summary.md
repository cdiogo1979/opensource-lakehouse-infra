# Intent Summary: Broker Run Reconcile

## Intent
Broker Run Reconcile (`20261205-broker-run-reconcile`)

## Objective
The token broker frees a run's slot once Airflow reports the run finished, checks before refusing for capacity and every 300 s, and makes its held slots visible, so runs that never revoke (host sleep, heartbeat timeouts) can no longer block all loading for up to 24 hours.

## Date
2026-12-05

## Scope
infra/airflow-token-broker/app.py and openapi.yaml, compose.airflow.yml, infra/airflow/lakehouse_dags/factory.py (429 message), broker and factory tests, scripts/verify/broker-unit-tests.sh, docs (reference/airflow.md, reference/operations.md, security.md), knowledge. Excluded: persisting registrations across restarts, changing capacity or lifetime, the Airflow 3.3.2 DAG-processor re-parse loop.

## Units / workstreams
Airflow token broker

## Major requirements
- FR-1 release an ACTIVE registration when Airflow reports its run success, failed or gone (404); behaves like a revoke.
- FR-2 reconcile before a capacity refusal and every AIRFLOW_BROKER_RECONCILE_SECONDS (300; 0 = only before a refusal).
- FR-3 fail safe: Airflow errors keep the slot; 60 s grace; 24 h expiry stays the last resort.
- FR-4 GET /v1/runs (control credential, no handle/capability/token), airflow_broker_active_runs gauge, airflow_broker_reconciled_total counter, refusal and release logs, named create_cluster 429.
- FR-5/6 OpenAPI, docs, knowledge, tests.

## Architecture and design decisions
- Reconcile against the Airflow run state through the Viewer the broker already uses, instead of persisting state or shortening the 24 h lifetime.
- Airflow is queried outside the state lock so renewals never wait on it; release re-checks the registration under the lock.
- New status RELEASED distinguishes reconcile releases from DELETE revokes.

## Implementation decisions
- _airflow_get shares the existing Viewer-token retry between the bundle check and _run_state; run IDs are URL-encoded.
- Both broker test files load the app module once per session (Prometheus metrics register at import).
- Applied by merging PR #16 and start-airflow, which rebuilt and recreated the broker with no run in flight.

## Deviations
- The live check ran in Deploy verification rather than Build and Test, to avoid recreating the running broker with unmerged code.

## Verification
construction/build-and-test/build-and-test-summary.md: host 850 passed, broker image 30 passed (17 new), Airflow image 142 passed, docs links clean. Live after PR #16 and start-airflow: GET /v1/runs empty, 19:20 audit runs listed while running and released after, all four runs succeeded, airflow_broker_active_runs present.

## Canonical documents updated
- aidlc-docs/knowledge/opensource-lakehouse-infra/application-design.md
- aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/airflow-workflows.md

## Superseded decisions
- A never-revoked registration held its slot until the 24 h expiry; now it is released once Airflow reports the run finished.

## Archived artifacts
- aidlc-docs/archive/20261205-broker-run-reconcile/full-artifacts/aidlc-docs/current/inception/requirements/requirements.md
- aidlc-docs/archive/20261205-broker-run-reconcile/full-artifacts/aidlc-docs/current/inception/plans/execution-plan.md
- aidlc-docs/archive/20261205-broker-run-reconcile/full-artifacts/aidlc-docs/current/construction/plans/broker-run-reconcile-code-generation-plan.md
- aidlc-docs/archive/20261205-broker-run-reconcile/full-artifacts/aidlc-docs/current/construction/build-and-test/build-and-test-summary.md
- aidlc-docs/archive/20261205-broker-run-reconcile/full-artifacts/aidlc-docs/current/deploy/pr_request.md
- aidlc-docs/archive/20261205-broker-run-reconcile/full-artifacts/aidlc-docs/current/deploy/deploy_instructions.md
- aidlc-docs/archive/20261205-broker-run-reconcile/full-artifacts/infra/airflow-token-broker/app.py
- aidlc-docs/archive/20261205-broker-run-reconcile/full-artifacts/infra/airflow-token-broker/openapi.yaml
- aidlc-docs/archive/20261205-broker-run-reconcile/full-artifacts/compose.airflow.yml
- aidlc-docs/archive/20261205-broker-run-reconcile/full-artifacts/infra/airflow/lakehouse_dags/factory.py
- aidlc-docs/archive/20261205-broker-run-reconcile/full-artifacts/tests/airflow/test_token_broker_reconcile.py

## Archive
- Full artifacts and audit snapshot: `aidlc-docs/archive/20261205-broker-run-reconcile/full-artifacts/`
