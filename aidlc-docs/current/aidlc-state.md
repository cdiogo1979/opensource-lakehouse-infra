# AI-DLC State Tracking

## Project Information
- Project Type: Brownfield
- Start Date: 2026-11-30T12:36:14Z
- Current Stage: DEPLOY - Deploy
- Intent: Platform support for the audit data product's Airflow source: expose Airflow's DAG runs, task instances, task history and audit log read-only, over TLS, through a StarRocks JDBC catalog `airflow_audit`, with `platform_sources.airflow_audit` grants.
- Intent ID: 20261130-airflow-audit-exposure
- Previous Intent: aidlc-docs/archive/20261130-apk-version-pins (closed)
- Paired intent: opensource-lakehouse-audit-dp `20261130-airflow-job-audit` (Application Design approved; AD-1 is this intent's views contract)
- Depth: Standard (follows the Polaris audit capture pattern)

## Workspace State
- **Existing Code**: Yes. Branch `airflow-audit-exposure` from main `3154669`.
- **Reverse Engineering Needed**: No (canonical knowledge current; `functional-design/polaris-audit-export.md` is the pattern).

### Findings (2026-11-30, live, read-only)
1. Airflow 3.3.2, metadata DB `airflow-postgres` (postgres 17.11, alembic `d2f4e1b3c5a7`), network `airflow-internal` only, `ssl=off`, image-default `pg_hba.conf` (`host all all all scram-sha-256`), one role `airflow`.
2. Every AD-1 column exists. Keys: `dag_run.id` (unique `dag_id, run_id`), `task_instance.id` uuid (unique `dag_id, task_id, run_id, map_index`), `task_instance_history.task_instance_id` uuid (unique with `try_number`), `log.id`.
3. `airflow-init` runs `airflow db migrate` on every `start-airflow`; Airflow has no row purge here (retention unchanged, audit-dp FR-1).
4. `start` (core, StarRocks) and `start-airflow` are separate commands; the StarRocks FE and BE mount CA files at start, so the Airflow DB CA must exist before StarRocks starts.

## Stage Progress
### INCEPTION PHASE
- [x] Workspace Detection
- [x] Reverse Engineering — SKIP
- [x] Requirements Analysis — approved 2026-11-30 (`inception/requirements/requirements.md`)
- [x] User Stories — SKIP (platform plumbing; consumer is the paired product intent)
- [x] Workflow Planning — `inception/plans/execution-plan.md`
- [x] Application Design — approved 2026-11-30 (`inception/application-design/`)
- [x] Units Generation — SKIP (one unit `airflow-audit-exposure`)
### CONSTRUCTION PHASE
- [x] Functional Design — approved 2026-11-30 (`construction/airflow-audit-exposure/functional-design/`)
- [x] NFR Requirements, NFR Design, Infrastructure Design — SKIP
- [x] Code Generation — approved 2026-11-30 (`construction/airflow-audit-exposure/code/summary.md`)
- [x] Build and Test — passed 2026-11-30 (`construction/build-and-test/build-and-test-summary.md`); the audit product's uat and production loads passed
### DEPLOY PHASE
- [x] Deploy handoff — PR #6 merged 2026-11-30 15:03Z; the running platform already ran this code

## Extension Configuration
| Extension | Enabled | Decided At |
|---|---|---|
| Security Baseline | Yes | Requirements Analysis |
| Resiliency Baseline | No (PoC) | Requirements Analysis |
| Property-Based Testing | Partial (pure functions) | Requirements Analysis |

## Intent Lifecycle
<!-- intent-lifecycle:start -->
```json
{
  "archive": "aidlc-docs/archive/20261130-airflow-audit-exposure",
  "current_stage": "DEPLOY - Deploy",
  "intent_id": "20261130-airflow-audit-exposure",
  "name": "Airflow Audit Exposure",
  "previous_intent": "aidlc-docs/archive/20261130-apk-version-pins",
  "status": "CLOSED",
  "summary": "aidlc-docs/archive/20261130-airflow-audit-exposure/intent-summary.md"
}
```
<!-- intent-lifecycle:end -->
