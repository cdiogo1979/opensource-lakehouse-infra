# Intent Summary: OpenMetadata data products

## Intent
OpenMetadata data products (`20261218-openmetadata-data-products`)

## Objective
Each data product becomes an OpenMetadata data product inside a domain named by a new optional `domain` field in the product YAML; teams become access groups only; every signed-in person reads all metadata, with data values (sample rows, profiles) only through the value roles; one glossary per domain owned by its product owners.

## Date
2026-12-18

## Scope
Included: optional `domain` in product files (validated, default the product name) and `domain_slug`; managed domains, data products (assets: schemas, tables, views, MVs, dashboards, charts, pipelines) and glossaries planned purely (`plan_catalog`, `plan_glossaries`) and applied by the access sync, also run by the create and remove product scripts (`openmetadata-product-sync.py`, `--dry-run`, `--exclude`); access groups under Organization (Department teams migrated away); roles `lakehouse-read-all`, `lakehouse-table-read` (ViewAll plus a value deny rule), `lakehouse-glossary-owner`; value roles named per grant kind; audit domain Platform Observability; docs (reference, the product owner journey's governance section), CHANGELOG, tests. Excluded: glossary creation by owners (admins only), terms as code, the LibreChat agent and MCP servers in the catalog and live StarRocks grants (next intents).

## Units / workstreams
openmetadata-data-products

## Major requirements
- Optional `domain` per product file; one domain per distinct domain, one data product per product holding exactly its assets.
- Teams are access groups only (no domain, parent Organization).
- Everyone reads all metadata; sample rows and profiles only through `<product>-values-<env>` roles.
- Product owners manage their domain's glossary and its terms.
- Product scripts apply the catalog at once when OpenMetadata runs; nothing hand-made is changed or deleted.

## Architecture and design decisions
- Pure planners (`desired_catalog`, `plan_catalog`, `plan_glossaries`) with changes, notes and conflicts; `access.py` applies in a fixed order derived from 2.1.1 trials (assets join a data product only in its domain; a domain delete removes its data products).
- Database schemas, not databases, are assigned to domains and data products (databases are shared StarRocks catalogs).
- Table read: `ViewAll` for everyone (the schema table list needs `certification`, mapped to ViewAll) plus a deny rule on sample rows and profiles mirroring the value roles, bots excepted (BR-D13).
- Glossary per domain owned by users of the `<product>-owner` groups (2.1.1 allows one owning team); `Create` on the glossary for the UI's Add term (BR-D11).

## Implementation decisions
- Descriptions patched after PUT (2.1.1 keeps a non-empty one); displayName changes reported as `display` notes (ignored by 2.1.1).
- Organization default roles added, others kept; role shape comparison includes rule effect.
- Value role names gain `-tables` or `-mvs` when a grant covers one kind only.

## Deviations
- Read-all, Platform Observability, glossaries, schemas and table read were added after the first deploy (PRs #28, #29) from user findings in the UI.
- R-2: the first live table-read rule briefly exposed audit prod raw-table values to the audit analyst role through a shared role name; removed within about 2 minutes, no access found in the logs, fixed with per-kind names and a regression test.

## Verification
construction/build-and-test/build-and-test-summary.md: pytest 1314 passed, 7 skipped, 0 failed. Live trials and checks in construction/openmetadata-data-products/trial-results.md (B-1..B-4, G-1..G-3, R-1, R-2); after the deploy of main b69c5af the dry run is quiet and analyst, owner and developer value access matches the product files.

## Canonical documents updated
- aidlc-docs/knowledge/opensource-lakehouse-infra/application-design.md
- aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/openmetadata-catalog.md
- aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/lakehouse-product-access.md

## Superseded decisions
- Department teams per product with a domain (20261217-openmetadata) replaced by access groups under Organization.
- Database assignment to domains replaced by schema assignment.
- Narrowed default view rules alone replaced by read-all and table-read roles.

## Archived artifacts
- aidlc-docs/archive/20261218-openmetadata-data-products/full-artifacts/aidlc-docs/current/construction/build-and-test/build-and-test-summary.md
- aidlc-docs/archive/20261218-openmetadata-data-products/full-artifacts/aidlc-docs/current/construction/build-and-test/build-instructions.md
- aidlc-docs/archive/20261218-openmetadata-data-products/full-artifacts/aidlc-docs/current/construction/build-and-test/integration-test-instructions.md
- aidlc-docs/archive/20261218-openmetadata-data-products/full-artifacts/aidlc-docs/current/construction/build-and-test/unit-test-instructions.md
- aidlc-docs/archive/20261218-openmetadata-data-products/full-artifacts/aidlc-docs/current/construction/openmetadata-data-products/functional-design/business-logic-model.md
- aidlc-docs/archive/20261218-openmetadata-data-products/full-artifacts/aidlc-docs/current/construction/openmetadata-data-products/functional-design/business-rules.md
- aidlc-docs/archive/20261218-openmetadata-data-products/full-artifacts/aidlc-docs/current/construction/openmetadata-data-products/functional-design/domain-entities.md
- aidlc-docs/archive/20261218-openmetadata-data-products/full-artifacts/aidlc-docs/current/construction/openmetadata-data-products/trial-results.md
- aidlc-docs/archive/20261218-openmetadata-data-products/full-artifacts/aidlc-docs/current/construction/plans/openmetadata-data-products-code-generation-plan.md
- aidlc-docs/archive/20261218-openmetadata-data-products/full-artifacts/aidlc-docs/current/construction/plans/openmetadata-data-products-functional-design-plan.md
- aidlc-docs/archive/20261218-openmetadata-data-products/full-artifacts/aidlc-docs/current/construction/plans/openmetadata-data-products-glossary-questions.md
- aidlc-docs/archive/20261218-openmetadata-data-products/full-artifacts/aidlc-docs/current/deploy/deploy_instructions.md
- aidlc-docs/archive/20261218-openmetadata-data-products/full-artifacts/aidlc-docs/current/deploy/pr_request.md
- aidlc-docs/archive/20261218-openmetadata-data-products/full-artifacts/aidlc-docs/current/inception/plans/execution-plan.md
- aidlc-docs/archive/20261218-openmetadata-data-products/full-artifacts/aidlc-docs/current/inception/requirements/requirement-verification-questions.md
- aidlc-docs/archive/20261218-openmetadata-data-products/full-artifacts/aidlc-docs/current/inception/requirements/requirements.md
- aidlc-docs/archive/20261218-openmetadata-data-products/full-artifacts/data-products/audit.yaml
- aidlc-docs/archive/20261218-openmetadata-data-products/full-artifacts/infra/products/data_products.py
- aidlc-docs/archive/20261218-openmetadata-data-products/full-artifacts/infra/openmetadata
- aidlc-docs/archive/20261218-openmetadata-data-products/full-artifacts/scripts/operations/openmetadata-product-sync.py
- aidlc-docs/archive/20261218-openmetadata-data-products/full-artifacts/scripts/operations/create-data-product.sh
- aidlc-docs/archive/20261218-openmetadata-data-products/full-artifacts/scripts/operations/remove-data-product.sh
- aidlc-docs/archive/20261218-openmetadata-data-products/full-artifacts/docs/reference/openmetadata.md
- aidlc-docs/archive/20261218-openmetadata-data-products/full-artifacts/docs/reference/data-products.md
- aidlc-docs/archive/20261218-openmetadata-data-products/full-artifacts/docs/future-work.md
- aidlc-docs/archive/20261218-openmetadata-data-products/full-artifacts/CHANGELOG.md
- aidlc-docs/archive/20261218-openmetadata-data-products/full-artifacts/tests/openmetadata
- aidlc-docs/archive/20261218-openmetadata-data-products/full-artifacts/docs/journeys/data-product-owner.md

## Archive
- Full artifacts and audit snapshot: `aidlc-docs/archive/20261218-openmetadata-data-products/full-artifacts/`
