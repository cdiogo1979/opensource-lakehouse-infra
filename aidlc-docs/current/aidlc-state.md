# AI-DLC State Tracking

## Project Information
- Project Type: Brownfield
- Start Date: 2026-12-18T12:42:47Z
- Lifecycle Phase: DEPLOY
- Lifecycle Status: VERIFICATION_COMPLETE
- Current Stage: DEPLOY - Deploy handoff (awaiting approval)
- Intent: Creating a data product also creates it in OpenMetadata as a data product, inside a domain given by a new parameter in the product YAML.
- Intent ID: 20261218-openmetadata-data-products
- Previous Intent: aidlc-docs/archive/20261217-openmetadata (closed)
- Depth: Standard

## Workspace State
- Existing Code: Yes (Python, shell, Compose; docs in Markdown)
- Worktree `../infra-dp-openmetadata`, branch `dp-openmetadata` from main (2dc0edb); the platform keeps running from the main checkout.
- Reverse engineering: not needed; canonical knowledge (`knowledge/opensource-lakehouse-infra/`) is current after the openmetadata closure.
- Facts found at intake:
  - `scripts/operations/create-data-product.sh` validates the file (`infra/products/data_products.py`, `parse_product`) and applies Keycloak, RustFS, Polaris, StarRocks, Jenkins, Airflow; `remove-data-product.sh` removes a product; namespaces, buckets and MV databases are locked once applied (`LOCKED_FIELDS`).
  - OpenMetadata is an optional module; the daily DAG `platform-openmetadata_sync` task `access` (`lakehouse_openmetadata/access.py`) creates one managed domain per product (named after the product, Source-aligned), a Department team `<product>` with that domain, role teams, and assigns each asset's domain, owners and tags. No OpenMetadata data products exist today.
  - Policies use the `LakehouseProduct` tag, not domains (trial T-7), so a shared domain does not change access.
  - The host has `.runtime/credentials/openmetadata-sync-bot-token`, so the create script can call OpenMetadata when the module runs.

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
- [ ] Units Generation: SKIP (planned; one unit `openmetadata-data-products`)
### CONSTRUCTION PHASE
- [x] Functional Design (`construction/openmetadata-data-products/functional-design/`; answers in `construction/plans/openmetadata-data-products-functional-design-plan.md`), approved 2026-12-18
- [ ] NFR Requirements, NFR Design, Infrastructure Design: SKIP (planned)
- [x] Code Generation (`construction/plans/openmetadata-data-products-code-generation-plan.md`, 9 steps; step 1 trial with a gate), plan approved 2026-12-18; steps 1-9 done, approved 2026-12-18
- [x] Build and Test (`construction/build-and-test/build-and-test-summary.md`), approved 2026-12-18
### DEPLOY PHASE
- [ ] Deploy handoff (`deploy/pr_request.md`, `deploy/deploy_instructions.md`), awaiting approval

## Extension Configuration
| Extension | Enabled | Decided At |
|---|---|---|
| Security Baseline | No | Requirements Analysis |
| Property-Based Testing | Partial (PBT-02, 03, 07, 08, 09 enforced) | Requirements Analysis |
| Resiliency Baseline | No | Requirements Analysis |
