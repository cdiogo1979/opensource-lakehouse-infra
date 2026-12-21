# Execution Plan: 20261221-openmetadata-glossary-stewardship

## Detailed Analysis Summary

### Transformation Scope
- **Transformation type**: a new component and a new agent in the optional LibreChat module, plus setup in the existing OpenMetadata component. No change to data products, storage, Spark or StarRocks.
- **Primary changes**:
  - **OpenMetadata setup** (existing component): relation types with inverses (`identifies`, `measureOf`, `replacedBy`), custom properties on glossary terms (type, aggregation, formula, allowed values), the core marker (a label, GR-2), a column status classification (`NotRelevant`, `Obsolete`) and the table layer marker (GR-9). Applied by the bootstrap and the access sync, idempotently (FR-14, FR-13). Updated after the probes (2026-12-21).
  - **glossary-mcp** (new component): a read-only MCP server with the platform rules as deterministic tools (validate, entity check, profile comparison, propagation candidates, change sets of OpenMetadata MCP calls including description refresh and uat copy, verification, score, queue), reading OpenMetadata's API as the person signed in; certification by an admin command (Application Design, 2026-12-21) (FR-2 to FR-12, FR-16, NFR-1 to NFR-3).
  - **Glossary Steward agent** (LibreChat module): four skill files assembled into the agent's instructions at deploy, a LibreChat agent spec next to the data agent, and MCP entries for OpenMetadata's MCP server and glossary-mcp with OAuth through Keycloak (FR-1, FR-2, FR-16, C1, C3).
- **Related components**: Keycloak realm (an OAuth client for the new MCP sign-in, if the probes need one), Compose module `compose.librechat.yml` (new container, networks to OpenMetadata), docs.

### Change Impact Assessment
- **User-facing changes**: Yes. Product owners get a Glossary Steward agent in LibreChat; OpenMetadata shows term properties, column status tags and certification on tables.
- **Structural changes**: Yes. A new container (glossary-mcp) in the LibreChat module; the module reaches OpenMetadata's API and MCP endpoint for the first time.
- **Data model changes**: Yes, in OpenMetadata only: glossary term custom properties, a classification, certification values, term owners. No platform data store changes.
- **API changes**: A new MCP server (glossary-mcp) with the tools of FR-16 and the requirements' tool table. OpenMetadata calls: types (custom properties), classifications and tags, glossary terms, tables (PATCH of column tags and descriptions, certification), lineage, profiles and sample data.
- **NFR impact**: Moderate. Per-person OAuth tokens held by LibreChat and passed to two MCP servers (NFR-3); deterministic rules (NFR-1); re-runnable writes (NFR-2).

### Component Relationships
- **Primary component**: glossary-mcp (new, `infra/glossary-mcp/`).
- **Infrastructure components**: `compose.librechat.yml` (container, networks), Keycloak realm (OAuth client, if needed), `infra/librechat/librechat.yaml` (agent spec, MCP servers).
- **Shared components**: OpenMetadata (its API and its MCP server), the product files and Keycloak groups (owner groups for core terms), the access model (`<product>-owner`, `<product>-values-<env>`).
- **Dependent components**: the Glossary Steward agent (calls both MCP servers); the admin command `glossary-certify` (C5), later run by the sync DAG and the developer's model agent (reads the mappings).
- **Supporting components**: `openmetadata-status.py` / `lakehouse.sh` (status of the new container), docs.

| Component | Change type | Reason | Priority |
|---|---|---|---|
| `infra/openmetadata/` bootstrap and access sync | Minor | Relation types, term custom properties, core marker, status classification, layer marker (after the probes) | Critical |
| `infra/glossary-mcp/` (new) | Major (new) | Read-only rules, scores and change sets (OpenMetadata MCP calls to run); OAuth as the person; plus the admin command `glossary-certify` (Application Design) | Critical |
| `infra/librechat/librechat.yaml`, skill files (new), assembly at deploy | Minor | Glossary Steward agent, MCP entries, OAuth | Critical |
| `compose.librechat.yml` | Minor | glossary-mcp container; network to OpenMetadata | Critical |
| Keycloak realm (`infra/keycloak/`) | Conditional | OAuth client for the MCP sign-in, if the probes show one is needed | Conditional |
| `scripts/lakehouse.sh`, status scripts | Minor | Start, status of the new container | Optional |

### Risk Assessment
- **Risk level**: High before the probes, Medium after. Two open points decide the architecture: whether OpenMetadata 2.1.1 ships an MCP server with the needed tools (T-1) and whether LibreChat can sign a person in to OpenMetadata with OAuth (T-2). Both are settled by probes before Application Design, with a gate; a failure goes back to the owner of the decision (requirements, Open points).
- **Rollback complexity**: Moderate. Code and Compose revert easily; OpenMetadata changes are data: the classification, certification values, term owners and test terms can be removed, and custom properties are removable through the type API (to confirm in T-3).
- **Testing complexity**: Complex. Unit and property tests for the rules, score, change sets and uat copy; a fake OpenMetadata for writes; live runs with LibreChat and OpenMetadata on tpch for the acceptance in the requirements.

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
        PR["Probes T-1 to T-7<br/><b>EXECUTE</b>"]
        AD["Application Design<br/><b>EXECUTE</b>"]
        UG["Units Generation<br/><b>EXECUTE</b>"]
    end

    subgraph CONSTRUCTION["CONSTRUCTION PHASE"]
        FD["Functional Design<br/><b>EXECUTE</b>"]
        NFRA["NFR Requirements<br/><b>SKIP</b>"]
        NFRD["NFR Design<br/><b>SKIP</b>"]
        ID["Infrastructure Design<br/><b>EXECUTE</b>"]
        CG["Code Generation<br/><b>EXECUTE</b>"]
        BT["Build and Test<br/><b>EXECUTE</b>"]
    end

    subgraph DEPLOY["DEPLOY PHASE"]
        Deploy["Deploy<br/><b>PREPARE HANDOFF</b>"]
    end

    Start --> WD
    WD --> RA
    RA --> WP
    WP --> PR
    PR --> AD
    AD --> UG
    UG --> FD
    FD --> ID
    ID --> CG
    CG --> BT
    BT --> Deploy
    Deploy --> End(["Complete"])

    style WD fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style RA fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style WP fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style CG fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style BT fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style Deploy fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style PR fill:#FFA726,stroke:#E65100,stroke-width:3px,stroke-dasharray: 5 5,color:#000
    style AD fill:#FFA726,stroke:#E65100,stroke-width:3px,stroke-dasharray: 5 5,color:#000
    style UG fill:#FFA726,stroke:#E65100,stroke-width:3px,stroke-dasharray: 5 5,color:#000
    style FD fill:#FFA726,stroke:#E65100,stroke-width:3px,stroke-dasharray: 5 5,color:#000
    style ID fill:#FFA726,stroke:#E65100,stroke-width:3px,stroke-dasharray: 5 5,color:#000
    style RE fill:#BDBDBD,stroke:#424242,stroke-width:2px,stroke-dasharray: 5 5,color:#000
    style US fill:#BDBDBD,stroke:#424242,stroke-width:2px,stroke-dasharray: 5 5,color:#000
    style NFRA fill:#BDBDBD,stroke:#424242,stroke-width:2px,stroke-dasharray: 5 5,color:#000
    style NFRD fill:#BDBDBD,stroke:#424242,stroke-width:2px,stroke-dasharray: 5 5,color:#000
    style Start fill:#CE93D8,stroke:#6A1B9A,stroke-width:3px,color:#000
    style End fill:#CE93D8,stroke:#6A1B9A,stroke-width:3px,color:#000
    linkStyle default stroke:#333,stroke-width:2px
```

Text alternative:
- Run: Workspace Detection (done), Requirements Analysis (done), Workflow Planning, Probes, Application Design, Units Generation, Functional Design (per unit), Infrastructure Design (glossary-mcp and agent units), Code Generation (per unit), Build and Test, Deploy handoff.
- Skip: Reverse Engineering, User Stories, NFR Requirements, NFR Design.

## Phases to Execute

### INCEPTION PHASE
- [x] Workspace Detection (COMPLETED)
- [x] Reverse Engineering (SKIPPED): canonical knowledge is current after the grants closure.
- [x] Requirements Analysis (COMPLETED, approved 2026-12-21)
- [x] User Stories (SKIPPED): one persona (the data product owner, with the existing journey); the requirements' acceptance list holds the criteria.
- [ ] Workflow Planning (IN PROGRESS)
- [ ] **Probes: EXECUTE** (before Application Design, with a gate). T-1 to T-7 of the requirements, read-only first; the writes (a test glossary term, a custom property, a status tag, certification on one table) are on test objects and removed afterwards. LibreChat is started for T-2 and stopped again. Approval is asked before the first live write. Findings go into `inception/probes/probe-findings.md`; a failed T-1 or T-2 returns its decision (Q3, C3) to the owner before design continues.
- [ ] **Application Design: EXECUTE**. glossary-mcp is a new component: its tools and their inputs and outputs (including `unknowns`, FR-16), how it and OpenMetadata's MCP server split reads and writes (from T-1), the OAuth path (from T-2), and the skill files' structure and output contract.
- [ ] **Units Generation: EXECUTE** (minimal). Three units in this order:
  1. `openmetadata-glossary-setup`: relation types, term custom properties, core marker, status classification, layer marker (bootstrap and access sync).
  2. `glossary-mcp`: the new read-only MCP server, the admin command `glossary-certify` that reuses its pure modules, and their tests.
  3. `glossary-steward-agent`: skill files, their assembly, the LibreChat agent spec and MCP entries, OAuth.

### CONSTRUCTION PHASE
- [ ] **Functional Design: EXECUTE** (per unit): the rules GR-1 to GR-9 as precise algorithms (coverage, GR-5 conflicts, GR-6 entity check, same-or-derivative evidence, propagation candidates, several upstream columns), the change set format and apply semantics, the uat copy matching, certification values, the skill contract; PBT-01 property identification (advisory under Partial) for the pure parts.
- [ ] NFR Requirements: SKIP. Python, the MCP SDK and Hypothesis are already the platform's stack (semantic-models-mcp, starrocks-mcp); token handling is designed in Functional and Infrastructure Design.
- [ ] NFR Design: SKIP, because NFR Requirements is skipped.
- [ ] **Infrastructure Design: EXECUTE** (units 2 and 3): the glossary-mcp container (image, networks to OpenMetadata and LibreChat, Host guard), OAuth client and redirect in Keycloak if needed, start and status in `lakehouse.sh`, assembly of the skill files into `librechat.yaml` at deploy.
- [ ] **Code Generation: EXECUTE** (always, per unit), from approved plans.
- [ ] **Build and Test: EXECUTE** (always): unit and property tests (PBT-02, 03, 07, 08, 09 enforced), the host suite, and the live acceptance on tpch (requirements, Proof of concept acceptance 1 to 6).

### DEPLOY PHASE
- [ ] **Deploy: EXECUTE** (always). PR request and deploy instructions: pull, apply the OpenMetadata setup (access run), build and start glossary-mcp with LibreChat, the per-person sign-in steps for owners.

## Canonical Knowledge Impact Inventory

| Canonical path | Action | Requirement and owning component | Reason |
|---|---|---|---|
| `knowledge/opensource-lakehouse-infra/functional-design/glossary-stewardship.md` | CREATE | GR-1 to GR-9, FR-2 to FR-12, FR-16, FR-17, NFR-1 to NFR-3; glossary-mcp | New component boundary: a new MCP server with its own rules, tools and contract; it does not belong to the OpenMetadata sync (runs per person, on request) nor to the data agent |
| `knowledge/opensource-lakehouse-infra/functional-design/openmetadata-catalog.md` | UPDATE | FR-13, FR-14; OpenMetadata component | Relation types, term custom properties, core marker, status classification, layer marker (after the probes), any policy change for term owners (T-4) |
| `knowledge/opensource-lakehouse-infra/functional-design/librechat-data-agent.md` | UPDATE | FR-1, FR-2; LibreChat module | A second agent, skill assembly, MCP entries for OpenMetadata and glossary-mcp, the OAuth sign-in to OpenMetadata |
| `knowledge/opensource-lakehouse-infra/application-design.md` | UPDATE | FR-1, NFR-4; Components, Compose modules | New component in the LibreChat module, its dependency on OpenMetadata |
| `knowledge/opensource-lakehouse-infra/functional-design/lakehouse-product-access.md` | RETAIN | FR-13 | Owner groups are read, not changed |
| `knowledge/opensource-lakehouse-infra/functional-design/starrocks-sql-access.md` | RETAIN | none | Its OAuth2 sign-in is a precedent only; no StarRocks change |
| `knowledge/opensource-lakehouse-infra/functional-design/spark-lineage-capture.md` | RETAIN | FR-8 | Lineage is read as it is; T-6 only records what it keeps |
| other functional designs (Metabase, Jenkins, Airflow workflows and exports, MV promotion, Polaris export, workload Python) | RETAIN | none | Not affected |

The sample product repository (`opensource-lakehouse-sample-dp`) is not changed: its Ossie model and Spark code are read as evidence only.

## Package Change Sequence
1. Probes T-1 to T-7 (gate).
2. Unit 1 `openmetadata-glossary-setup`, applied by an access run.
3. Unit 2 `glossary-mcp` (pure rules first, then the OpenMetadata client and the MCP layer).
4. Unit 3 `glossary-steward-agent` (skill files, assembly, LibreChat config, OAuth).
5. Build and Test, including the live acceptance on tpch.
6. Docs and knowledge: new reference page `docs/reference/glossary-stewardship.md`, the data product owner journey, components page, README index, `docs/future-work.md` (the glossary row: what this intent delivers and what stays), `CHANGELOG.md`.

## Estimated Timeline
- **Stages left**: Probes, Application Design, Units Generation, then per unit Functional Design, Infrastructure Design (units 2 and 3) and Code Generation, Build and Test, Deploy.
- **Estimated duration**: several working sessions; the probes decide how much of the read and write path glossary-mcp must carry.

## Success Criteria
- **Primary goal**: a product owner maps the tpch tables in LibreChat with the Glossary Steward and reaches certification, with every write approved and attributed to them (requirements, Proof of concept acceptance 1 to 6).
- **Quality gates**: the probe gate; unit and property tests pass and the host suite has no new failures; the live acceptance passes; every skill answer has the four parts of FR-16.
- **Release handoff**: a PR request and deploy instructions.
