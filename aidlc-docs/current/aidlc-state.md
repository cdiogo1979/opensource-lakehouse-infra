# AI-DLC State Tracking

## Project Information
- Project Type: Brownfield
- Start Date: 2026-11-30T15:14:00Z
- Current Stage: DEPLOY - Deploy
- Intent: Airflow run hygiene, the follow-ups of intent 20261130-airflow-audit-exposure: (1) why the audit product's `starrocks_audit` loads failed nearly every hour from 2026-11-26 to 2026-11-30, (2) idle Spark run containers left behind, (3) Airflow task logs lost when its containers are recreated.
- Intent ID: 20261130-airflow-run-hygiene
- Previous Intent: aidlc-docs/archive/20261130-airflow-audit-exposure (closed; PR #7 open)
- Depth: Minimal (small)

## Workspace State
- **Existing Code**: Yes. Branch `fix-airflow-run-hygiene` from `close-airflow-audit-exposure` (PR #7 merges first); the checkout's code files are identical to main (only `aidlc-docs/` differ), so the switch rewrote no mounted file.
- **Reverse Engineering Needed**: No.

### Findings (2026-11-30, read-only)
1. **Failed tries of audit DAGs since 2026-11-26: 405.**
   - 85 ended in Airflow's `heartbeat timeout` (no heartbeat for 300 s; killed), at all hours, consistent with the Mac and the Docker VM sleeping. The Mac sleeps or dark-wakes 190–520 times a day.
   - 172 were fast (< 1 min) failures of `submit_starrocks_audit_event_fe_brz_load`, from 11-26 08:51 to 11-30 08:47.
2. **RustFS refused storage credentials** (`ExpiredToken`, `InvalidAccessKeyId`) every day from 11-26 (12–89 a day) until 2026-11-30 08:53:40, and never since. That matches finding 1's fast failures: the Iceberg writes failed on stale or unknown temporary credentials. Polaris was last restarted 11-27 09:44 (errors continued), so a Polaris restart didn't clear it. Something around 08:55–09:00 today did, probably the Polaris rollout's `lakehouse.sh start`. The VM clock is in sync now (+0.04 s); past drift can't be measured.
3. **Leftover containers:** all seven `airflow-spark-run` containers (`sleep infinity`) belong to runs where `stop_cluster` itself hit a heartbeat timeout mid-cleanup. `stop_cluster` removes the container before revoking the broker run, so only a killed `stop_cluster` (or a scheduler crash) leaks one. Labels carry only the role and the run handle, not the DAG run.
4. **Task logs:** `/opt/airflow/logs` lives in each container's writable layer (no volume), so recreating the scheduler loses every task log; that's why findings 1–2 can't be traced to error messages.
5. **Other:** the 11-30 09:50–13:20 `create_cluster` failures were the single-file mount incident (already fixed); 22 `create_cluster` fast failures over the period.

## Stage Progress
### INCEPTION PHASE
- [x] Workspace Detection
- [x] Reverse Engineering — SKIP
- [x] Requirements Analysis — approved 2026-11-30 (`inception/requirements/requirements.md`)
- [x] User Stories — SKIP
- [x] Workflow Planning — `inception/plans/execution-plan.md`
- [x] Application Design — SKIP (small)
- [x] Units Generation — SKIP
### CONSTRUCTION PHASE
- [x] Functional Design — inside requirements
- [x] NFR Requirements, NFR Design, Infrastructure Design — SKIP
- [x] Code Generation — `construction/airflow-run-hygiene/code/summary.md`
- [x] Build and Test — passed 2026-11-30 (`construction/build-and-test/build-and-test-summary.md`)
### DEPLOY PHASE
- [x] Deploy handoff — PR #8 merged 2026-11-30 17:10Z; the running platform already runs it

## Extension Configuration
| Extension | Enabled | Decided At |
|---|---|---|
| Security Baseline | Yes | Requirements Analysis |
| Resiliency Baseline | No (PoC) | Requirements Analysis |
| Property-Based Testing | No (small) | Requirements Analysis |

## Intent Lifecycle
<!-- intent-lifecycle:start -->
```json
{
  "archive": "aidlc-docs/archive/20261130-airflow-run-hygiene",
  "current_stage": "DEPLOY - Deploy",
  "intent_id": "20261130-airflow-run-hygiene",
  "name": "Airflow Run Hygiene",
  "previous_intent": "aidlc-docs/archive/20261130-airflow-audit-exposure",
  "status": "CLOSED",
  "summary": "aidlc-docs/archive/20261130-airflow-run-hygiene/intent-summary.md"
}
```
<!-- intent-lifecycle:end -->
