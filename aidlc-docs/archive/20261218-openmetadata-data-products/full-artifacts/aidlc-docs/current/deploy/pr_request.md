# Data products in OpenMetadata, grouped by business domain

## Problem
A data product created with `create-data-product.sh` reached Keycloak, RustFS, Polaris, StarRocks, Jenkins and Airflow, but in OpenMetadata it was only a domain named after the product, with a Department team. The catalog had no data products, products could not share a business domain, and teams mixed "who has access" with "who works on what".

## Solution
- Product files get an optional `domain` field: a display name such as `Sales & Supply Chain`, from which the OpenMetadata name is derived (`sales-supply-chain`). Several products may share a domain; they must write it the same way. Without the field the domain is the product name.
- Each product is an OpenMetadata data product in its domain, owned by `<product>-owner`, holding the product's tables, views and pipelines. Domains are owned by the platform admins and their description lists their data products.
- `create-data-product.sh` and `remove-data-product.sh` update the catalog as their last step through the new `scripts/operations/openmetadata-product-sync.py`; if OpenMetadata is not running they say so and still succeed. The daily `access` task keeps everything converged.
- Changing `domain` moves the data product and its assets; a domain is deleted once no data product is left in it (OpenMetadata deletes a domain's data products with it, so the order matters). Hand-made domains and data products are used or reported, never changed.
- Teams are access groups only (`<product>-owner`, `-developer`, `-analyst` under Organization, no domain); the Department teams are removed. Which team works on which products stays outside the platform.
- `audit` goes into `observability`, `default` (TPC-H) into `Sales & Supply Chain`.

## Main changes
- `infra/products/data_products.py`, `template.yaml`: `domain` field, `domain_slug`, check for one domain spelled two ways.
- `infra/openmetadata/lakehouse_openmetadata/access_model.py`, `access.py`: desired catalog, ordered planner, apply and guarded deletes, asset lists, access groups, dry run.
- `scripts/operations/openmetadata-product-sync.py` (new); `create-data-product.sh`, `remove-data-product.sh` (last step); `openmetadata-status.py` (data products per domain).
- `data-products/audit.yaml`, `default.yaml`: their domains.
- Tests: `tests/products/test_product_domain.py`, `tests/openmetadata/test_catalog_model.py`, `test_access_sync.py`, `tests/operations/test_openmetadata_product_sync.py` (new); updated access model, strategies and script tests.
- Docs: `docs/reference/data-products.md`, `openmetadata.md`, `scripts.md`, `docs/components.md`, `README.md`, platform-admin journey, `docs/future-work.md`, `CHANGELOG.md`; canonical knowledge under `aidlc-docs/knowledge/`.

## Verification
- Unit tests: 1302 passed, 7 skipped (the JupyterHub token broker module was left out: `jupyterhub` is not installed in the host venv; pre-existing).
- Live, against OpenMetadata 2.1.1 from the branch's worktree: migration of `audit` and `default` (152 assets placed), a quiet second run, a probe product added to a shared domain, moved, respelled and removed, and the OpenMetadata-down notice. Two 2.1.1 behaviours found there are handled and tested: PUT keeps an existing description (now patched), and display name changes on domains and data products are ignored (now a note).
- Not run: the product scripts end to end with a real new product (they would create Keycloak groups, buckets, namespaces and jobs); their OpenMetadata step is covered by script tests and the dry run. The DAG's `access` task with the new code runs after the merge (see deployment).

## Deployment
Ordered steps are in `deploy_instructions.md`: pull the merged code into the main checkout, restart the three containers that mount `infra/products/data_products.py` as a single file (Airflow scheduler and API server, Polaris group reconciler), then run the sync once (or let the daily DAG do it). No image, secret or Compose change.

## Risks and limitations
- Until the merge is pulled into the main checkout, the daily DAG runs the old code: it recreates the domains `audit` and `default` and the Department teams, and some of its asset writes are refused. The first sync with the new code removes them.
- A domain keeps the display name it was created with (OpenMetadata 2.1.1); a respelling of the same name is reported, not applied.
- The first sync after a migration takes a few minutes (one patch per asset); later runs take seconds.

## Change log
Added under Unreleased:
- **Data products in the catalog**: each product is an OpenMetadata data product, in the domain named by a new optional `domain` field of its product file (...). A domain keeps the display name it was created with: OpenMetadata 2.1.1 ignores later respellings, which the sync reports as a note.

Changed:
- **OpenMetadata teams are access groups only**: `<product>-owner`, `-developer` and `-analyst` sit under Organization with no domain, and the per-product Department teams are gone.

Upgrade:
- Restart the Airflow scheduler and API server, the Polaris group reconciler and JupyterHub (if running) after updating a running platform, so they read the new `infra/products/data_products.py` (a single-file mount keeps the old copy).
- The first OpenMetadata sync after the upgrade moves `default` and `audit` into their new domains, deletes the domains `default` and `audit`, and replaces the Department teams; nothing to do by hand.

`docs/future-work.md`: the item "OpenMetadata data products" is removed (delivered).

## Follow-up PRs (merged and deployed 2026-12-18)
- #28: read-all role for every signed-in person; audit domain "Platform Observability".
- #29: one glossary per domain owned by the product owners; schemas in domains and data products; table read with sample rows and profiles denied outside the value roles; value roles named per grant kind.
