# Requirements: OpenMetadata Data Products (20261218-openmetadata-data-products)

## Intent Analysis
- **User request**: "the creation of the data product should also trigger the creation of the data product in openmetadata. The domain should be a parameter in the yaml file" (queued 2026-12-18; started with "create an intent to nr 2").
- **Request type**: Enhancement (product lifecycle scripts and the OpenMetadata access sync).
- **Scope**: Multiple components: product schema (`infra/products/data_products.py`, `template.yaml`), `create-data-product.sh`, `remove-data-product.sh`, the OpenMetadata access sync (`lakehouse_openmetadata/access*.py`), docs and tests.
- **Complexity**: Moderate. The logic is small, but it touches the shared domain and team model, and the OpenMetadata 2.1.1 data product API needs a short trial.
- **Depth**: Standard.

## Today
- Each product is its own OpenMetadata domain (name = product name, Source-aligned), created by the daily `access` task. A Department team `<product>` carries that domain, and the product's assets get it as their domain.
- No OpenMetadata data products exist.
- Access in OpenMetadata is decided by the `LakehouseProduct`, `LakehouseEnvironment` and `LakehouseAssetKind` tags, not by domains (trial T-7). Moving a product to another domain therefore changes no permission.

## Functional Requirements

### FR-1 Domain parameter in the product file
- FR-1.1 Product files gain an optional top-level `domain`. When absent, the domain is the product name, so `default.yaml` and `audit.yaml` keep their current domains with no edit.
- FR-1.2 `--init` writes `domain: {name}` with a comment saying several products may share a domain.
- FR-1.3 The value is a flat name (no subdomains). It is validated like the other names (pattern and length decided in functional design) and must not contain the `.` FQN separator.
- FR-1.4 The domain may change after the product is applied. It is not in the locked names.

### FR-2 Data product in OpenMetadata
- FR-2.1 Each product file is a managed OpenMetadata data product named after the product, with the product's description, in the product's domain.
- FR-2.2 Its domain is a managed OpenMetadata domain, created when missing. Several products may share it.
- FR-2.3 Its assets are everything the sync already assigns to the product: prod and uat tables, views and MVs, Metabase dashboards and charts, and Airflow pipelines. Each asset's domain is the product's domain.
- FR-2.4 Teams are separate from domains and data products (user, 2026-12-18): "a team works on some data products, but this relationship should be kept outside of the platform". The platform keeps `<product>-owner`, `-developer` and `-analyst` only as access groups: Group teams directly under Organization, with no domain. It no longer makes the Department team `<product>`. People may create real teams by hand and relate them to data products; the platform never touches those.
- FR-2.5 If the domain changes, the next apply or sync moves the data product, its assets and its teams to the new domain. The old managed domain is deleted once no product uses it.
- FR-2.6 Owners: the data product is owned by `<product>-owner`, like its assets.

### FR-3 Creation triggers it
- FR-3.1 After the other components, `create-data-product.sh` creates or updates the product's domain and data product in OpenMetadata, using the sync bot token from `.runtime/credentials`.
- FR-3.2 It assigns the assets that already exist, the same way as the sync.
- FR-3.3 If OpenMetadata is not running, the step is skipped with a notice. The product is still created, and the next sync, or `openmetadata-status --sync-now`, does the work.
- FR-3.4 `--dry-run` shows what would be created or changed in OpenMetadata and changes nothing.
- FR-3.5 A failure in the OpenMetadata step does not undo the other components. The script reports it and exits non-zero, and a rerun converges.

### FR-4 The daily sync keeps them converged
- FR-4.1 The `access` task creates, updates and deletes managed domains and data products to match the product files, then assigns assets (FR-2).
- FR-4.2 The sync and the create script use the same plan code, so both give the same result.

### FR-5 Removal
- FR-5.1 `remove-data-product.sh` deletes the product's managed data product in OpenMetadata. It also deletes the managed domain when no remaining product uses it. If OpenMetadata is not running, it skips with a notice and the next sync does it.
- FR-5.2 Only entities marked as platform-managed are changed or deleted. A domain or data product someone created by hand is never touched, even if the names match. A name conflict with an unmanaged entity is reported, not overwritten.

### FR-6 Migration of today's state
- FR-6.1 Existing managed per-product domains carry over unchanged when `domain` is absent (same name). Nothing is recreated, and assets keep their domain.
- FR-6.2 The audit product's domain is `observability` (`domain: observability` in `data-products/audit.yaml`; user, 2026-12-18). Its catalog entries move out of the domain `audit`, which is then deleted.
- FR-6.3 The default product's domain is `Sales & Supply Chain` (slug `sales-supply-chain`; user, 2026-12-18), since it holds the TPC-H model. Its catalog entries move out of the domain `default`, which is then deleted.

## Non-Functional Requirements
- NFR-1 Idempotency: rerunning create or the sync with no file change makes no OpenMetadata change.
- NFR-2 Secrets: the bot token is read from its 0600 file and never printed or passed as an argument.
- NFR-3 Optional module: product scripts must keep working with OpenMetadata absent or stopped.
- NFR-4 Tests: unit tests for schema parsing, defaulting and planning; property-based tests (Hypothesis, the existing framework) for the pure domain and data product plan; a live check on the running platform.
- NFR-5 Docs: the product file reference, the OpenMetadata reference, the scripts reference, the changelog, and canonical knowledge.

## Open Points (to settle by trial in construction)
- OP-1 OpenMetadata 2.1.1 data product API: create body (`domains` list), asset add and remove endpoints (`/v1/dataProducts/{name}/assets/add|remove`), and whether assets must already be in the data product's domain.
- OP-2 Changing a data product's domain in 2.1.1: patch it, or recreate it.
- OP-3 Whether deleting a domain deletes its data products (the sync uses `recursive=true` today), and the order needed when moving.

## Extension Configuration
- Security Baseline: No.
- Property-Based Testing: Partial (PBT-02, 03, 07, 08, 09 enforced).
- Resiliency Baseline: No.
