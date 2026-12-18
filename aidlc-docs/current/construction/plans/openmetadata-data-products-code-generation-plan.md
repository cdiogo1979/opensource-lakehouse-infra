# Code Generation Plan: openmetadata-data-products

This plan is the single source of truth for Code Generation.
- **Unit**: `openmetadata-data-products` (one unit; no user stories, so it traces to FR and BR ids).
- **Workspace**: worktree `../infra-dp-openmetadata`, branch `dp-openmetadata`. Code at the workspace root, never in `aidlc-docs/`.
- **Platform**: runs from the main checkout and is not touched, apart from the trial in step 1.

## Steps

### Step 1: Trial against OpenMetadata 2.1.1 (gate)
Run on the running platform, with entities named `aidlc-trial-*` that are deleted at the end.
- [x] T-1 (OP-1): create a domain and a data product (`PUT /v1/dataProducts`, `domains`). Add and remove one existing table as an asset, then restore that table's domain and data products exactly. Confirm whether an asset must already be in the data product's domain.
- [x] T-2 (OP-2): move a data product to a second domain. Try `PATCH /domains` first, then recreate, and see what happens to its assets.
- [x] T-3 (OP-3): delete a domain without `recursive` while it still holds a data product (expected to be refused), then delete it once empty. Check that `recursive=true` does not delete assets.
- [x] T-4: domain owners as several users; `displayName` with `&` and accents; a slug name with hyphens.
- [x] T-5: time a full access sync run from the host, using the host URLs and the credential files. It makes the same idempotent writes as the daily task.
- [x] Record the results in `construction/openmetadata-data-products/trial-results.md`. **Gate**: show the results and adjust the design if needed before step 2.

### Step 2: Product schema (FR-1, BR-D1)
- [x] `infra/products/data_products.py`:
  - add the optional `domain` key;
  - add `DOMAIN_PATTERN` and `domain_slug()`;
  - add `ProductDomain` and `Product.domain`;
  - give the boolean or null hint for `domain`;
  - in `check_collisions`, catch one slug written two ways.
- [x] `infra/products/template.yaml`: `domain: {name}` with a comment (BR-D1.6).
- [x] Tests (`tests/.../test_data_products*`):
  - parsing, the default, rejected values, the collision;
  - PBT-02 round trip of the `--init` render with a generated domain;
  - PBT-03 slug invariants, and the slug of a product name is the name itself.

### Step 3: Plan model (FR-2, FR-4, BR-D2 to BR-D6)
- [x] `infra/openmetadata/lakehouse_openmetadata/access_model.py`:
  - split `AccessModel.products` from `domains`;
  - add `DomainSpec`, `DataProductSpec`, `desired_catalog`, `CatalogChange`, `plan_catalog` (BR-D5 order), `apply_catalog` and `data_product_asset_changes`;
  - have `asset_patch` callers pass the domain slug.
- [x] Tests in `tests/openmetadata/`:
  - example tests: shared domains, moves, removals, hand-made domain and data product;
  - PBT-03: convergence (a second plan is empty), hand-made entities never touched, deletes after moves, asset list equality;
  - generators per PBT-07.

### Step 4: Apply (`access.py`)
- [x] `current_catalog(om)`; apply the catalog changes as the trial found (domains, data products, moves, non-recursive deletes, refusal reported);
- [x] teams as access groups (BR-D10): role teams under Organization with no domain; no Department team; migration re-parents first, then deletes the managed Department teams without `recursive`;
- [x] `assign_assets` uses the domain slug and keeps each data product's asset list;
- [x] report the hand-made domains used and the conflicts.
- [x] Extend the fake OpenMetadata in `tests/openmetadata/test_runtime.py` and add tests for the run order, the moves, and that a second run makes no change.

### Step 5: Host entry point and scripts (FR-3, FR-5, BR-D7)
- [x] `scripts/operations/openmetadata-product-sync.py [--dry-run]`:
  - host URLs;
  - a 5-second reachability check, with a notice and exit 0 when OpenMetadata is down;
  - tokens read from the credential files, never printed;
  - runs `AccessSync` and prints the report.
- [x] `create-data-product.sh`: a final step `OpenMetadata: domain and data product`, which also runs under `--dry-run`.
- [x] `remove-data-product.sh`: the same step after `forget`, also under `--dry-run`.
- [x] Tests:
  - the script contract tests in `tests/operations/test_data_product_scripts.py`: step order and dry-run;
  - entry-point tests: OpenMetadata down gives the notice and exit 0; a failure gives a non-zero exit; no secret appears in the output.

### Step 6: Status
- [x] `scripts/operations/openmetadata-status.py`: list the data products per domain, and the domains that are hand-made or in conflict.

### Step 7: Product files (BR-D9)
- [x] `data-products/audit.yaml`: `domain: observability`.
- [x] `data-products/default.yaml`: `domain: Sales & Supply Chain`.

### Step 8: Docs and knowledge
- [x] Reference: the product file reference (the `domain` field), `docs/reference/openmetadata.md` (domains and data products, moves, hand-made domains), `docs/reference/scripts.md` (the new step), and the platform-admin journey.
- [x] `CHANGELOG.md` entry; in `docs/future-work.md`, mark the item done.
- [x] Canonical knowledge per the approved inventory: `openmetadata-catalog.md`, `lakehouse-product-access.md`, `application-design.md`.

### Step 9: Local verification
- [x] Run the OpenMetadata and product tests, and the host suite with the shim on PATH. Fix what fails, then hand over to Build and Test.

## Traceability
| Requirement or rule | Steps |
|---|---|
| FR-1, BR-D1 | 2, 7 |
| FR-2, BR-D2 to BR-D4 | 1, 3, 4 |
| FR-3, FR-5, BR-D7 | 5 |
| FR-4, BR-D8, NFR-1 | 3, 4 |
| FR-6, BR-D9 | 2, 7 |
| BR-D5, BR-D6 | 1, 3, 4 |
| NFR-2 | 5 |
| NFR-4 (PBT-02, 03, 07, 08, 09) | 2, 3 |
| NFR-5 | 6, 8 |
