# Audit Archive Pointer

The complete audit history through intent `20261203-observability-docs` is preserved at `aidlc-docs/archive/20261203-observability-docs/full-artifacts/aidlc-docs/current/audit.md`.

## Intent Closure: 20261203-observability-docs
**Archive**: `aidlc-docs/archive/20261203-observability-docs`
**Summary**: `aidlc-docs/archive/20261203-observability-docs/intent-summary.md`

## Intent Start: 20261203-dag-one-active-run
**Timestamp**: 2026-12-03T14:30:00Z
**User Input**: "merged, now do the max_active_runs fix"
**AI Response**: "Worktree ../infra-max-active-runs, branch dag-max-active-runs. The factory sets max_active_runs=1 (constant MAX_ACTIVE_RUNS) on every workflow DAG and on <bundle>-deploy_materialized_views; factory tests pin both; docs/reference/airflow.md and streaming-checkpoints.md describe it. scripts/verify/dag-factory-tests.sh: 139 passed. PR into main; the running platform picks it up once the main checkout has the commit."
**Context**: Minimal intent through Build and Test; Deploy handoff.
**User**: cdiogo1979
**Email**: cdiogo@gmail.com

---
