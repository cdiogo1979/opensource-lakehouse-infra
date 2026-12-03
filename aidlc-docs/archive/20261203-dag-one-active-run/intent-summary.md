# Intent Summary: DAG One Active Run

## Intent
DAG One Active Run (`20261203-dag-one-active-run`)

## Objective
Every DAG the platform factory builds allows one active run, so two runs of one workflow never write through the same streaming checkpoint at once.

## Date
2026-12-03

## Scope
infra/airflow/lakehouse_dags/factory.py, its tests and the Airflow and checkpoint references. Found by opensource-lakehouse-audit-dp 20261203-audit-semantic-models.

## Units / workstreams
DAG factory

## Major requirements
- FR-1 max_active_runs 1 on workflow DAGs and the MV deploy DAG.
- FR-2 tests pin it.
- FR-3 docs describe it.

## Architecture and design decisions
- One constant MAX_ACTIVE_RUNS for every DAG the factory builds, not a per-workflow option.
- Accepted: a hanging run holds its own DAG until its tasks time out.

## Implementation decisions
- Main checkout moved with git checkout -B main origin/main in one step, so files changed once; lakehouse_dags is a directory mount, so no container restarts.

## Deviations
- None recorded

## Verification
construction/build-and-test/build-and-test-summary.md: dag-factory-tests 139 passed; live: all 36 product DAGs max_active_runs 1 after the main checkout moved to main.

## Canonical documents updated
- aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/airflow-workflows.md

## Superseded decisions
- Airflow's default of 16 active runs per DAG.

## Archived artifacts
- aidlc-docs/archive/20261203-dag-one-active-run/full-artifacts/aidlc-docs/current/inception/requirements/requirements.md
- aidlc-docs/archive/20261203-dag-one-active-run/full-artifacts/aidlc-docs/current/construction/build-and-test/build-and-test-summary.md
- aidlc-docs/archive/20261203-dag-one-active-run/full-artifacts/infra/airflow/lakehouse_dags/factory.py
- aidlc-docs/archive/20261203-dag-one-active-run/full-artifacts/docs/reference/airflow.md

## Archive
- Full artifacts and audit snapshot: `aidlc-docs/archive/20261203-dag-one-active-run/full-artifacts/`
