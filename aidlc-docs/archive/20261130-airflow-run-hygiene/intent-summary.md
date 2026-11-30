# Intent Summary: Airflow Run Hygiene

## Intent
Airflow Run Hygiene (`20261130-airflow-run-hygiene`)

## Objective
Follow-ups 1-3 of the Airflow audit exposure: diagnose the audit loads' failures, stop leaving Spark run containers behind, and keep Airflow task logs across container recreation.

## Date
2026-11-30

## Scope
compose.airflow.yml (heartbeat timeout, logs volume, cleanup service), the DAG factory's create_cluster (sweep, labels), lakehouse.sh status lines and services, reset, docs. PR #8.

## Units / workstreams
airflow-run-hygiene (one unit)

## Major requirements
- Diagnosis: 85 failed tries by heartbeat timeout (host sleep); 172 fast StarRocks bronze failures matching RustFS credential refusals 2026-11-26 to 11-30 08:53; all leftover containers from stop_cluster killed mid-cleanup; task logs lost on recreation.
- Heartbeat timeout 1800 s (Q1:A); sweep leftover run containers at each run with DAG and run labels (Q2:A); logs volume with 30-day cleanup (Q3:A); detect and document credential refusals (Q4:A).
- Security on; Resiliency off (PoC); PBT off (small).

## Architecture and design decisions
- Leftover = run container older than the broker's 24-hour maximum run lifetime (tasks can't query run states in Airflow 3; broker registrations are in memory).
- Cleanup service on the Airflow image with network none and only the logs volume.
- rustfs-auth counts the 'S3Error { code: ...' log line only (one per refusal).

## Implementation decisions
- Sweep errors handled per container (a concurrent removal by another run no longer skips the rest), after a live APIError.
- Docker creation times parsed from inspect's RFC 3339 'Created' (aware), not the local-time CreatedAt column.

## Deviations
- The factory is a live directory mount: the sweep ran in real runs (16:20) before review; it removed only containers older than 24 h and every run succeeded.
- The credential refusals' trigger remains unproven (out of scope; logs now kept).
- Follow-ups: test_workflow_spec p5 case collision on macOS; lakehouse_starrocks port-digit finding; api_key not in the shared secret pattern.

## Verification
construction/build-and-test/build-and-test-summary.md: host pytest 815 passed (one existing macOS-only case-collision failure in test_workflow_spec, a follow-up); Airflow image 123 passed; live L-0 to L-8 (sweep removed five leftovers in real runs, heartbeat 1800, shared logs volume survived scheduler recreation, cleanup service, 17:04 audit runs succeeded with logs on the volume); labels verified by tests only.

## Canonical documents updated
- aidlc-docs/knowledge/opensource-lakehouse-infra/application-design.md
- aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/airflow-workflows.md

## Superseded decisions
- Airflow's default 300 s heartbeat timeout superseded by 1800 s.

## Archived artifacts
- aidlc-docs/archive/20261130-airflow-run-hygiene/full-artifacts/aidlc-docs/current/inception/plans/execution-plan.md
- aidlc-docs/archive/20261130-airflow-run-hygiene/full-artifacts/aidlc-docs/current/inception/requirements/requirement-verification-questions.md
- aidlc-docs/archive/20261130-airflow-run-hygiene/full-artifacts/aidlc-docs/current/inception/requirements/requirements.md
- aidlc-docs/archive/20261130-airflow-run-hygiene/full-artifacts/aidlc-docs/current/construction/airflow-run-hygiene/code/summary.md
- aidlc-docs/archive/20261130-airflow-run-hygiene/full-artifacts/aidlc-docs/current/construction/build-and-test/build-and-test-summary.md

## Archive
- Full artifacts and audit snapshot: `aidlc-docs/archive/20261130-airflow-run-hygiene/full-artifacts/`
