# AI-DLC State Tracking

## Project Information
- Project Type: Brownfield
- Start Date: 2026-12-17T17:29:31Z
- Lifecycle Phase: CONSTRUCTION
- Current Stage: CONSTRUCTION - Build and Test (Code Generation done; live run waiting for the user's go-ahead)
- Intent: OpenMetadata as an optional module that ingests StarRocks metadata, Metabase, Airflow jobs, and the latest lineage of the objects.
- Intent ID: 20261217-openmetadata
- Previous Intent: aidlc-docs/archive/20261210-release-changelog (closed)
- Depth: Standard (high complexity; a trial is planned for the open points in requirements.md)

## Workspace State
- Existing Code: Yes (Python, shell, Compose, Dockerfiles; docs in Markdown)
- Worktree `../infra-openmetadata`, branch `openmetadata` from main (1b22784); the platform keeps running from the main checkout.
- Reverse engineering: not needed; canonical knowledge (`knowledge/opensource-lakehouse-infra/`) is current after the release change log closure.
- Facts found at intake:
  - optional modules follow the Metabase pattern: own Compose file, `start-<module>`, `stop-<module>`, `<module>-status`, a sync service, Keycloak or LDAP sign-in, published port on 127.0.0.1;
  - Spark lineage is OpenLineage JSON in the RustFS bucket `lakehouse-lineage` (`<product>/<env>/<day>/<run>/<ms>.json`, 30-day expiry); dataset names are storage paths, with the Polaris name in the `symlinks` facet; the parent job is the Airflow task;
  - Airflow 3.3.2, StarRocks 4.1.7 (Iceberg catalogs `lakehouse`, `lakehouse_uat`, `lakehouse_dev` per product), Metabase 0.65.6;
  - OpenMetadata 2.1 has a StarRocks connector, a Metabase connector, an Airflow REST API connection and an OpenLineage endpoint (`/api/v1/openlineage/lineage[/batch]`); column lineage needs the tables ingested first.

## Code Location Rules
- Application Code: workspace root (never in aidlc-docs/)
- Documentation: `README.md`, `docs/`, `CHANGELOG.md`; workflow records in `aidlc-docs/` only

## Stage Progress
### INCEPTION PHASE
- [x] Workspace Detection
- [x] Reverse Engineering: SKIP (canonical knowledge current)
- [x] Requirements Analysis (`inception/requirements/requirements.md`; answers in `requirement-verification-questions.md`), approved 2026-12-17
- [x] User Stories: SKIP
- [x] Workflow Planning (`inception/plans/execution-plan.md`), approved 2026-12-17
- [x] Application Design (`inception/application-design/`; answers in `inception/plans/application-design-plan.md`), approved 2026-12-17
- [x] Units Generation: SKIP (one unit `openmetadata`)
### CONSTRUCTION PHASE
- [x] Functional Design (`construction/openmetadata/functional-design/`; answers in `construction/plans/openmetadata-functional-design-plan.md`), approved 2026-12-17
- [x] NFR Requirements, NFR Design, Infrastructure Design: SKIP (per execution plan)
- [x] Code Generation (`construction/plans/openmetadata-code-generation-plan.md`, 13 steps; step 1 trial with a gate); plan pre-approved with "continue to build and test"
- [ ] Build and Test
### DEPLOY PHASE
- [ ] Deploy handoff

## Extension Configuration
| Extension | Enabled | Decided At |
|---|---|---|
| Security Baseline | No | Requirements Analysis |
| Property-Based Testing | Partial | Requirements Analysis |
| Resiliency Baseline | No | Requirements Analysis |

## Intent Lifecycle
<!-- intent-lifecycle:start -->
```json
{
  "archive": "aidlc-docs/archive/20261217-openmetadata",
  "current_stage": "CONSTRUCTION - Build and Test (approved)",
  "intent_id": "20261217-openmetadata",
  "name": "OpenMetadata Catalog",
  "previous_intent": "aidlc-docs/archive/20261210-release-changelog",
  "status": "CLOSED",
  "summary": "aidlc-docs/archive/20261217-openmetadata/intent-summary.md",
  "verification_outcome": "waived",
  "verification_waiver": {
    "accepted_by_user": true,
    "date": "2026-12-18",
    "limitation": "Not verified live: Metabase ingestion (Metabase not running; trial T-5 passed), browser sign-in (trial T-3 passed), stop-openmetadata. Everything else passed live (build-and-test-summary.md)."
  }
}
```
<!-- intent-lifecycle:end -->
