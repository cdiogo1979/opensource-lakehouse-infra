# Requirements — DAG One Active Run (`20261203-dag-one-active-run`)

**Request:** "now do the max_active_runs fix", after the audit product's checks (intent `20261203-audit-semantic-models` in `opensource-lakehouse-audit-dp`) found StarRocks silver rows inserted twice.

**Cause:** on 2026-12-02 at 11:18, after an outage, two catch-up runs of `audit-main-starrocks_audit` ran the silver task one second apart. Both read the same checkpoint, and each insert-only MERGE inserted the same new rows: 987 events and 105 table accesses. The factory sets `catchup=False` but not `max_active_runs`, so Airflow's default of 16 runs per DAG applied.

- **FR-1:** Every DAG the factory builds allows one active run: the workflow DAGs and `<bundle>-deploy_materialized_views`. Later runs, scheduled or manual, wait as queued.
- **FR-2:** The factory tests pin it for both kinds of DAG.
- **FR-3:** The platform docs say it: `docs/reference/airflow.md` ("Runs and the writer") and `docs/reference/streaming-checkpoints.md` (one writer per checkpoint).
- **Trade-off, accepted:** a hanging run holds its DAG until its tasks time out or it is marked failed. Runs of other DAGs are unaffected.
- **Extensions:** Security baseline N/A (no new data, identities or secrets); Resiliency no (PoC); property-based testing no (one constant).
