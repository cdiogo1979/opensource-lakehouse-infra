# AI-DLC State Tracking

## Project Information
- Project Type: Brownfield
- Start Date: 2026-12-18T18:20:24Z
- Lifecycle Phase: CLOSURE
- Lifecycle Status: COMPACTION
- Current Stage: CLOSURE - Artifact compaction
- Intent: Show the live StarRocks access grants on schemas and on tables, views and materialized views in OpenMetadata.
- Intent ID: 20261218-openmetadata-starrocks-grants
- Previous Intent: aidlc-docs/archive/20261218-openmetadata-data-products (closed)
- Depth: Standard

## Workspace State
- Existing Code: Yes (Python, shell, Compose; docs in Markdown)
- Worktree `../infra-om-grants`, branch `om-grants` from main (9190749); the platform keeps running from the main checkout.
- Reverse engineering: not needed; canonical knowledge (`knowledge/opensource-lakehouse-infra/`) is current after the data products closure.
- Facts found at intake:
  - `docs/future-work.md` row agreed 2026-12-18: the actual grants (hand-made ones included), not the product files' intended state; a read-only StarRocks user `srv-openmetadata-grants` with `SELECT` on `sys.grants_to_roles`, `sys.grants_to_users`, `sys.role_edges` instead of `user_admin` (to verify on 4.1.7, with external-catalog grants); StarRocks only.
  - Product roles (`role_<product>_<role>`, plus `role_platform_admin`) are managed by `infra/starrocks/bootstrap-starrocks.py`; grants are database-scoped (`USAGE ON CATALOG`, `SELECT ON ALL TABLES IN DATABASE d`, `... ALL MATERIALIZED VIEWS IN DATABASE d`), so a table's access mostly comes from its schema's grants. Unmanaged roles and unparsable grant forms are left alone and reported.
  - OpenMetadata services `starrocks_prod`, `starrocks_uat`: databases are catalogs, schemas are namespaces or MV databases; the daily DAG `platform-openmetadata_sync` and the product scripts run the access sync; everyone reads all metadata.
  - The StarRocks service users for OpenMetadata (`srv-openmetadata`, `srv-openmetadata-lineage`) are created by the user reconciler with a host pattern for the ingestion containers.

## Code Location Rules
- Application Code: workspace root (never in aidlc-docs/)
- Documentation: `README.md`, `docs/`, `CHANGELOG.md`; workflow records in `aidlc-docs/` only

## Stage Progress
### INCEPTION PHASE
- [x] Workspace Detection
- [x] Reverse Engineering: SKIP (canonical knowledge current)
- [x] Requirements Analysis (`inception/requirements/requirements.md`; answers in `requirement-verification-questions.md`), approved 2026-12-18
- [x] User Stories: SKIP
- [x] Workflow Planning (`inception/plans/execution-plan.md`), approved 2026-12-18
- [ ] Application Design: SKIP (planned)
- [ ] Units Generation: SKIP (planned; one unit `openmetadata-starrocks-grants`)
### CONSTRUCTION PHASE
- [ ] Functional Design (`construction/openmetadata-starrocks-grants/functional-design/`; answers in `construction/plans/openmetadata-starrocks-grants-functional-design-plan.md`), approved 2026-12-18
- [ ] NFR Requirements, NFR Design, Infrastructure Design: SKIP (planned)
- [ ] Code Generation (`construction/plans/openmetadata-starrocks-grants-code-generation-plan.md`, 6 steps; step 2 trial with a gate), plan approved 2026-12-18; steps 1-6 done (trial decision D-1: drop scope), approved 2026-12-18
- [ ] Build and Test (`construction/build-and-test/build-and-test-summary.md`), approved 2026-12-18
### DEPLOY PHASE
- [x] Deploy handoff (`deploy/pr_request.md`, `deploy/deploy_instructions.md`), approved 2026-12-18; #31 and fix #32 merged and deployed, verified 2026-12-18; closure approved 2026-12-18

## Extension Configuration
| Extension | Enabled | Decided At |
|---|---|---|
| Security Baseline | No | Requirements Analysis |
| Property-Based Testing | Partial (PBT-02, 03, 07, 08, 09 enforced) | Requirements Analysis |
| Resiliency Baseline | No | Requirements Analysis |

## Intent Lifecycle
<!-- intent-lifecycle:start -->
```json
{
  "archive": "aidlc-docs/archive/20261218-openmetadata-starrocks-grants",
  "current_stage": "CLOSURE - Artifact compaction",
  "intent_id": "20261218-openmetadata-starrocks-grants",
  "name": "OpenMetadata StarRocks grants",
  "previous_intent": "aidlc-docs/archive/20261218-openmetadata-data-products",
  "status": "CLOSED",
  "summary": "aidlc-docs/archive/20261218-openmetadata-starrocks-grants/intent-summary.md",
  "verification_outcome": "passed: grants tests and host suite (1 pre-existing unrelated failure); live DAG run after #32: 124 objects, 0 failed"
}
```
<!-- intent-lifecycle:end -->
