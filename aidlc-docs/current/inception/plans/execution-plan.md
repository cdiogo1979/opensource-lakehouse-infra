# Execution Plan: 20261221-openmetadata-ai-agents

## Detailed Analysis Summary

### Transformation Scope
- **Transformation type**: a change inside existing components. The existing DAG gets a new sync task. There is no new service, container image, Compose file or account.
- **Primary changes**:
  - a pure model that builds the catalog entities from `librechat.yaml` and the product files:
    - the MCP connector's server list;
    - the AI application, the LLM service and its models;
    - owners and data sources;
    - change detection and soft-deletes;
  - a task `agents` in `platform-openmetadata_sync`:
    - it runs OpenMetadata's MCP connector, as the `metabase` task runs its connector;
    - it then puts the agent and its models with the sync bot;
    - it is skipped like `metabase` when the MCP servers aren't reachable.
- **Related components**:
  - the OpenMetadata runner package (`__main__.py`, `configs.py`, `workflows.py`);
  - the DAG: networks and mounts;
  - LibreChat's `librechat.yaml` (read only);
  - `openmetadata-status.py`;
  - docs.

### Change Impact Assessment
- **User-facing changes**: Yes.
  - OpenMetadata shows an MCP service with the two servers and their tools, the AI application "Lakehouse Data Agent", and an LLM service with two models.
  - `openmetadata-status` gets one more line.
- **Structural changes**: Minor. For the new task only, the ingestion container also joins the internal network `lakehouse-local_librechat`.
- **Data model changes**: Yes. OpenMetadata gets new entities: `mcpService`, `mcpServer`, `llmService`, `llmModel` and `aiApplication`. No platform data store changes.
- **API changes**: No platform API change. New OpenMetadata calls:
  - PUT on `/v1/services/mcpServices`, `/v1/services/llmServices`, `/v1/llmModels` and `/v1/aiApplications`;
  - PATCH and soft DELETE on the same.
- **NFR impact**: Small. A new network path from the ingestion container to the two MCP servers, with no credentials. The task stays within the existing container limit.

### Component Relationships
- **Primary component**: the OpenMetadata runner package, with two new modules:
  - `agents_model.py`, which is pure;
  - `agents.py`, which runs the connector, puts and patches entities, and soft-deletes.
- **Shared components**:
  - `librechat.yaml` is the source of the agent spec, its MCP servers and models. It is mounted read only, and only the sync reads it.
  - `data_products.py` provides the products with a `repo`, whose data products become the agent's data sources.
  - `access_model.PLATFORM_ADMIN_GROUP` and the Keycloak membership read give the owners.
- **Dependent components**:
  - the DAG: a task `agents` after `access` with `NONE_FAILED`, like `grants`, since the data products and admin users must exist first;
  - `openmetadata-status.py`.

| Component | Change type | Reason | Priority |
|---|---|---|---|
| `lakehouse_openmetadata/agents_model.py` (new) | Minor | `librechat.yaml` to connector config and entity bodies; owners, data sources; diff and deletes | Critical |
| `lakehouse_openmetadata/agents.py` (new), `configs.py`, `__main__.py` | Minor | MCP connector workflow, entity puts and patches, skip when unreachable | Critical |
| `infra/airflow/platform_dags/openmetadata_sync.py` | Minor | task `agents`, `librechat.yaml` mount, the LibreChat network for this task only | Critical |
| `scripts/operations/openmetadata-status.py` | Minor | agent catalog line | Optional |
| `infra/librechat/librechat.yaml`, `compose.librechat.yml` | None expected | read only; a change only if the trial shows a server refuses the ingestion container's Host | Conditional |

### Risk Assessment
- **Risk level**: Medium.
  - This is the platform's first use of the 2.1.1 AI entity types and the MCP connector. The trial in Code Generation step 1 has a gate and checks:
    - whether the connector can reach both servers;
    - whether an LLM service can exist without credentials;
    - whether data sources can point at data products;
    - whether several users can own these entities;
    - how to detect a skip.
  - Privacy: nothing about runs or conversations is read (FR-7). The MCP servers are read without a person's identity.
- **Rollback complexity**: Easy. Revert the code, then delete the new services, which deletes their servers and models, and the AI application.
- **Testing complexity**: Moderate.
  - Unit and property tests cover the model.
  - A fake OpenMetadata covers the puts, patches and deletes.
  - A live DAG run checks:
    - one run with LibreChat up;
    - one run with LibreChat down, which is a skip;
    - a second run that writes nothing;
    - a removed server or spec ends up soft-deleted.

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
- [x] Reverse Engineering (SKIPPED): canonical knowledge is current after the grants closure.
- [x] Requirements Analysis (COMPLETED, approved 2026-12-21)
- [x] User Stories (SKIPPED): the readers are the existing personas (platform admin, product owner, analyst), and FR-1 to FR-11 hold the acceptance criteria.
- [x] Execution Plan (IN PROGRESS)
- [ ] Application Design: SKIP. The task belongs to the existing OpenMetadata runner package, next to `metabase` and `grants`, so there is no new component boundary.
- [ ] Units Generation: SKIP. There is one unit, `openmetadata-ai-agents`.

### CONSTRUCTION PHASE
- [ ] Functional Design: EXECUTE. The business rules need a precise design:
  - names and FQNs of the services and entities;
  - the mapping from `librechat.yaml` to the application and models;
  - links between the application, servers, models and data products;
  - owners;
  - the change detection and the soft-delete rules;
  - skip and failure rules;
  - what is never copied.
  - This stage also does the PBT-01 property identification.
- [ ] NFR Requirements: SKIP. Hypothesis is already the PBT framework, and there are no new NFR targets.
- [ ] NFR Design: SKIP, because NFR Requirements is skipped.
- [ ] Infrastructure Design: SKIP. The only infrastructure change is one more network on one DAG task, following the existing `access` pattern, plus one read-only file mount.
- [ ] Code Generation: EXECUTE (always). Step 1 is a trial with a gate before the rest, covering the five open points of the requirements. LibreChat is started for the trial and stopped again afterwards.
- [ ] Build and Test: EXECUTE (always):
  - unit and property tests, and the host suite;
  - live DAG runs: with LibreChat up, with LibreChat down (skip), a second run with no writes, and a removed server or spec soft-deleted.

### DEPLOY PHASE
- [ ] Deploy: EXECUTE (always). A PR request, plus deploy instructions:
  1. Pull.
  2. Recreate the Airflow containers, because the DAG mounts change.
  3. Trigger a DAG run with LibreChat up.

## Canonical Knowledge Impact Inventory

| Canonical path | Action | Requirement and owning component | Reason |
|---|---|---|---|
| `knowledge/opensource-lakehouse-infra/functional-design/openmetadata-catalog.md` | UPDATE | FR-1 to FR-11; OpenMetadata runner package | New entity rows (MCP and LLM services, servers, models, AI application), a business rule for the agent catalog, the DAG task and network, status, testable properties |
| `knowledge/opensource-lakehouse-infra/functional-design/librechat-data-agent.md` | UPDATE | FR-1, FR-2, FR-8; LibreChat module | The MCP servers are also reached by the OpenMetadata ingestion task, without a person; the agent is cataloged |
| `knowledge/opensource-lakehouse-infra/application-design.md` | UPDATE | FR-1, FR-3; OpenMetadata and LibreChat module paragraphs | The catalog also covers the AI agent and its MCP servers |
| `knowledge/opensource-lakehouse-infra/functional-design/starrocks-sql-access.md` | RETAIN | NFR-1 | There are no new StarRocks users; tool listing needs no login |
| `knowledge/opensource-lakehouse-infra/functional-design/lakehouse-product-access.md` | RETAIN | FR-5 | The product files are only read for which products have a `repo` |
| other functional designs (Metabase, Jenkins, Airflow workflows, MV promotion, lineage capture, audit exports, workload Python) | RETAIN | none | Not affected |

No CREATE: the work belongs to existing components.

## Package Change Sequence
1. Trial (Code Generation step 1, gate).
2. `agents_model.py` (pure) and its tests.
3. `agents.py`, `configs.py` (MCP connector config) and the `__main__` task.
4. The DAG task, mounts and network, and `openmetadata-status.py`.
5. Docs and knowledge:
   - the OpenMetadata and LibreChat references;
   - the platform admin journey;
   - `docs/future-work.md`, to remove the row;
   - `CHANGELOG.md`.

## Estimated Timeline
- **Stages left**: 4 (Functional Design, Code Generation, Build and Test, Deploy).
- **Estimated duration**: about one working session, plus live runs.

## Success Criteria
- **Primary goal**: OpenMetadata shows, refreshed daily:
  - the Lakehouse Data Agent with its models;
  - its two MCP servers with their tools;
  - its data products;
  - its platform-admin owners;
  - nothing from people's conversations.
- **Quality gates**:
  - the trial gate;
  - unit and property tests pass, and the host suite has no new failures;
  - live: a skip when LibreChat is down, no writes on a second run, and soft-deletes after a removal.
- **Release handoff**: a PR request and deploy instructions.
