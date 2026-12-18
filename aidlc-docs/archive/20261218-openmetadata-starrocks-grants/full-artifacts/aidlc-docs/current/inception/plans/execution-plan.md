# Execution Plan: 20261218-openmetadata-starrocks-grants

## Detailed Analysis Summary

### Transformation Scope
- **Transformation type**: change within existing components. There is a new sync task in the existing DAG and a new StarRocks service user, but no new service, container image or Compose file.
- **Primary changes**:
  - a read-only StarRocks service user `srv-openmetadata-grants`;
  - a pure grants model (effective grants per object, origin, property value);
  - a task `grants` in `platform-openmetadata_sync` that writes the "Access grants" custom property on schemas and tables.
- **Related components**: the StarRocks service users (`starrocks_common.py`, `reconcile-starrocks-users.py`, `bootstrap-starrocks.py` for the role), credentials (`prepare-openmetadata.py`), the OpenMetadata runner package, the DAG, `openmetadata-status.py`, and docs.

### Change Impact Assessment
- **User-facing changes**: Yes. Schema and table pages show an "Access grants" property, and `openmetadata-status` shows its freshness and the count of `manual` rows.
- **Structural changes**: No. There is one more task module in the existing package and one more DAG task.
- **Data model changes**: Yes. OpenMetadata gains a custom property on `table` and `databaseSchema`. StarRocks gains one service user and role.
- **API changes**: No platform API change. New OpenMetadata calls:
  - `PUT /v1/metadata/types/{id}` to add the property;
  - patches of `/extension` on tables and schemas.
- **NFR impact**: Small. One more secret file and least privilege on the `sys` grant views (trial).

### Component Relationships
- **Primary component**: the OpenMetadata catalog's runner package, with new `grants_model.py` (pure) and `grants.py` (read StarRocks, ensure the property, patch).
- **Shared components**:
  - The StarRocks product-access matrix (`bootstrap-starrocks.py` / `data_products.py`) is reused to classify `product` grants. The grants model imports the desired grants; it does not copy them.
  - `starrocks_common.py` holds the service user names.
- **Dependent components**:
  - the DAG `platform-openmetadata_sync`: a new task after `access`, with the secret mount and networks as for the metadata tasks;
  - `openmetadata-status.py`.

| Component | Change type | Reason | Priority |
|---|---|---|---|
| `starrocks_common.py`, `reconcile-starrocks-users.py`, `bootstrap-starrocks.py` | Minor | service user `srv-openmetadata-grants` and its role with `SELECT` on the `sys` grant views | Critical |
| `prepare-openmetadata.py` | Minor | password file `starrocks-openmetadata-grants-password` (0600, generated once) | Critical |
| `lakehouse_openmetadata/grants_model.py` (new) | Minor | parse grant rows, effective grants per object, origin, property rows | Critical |
| `lakehouse_openmetadata/grants.py` (new), `__main__.py` | Minor | read grants per environment, ensure the custom property, patch changed objects | Critical |
| `infra/airflow/platform_dags/openmetadata_sync.py` | Minor | task `grants`, its secret and networks | Critical |
| `scripts/operations/openmetadata-status.py` | Minor | grants freshness and `manual` count | Optional |

### Risk Assessment
- **Risk level**: Medium.
  - Least-privilege reads of the `sys` views may not work on 4.1.7, or may omit external-catalog grants. Code Generation step 1 is a trial with a gate.
  - The property leaks no data values, only names of roles and users, which everyone may already read as metadata (FR-8).
- **Rollback complexity**: Easy. Revert the code. Then drop the service user and role, and remove the property type or leave it empty.
- **Testing complexity**: Moderate. There are unit and property tests for the model, a fake OpenMetadata for the patches, and a live run that includes a hand-made grant.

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
- [x] Reverse Engineering (SKIPPED): canonical knowledge is current after the data products closure.
- [x] Requirements Analysis (COMPLETED, approved 2026-12-18)
- [x] User Stories (SKIPPED): the readers are the existing personas (owner, analyst, admin) and the acceptance is in FR-1 to FR-9.
- [x] Execution Plan (IN PROGRESS)
- [ ] Application Design: SKIP. The task belongs to the existing OpenMetadata runner package, and the service user to the existing StarRocks user reconciler. There is no new component boundary.
- [ ] Units Generation: SKIP. One unit, `openmetadata-starrocks-grants`.

### CONSTRUCTION PHASE
- [ ] Functional Design: EXECUTE. The business rules need a precise design:
  - the grant row model;
  - effective-grant resolution by scope and object kind;
  - origin classification against the product matrix;
  - group and team mapping;
  - the property shape and the change detection;
  - the failure rules.
  - This stage also does the PBT-01 property identification.
- [ ] NFR Requirements: SKIP. Hypothesis is already the PBT framework, and there are no new NFR targets.
- [ ] NFR Design: SKIP, because NFR Requirements is skipped.
- [ ] Infrastructure Design: SKIP. The new service user and secret follow the existing pattern for `srv-openmetadata-lineage`, and the DAG task reuses the ingestion network.
- [ ] Code Generation: EXECUTE (always). Step 1 is a trial with a gate before the rest:
  - `sys` grant views as a least-privilege user on 4.1.7, including external-catalog grants;
  - a `table-cp` property on `table` and `databaseSchema` in 2.1.1;
  - `EditCustomFields` for owners and editors.
- [ ] Build and Test: EXECUTE (always):
  - unit and property tests and the host suite;
  - a live DAG run: the property on schemas and tables in prod and uat, a hand-made grant shown as `manual` and gone after it is revoked, and a second run with no writes.

### DEPLOY PHASE
- [ ] Deploy: EXECUTE (always). A PR request, plus deploy instructions: pull, then start-openmetadata or prepare for the new secret, then the reconciler for the service user, then a DAG run.

## Canonical Knowledge Impact Inventory

| Canonical path | Action | Requirement and owning component | Reason |
|---|---|---|---|
| `knowledge/opensource-lakehouse-infra/functional-design/openmetadata-catalog.md` | UPDATE | FR-2 to FR-9; OpenMetadata runner package | New entity row (the "Access grants" property), a business rule for grants, the DAG task, status, and testable properties |
| `knowledge/opensource-lakehouse-infra/functional-design/starrocks-sql-access.md` | UPDATE | FR-1, NFR-1; StarRocks users and roles | New service user `srv-openmetadata-grants` and its role |
| `knowledge/opensource-lakehouse-infra/application-design.md` | UPDATE | FR-6; OpenMetadata module paragraph | The daily sync also publishes live grants |
| `knowledge/opensource-lakehouse-infra/functional-design/lakehouse-product-access.md` | UPDATE | FR-4, FR-5 | The catalog shows the actual grants next to the product file's intended access |
| `knowledge/opensource-lakehouse-infra/functional-design/airflow-workflows.md` | RETAIN | none | The platform DAG is described in the OpenMetadata design |
| other functional designs (Metabase, LibreChat, Jenkins, MV promotion, lineage capture, audit exports, workload Python) | RETAIN | none | Not affected |

No CREATE: the work belongs to existing components.

## Package Change Sequence
1. StarRocks service user and role, and the password file.
2. `grants_model.py` (pure), then `grants.py` and the `__main__` task.
3. DAG task and `openmetadata-status.py`.
4. Docs (OpenMetadata reference, owner and admin journeys, StarRocks reference), `CHANGELOG.md`, `docs/future-work.md` (mark the item done), and knowledge.

## Estimated Timeline
- **Stages left**: 4 (Functional Design, Code Generation, Build and Test, Deploy).
- **Estimated duration**: about one working session, plus live runs.

## Success Criteria
- **Primary goal**: every product schema, table, view and MV in prod and uat shows its live StarRocks grants, with scope and origin, refreshed daily.
- **Quality gates**:
  - the trial gate;
  - unit and property tests pass, and the host suite has no new failures;
  - live: a hand-made grant appears as `manual`, and a second run writes nothing;
  - the service user can read grants only.
- **Release handoff**: a PR request and deploy instructions.
