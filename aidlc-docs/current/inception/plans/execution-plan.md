# Execution Plan: 20261218-openmetadata-data-products

## Detailed Analysis Summary

### Transformation Scope
- **Transformation type**: change within existing components (no new service, container or Compose file).
- **Primary changes**:
  - a `domain` field in product files;
  - managed OpenMetadata domains and data products, planned by the access sync and applied by both the sync and the product scripts.
- **Related components**: product schema and CLI (`infra/products/`), `create-data-product.sh`, `remove-data-product.sh`, OpenMetadata access sync (`infra/openmetadata/lakehouse_openmetadata/`), and the docs.

### Change Impact Assessment
- **User-facing changes**: Yes. There is a new optional product-file field and a new script step with its notice. The catalog shows data products, and domains can be shared.
- **Structural changes**: No. The OpenMetadata package gains a host entry point that the product scripts call. It is the same code the DAG runs.
- **Data model changes**: Yes. The product file schema gains `domain`. OpenMetadata gains managed data products. Domain names no longer always equal product names.
- **API changes**: No platform API changes. New OpenMetadata endpoints are used: `/v1/dataProducts` and its asset add and remove endpoints.
- **NFR impact**: Small. The bot token is read from its file, and the product scripts must not depend on the optional module.

### Component Relationships
- **Primary component**: OpenMetadata access sync. It holds the domain and data product plan in `access_model.py` and applies it in `access.py`.
- **Shared component**: `infra/products/data_products.py`. Every consumer reads the product file through it: Keycloak, Polaris, StarRocks, RustFS, Jenkins, Airflow, Metabase and OpenMetadata.
- **Dependent components**:
  - `create-data-product.sh` and `remove-data-product.sh`, which gain a new final step;
  - the DAG `platform-openmetadata_sync` task `access`, whose behavior changes but whose wiring does not.
- **Supporting**: `openmetadata-status.py` shows data products, plus the docs.

| Component | Change type | Reason | Priority |
|---|---|---|---|
| `data_products.py`, `template.yaml` | Minor | `domain` field, default and validation | Critical |
| `access_model.py` | Minor | domain is no longer the product name; data product plan | Critical |
| `access.py` | Minor | apply domains and data products, attach assets, move and delete | Critical |
| new host entry point in the OpenMetadata package | Minor | one product's apply and remove, skip when the module is down | Critical |
| `create-data-product.sh`, `remove-data-product.sh` | Minor | new final step | Important |
| `openmetadata-status.py` | Minor | list data products and their domains | Optional |

### Risk Assessment
- **Risk level**: Medium. A domain move or delete with `recursive=true` could remove data products or assets. Trial step T-1 settles the 2.1.1 behavior before code.
- **Rollback complexity**: Easy. Revert the code. Managed data products can be deleted, and the sync recreates per-product domains.
- **Testing complexity**: Moderate. There are unit and property tests for the plan, and a live run creates, moves and removes a test product.

## Workflow Visualization

```mermaid
flowchart TD
    Start(["User Request"])

    subgraph INCEPTION["INCEPTION PHASE"]
        WD["Workspace Detection<br/><b>COMPLETED</b>"]
        RE["Reverse Engineering<br/><b>SKIP</b>"]
        RA["Requirements Analysis<br/><b>COMPLETED</b>"]
        US["User Stories<br/><b>SKIP</b>"]
        WP["Workflow Planning<br/><b>IN PROGRESS</b>"]
        AD["Application Design<br/><b>SKIP</b>"]
        UG["Units Generation<br/><b>SKIP</b>"]
    end

    subgraph CONSTRUCTION["CONSTRUCTION PHASE"]
        FD["Functional Design<br/><b>EXECUTE</b>"]
        NFRA["NFR Requirements<br/><b>SKIP</b>"]
        NFRD["NFR Design<br/><b>SKIP</b>"]
        ID["Infrastructure Design<br/><b>SKIP</b>"]
        CG["Code Generation<br/><b>EXECUTE</b>"]
        BT["Build and Test<br/><b>EXECUTE</b>"]
    end

    subgraph DEPLOY["DEPLOY PHASE"]
        Deploy["Deploy<br/><b>PREPARE HANDOFF</b>"]
    end

    Start --> WD
    WD --> RA
    RA --> WP
    WP --> FD
    FD --> CG
    CG --> BT
    BT --> Deploy
    Deploy --> End(["Complete"])

    style WD fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style RA fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style WP fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style CG fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style BT fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style Deploy fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style FD fill:#FFA726,stroke:#E65100,stroke-width:3px,stroke-dasharray: 5 5,color:#000
    style RE fill:#BDBDBD,stroke:#424242,stroke-width:2px,stroke-dasharray: 5 5,color:#000
    style US fill:#BDBDBD,stroke:#424242,stroke-width:2px,stroke-dasharray: 5 5,color:#000
    style AD fill:#BDBDBD,stroke:#424242,stroke-width:2px,stroke-dasharray: 5 5,color:#000
    style UG fill:#BDBDBD,stroke:#424242,stroke-width:2px,stroke-dasharray: 5 5,color:#000
    style NFRA fill:#BDBDBD,stroke:#424242,stroke-width:2px,stroke-dasharray: 5 5,color:#000
    style NFRD fill:#BDBDBD,stroke:#424242,stroke-width:2px,stroke-dasharray: 5 5,color:#000
    style ID fill:#BDBDBD,stroke:#424242,stroke-width:2px,stroke-dasharray: 5 5,color:#000
    style Start fill:#CE93D8,stroke:#6A1B9A,stroke-width:3px,color:#000
    style End fill:#CE93D8,stroke:#6A1B9A,stroke-width:3px,color:#000
    linkStyle default stroke:#333,stroke-width:2px
```

Text alternative:
- Run: Workspace Detection (done), Requirements Analysis (done), Workflow Planning, Functional Design, Code Generation, Build and Test, Deploy handoff.
- Skip: Reverse Engineering, User Stories, Application Design, Units Generation, NFR Requirements, NFR Design, Infrastructure Design.

## Phases to Execute

### INCEPTION PHASE
- [x] Workspace Detection (COMPLETED)
- [x] Reverse Engineering (SKIPPED): canonical knowledge is current after the openmetadata closure.
- [x] Requirements Analysis (COMPLETED, approved 2026-12-18)
- [x] User Stories (SKIPPED): a single operator persona (platform admin) whose journeys are already documented, so acceptance criteria live in the requirements.
- [x] Execution Plan (IN PROGRESS)
- [ ] Application Design: SKIP. The work stays within the existing boundaries:
  - the planning logic belongs to the access sync (`access_model.py`);
  - the application of changes belongs to `access.py`;
  - the product scripts only call a host entry point of that package.
  - No new component or service.
- [ ] Units Generation: SKIP. One unit, `openmetadata-data-products`.

### CONSTRUCTION PHASE
- [ ] Functional Design: EXECUTE. The following business rules need a precise design:
  - domain validation and default;
  - the desired domains, data products and teams per product;
  - the order of changes when a product moves domain or is removed (OP-2, OP-3);
  - the managed-only safety rules;
  - the script's skip and error behavior.
  - This stage also does the PBT-01 property identification.
- [ ] NFR Requirements: SKIP. Hypothesis is already the PBT framework (PBT-09 is met by the existing stack), and there are no new NFR targets.
- [ ] NFR Design: SKIP, because NFR Requirements is skipped.
- [ ] Infrastructure Design: SKIP. No Compose, container, network or credential change: the host already has the sync bot token and the OpenMetadata port on 127.0.0.1.
- [ ] Code Generation: EXECUTE (always). Step 1 is a trial against OpenMetadata 2.1.1 on the running platform (OP-1 to OP-3), with a gate before the rest.
- [ ] Build and Test: EXECUTE (always):
  - unit and property tests and the host suite;
  - a live run on a throwaway product: create with a shared domain, change the domain, remove;
  - the daily sync converging with no change.

### DEPLOY PHASE
- [ ] Deploy: EXECUTE (always). Prepare `pr_request.md`. Write `deploy_instructions.md` only if redeploy steps are needed (likely just a pull; the DAG mounts the checkout).

## Canonical Knowledge Impact Inventory

| Canonical path | Action | Requirement and owning component | Reason |
|---|---|---|---|
| `knowledge/opensource-lakehouse-infra/functional-design/openmetadata-catalog.md` | UPDATE | FR-2, FR-4, FR-5, FR-6; access sync | Domain entities, BR-3 (domains and teams) and BR-5 (asset assignment) change: domain from the product file, data products, moves and removal |
| `knowledge/opensource-lakehouse-infra/functional-design/lakehouse-product-access.md` | UPDATE | FR-1, FR-3, FR-5; product files and operator commands | Data products and provisioning and removal sections gain the `domain` field and the OpenMetadata step |
| `knowledge/opensource-lakehouse-infra/application-design.md` | UPDATE | FR-3; component interactions | The product scripts now call the OpenMetadata package (optional, skip when down) |
| `knowledge/opensource-lakehouse-infra/functional-design/metabase-bi.md` | RETAIN | none | Dashboards still map to products by collection; no change |
| `knowledge/opensource-lakehouse-infra/functional-design/airflow-workflows.md` | RETAIN | none | DAG ids and bundles unchanged; pipeline-to-product mapping is in the OpenMetadata design |
| `knowledge/opensource-lakehouse-infra/functional-design/starrocks-sql-access.md` | RETAIN | none | No grant change |
| `knowledge/opensource-lakehouse-infra/functional-design/jenkins-ci-access.md` | RETAIN | none | No change |
| other functional designs (`librechat-data-agent.md`, `materialized-view-promotion.md`, `spark-lineage-capture.md`, audit exports, `workload-python-environment.md`) | RETAIN | none | Not affected |

No CREATE: the work belongs to existing components.

## Package Change Sequence
1. Product schema (`data_products.py`, `template.yaml`): every consumer reads `domain` through it.
2. OpenMetadata plan (`access_model.py`), then apply (`access.py`), then the host entry point.
3. Product scripts (`create-data-product.sh`, `remove-data-product.sh`) and `openmetadata-status.py`.
4. Docs (`docs/reference/` product file, OpenMetadata, scripts), `CHANGELOG.md`, `docs/future-work.md` (mark item done), and knowledge.

## Estimated Timeline
- **Stages left**: 4 (Functional Design, Code Generation, Build and Test, Deploy).
- **Estimated duration**: about one working session, plus live runs.

## Success Criteria
- **Primary goal**: creating a product creates its OpenMetadata data product in the domain named in its file, and the catalog stays converged.
- **Key deliverables**:
  - the `domain` field;
  - data products with assets;
  - the create, remove and sync behavior;
  - tests and docs.
- **Quality gates**:
  - the trial gate before coding;
  - unit and property tests pass, and the host suite has no new failures;
  - the live create, move and remove checks pass;
  - a second sync makes no changes;
  - with OpenMetadata stopped, create still succeeds with a notice.
- **Integration testing**: the product scripts and the daily sync together on the running platform.
- **Release handoff**: a PR request; deploy instructions only if needed.
