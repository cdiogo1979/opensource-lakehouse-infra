# Execution Plan: OpenMetadata Catalog (`20261217-openmetadata`)

## Scope and impact

| Area | Change | Component (existing boundary) |
|---|---|---|
| `compose.openmetadata.yml` (new) | `openmetadata` (server, with its migrate step), `openmetadata-db` (Postgres 17), `openmetadata-search` (OpenSearch); internal networks, published UI port; Keycloak joins an identity network | New Compose module (the Metabase module's pattern) |
| `infra/openmetadata/` (new) | Bootstrap through the OpenMetadata API (bot and token, services, teams, roles, policies); generators for the ingestion workflow configurations; the lineage publish (gold rows to lineage requests, stale-edge removal); the team and permission sync | New component: OpenMetadata module |
| `infra/airflow/` | A platform DAG bundle (local, read-only) with `openmetadata_sync`; its tasks run the pinned ingestion image as containers through the Docker socket; secrets mounted as files. Airflow reads the bundle list once per process, so the bundle is always configured and the DAG is paused while the module is stopped | Airflow workflows (existing; first platform-owned DAG) |
| `infra/keycloak/bootstrap-realm.py` | Client `openmetadata` (OIDC), created while the module is enabled | Identity (existing) |
| `infra/starrocks/` (user reconciler, `starrocks_common.py`) | `srv-openmetadata` (SELECT on each product's prod and uat namespaces and MV databases, for metadata, statistics and samples) and `srv-openmetadata-lineage` (SELECT on the audit product's two prod gold tables); kept out of the LDAP, agent and BI plans | StarRocks SQL access (existing) |
| `infra/metabase/bootstrap-metabase.py` | A read-only Metabase account for the ingestion when OpenMetadata is enabled | Metabase module (existing) |
| `scripts/setup/`, `scripts/lakehouse.sh`, `reset-lakehouse.py`, `.env.example` | Secrets; `start-openmetadata`, `stop-openmetadata`, `openmetadata-status [--sync-now]`; `stop` and `reset` cover the module; rotation | Host scripts (existing) |
| Vulnerability scan list | The OpenMetadata, OpenSearch and ingestion images (and any image built here) | Supply chain (existing) |
| `tests/` | Contract tests (Compose, secrets, commands, DAG, grants, Keycloak client), config generation, permission derivation, lineage mapping (PBT partial) | Existing suites |
| `docs/`, `README.md`, `CHANGELOG.md` | New `reference/openmetadata.md`; cross-cutting pages; Unreleased lines; two follow-ups | Docs |

A new component boundary is justified for OpenMetadata: it is a separate optional runtime, like Metabase and LibreChat, with its own data and identities. The lineage publish and the team sync belong to it, because OpenMetadata is their only target. The DAG and its container task stay in the Airflow workflows component; the service users stay in StarRocks SQL access.

**Not changed**: the audit data product (`opensource-lakehouse-audit-dp`). Its `lineage_table_latest` and `lineage_column_latest` are read as they are; the reader's grant is made by the platform.

## Canonical knowledge impact inventory

| Path | Action | Requirement and owning component | Reason |
|---|---|---|---|
| `aidlc-docs/knowledge/opensource-lakehouse-infra/application-design.md` | UPDATE | FR-1, FR-2, FR-4; Compose modules, Airflow, components, entry points | New module and networks; the first platform DAG bundle (the 2026-11-09 decision not to adopt a local platform bundle is revisited for platform-owned DAGs); operational entry points; verification status |
| `aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/openmetadata-catalog.md` | CREATE | FR-1 to FR-9; OpenMetadata module | One consolidated design: bootstrap, ingestion configurations, permissions and data-value visibility, the lineage publish (latest write, stale-edge removal), status, failures |
| `aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/airflow-workflows.md` | UPDATE | FR-4; Airflow workflows | Platform-owned DAGs beside product DAGs; the ingestion container task; pause and unpause by the module |
| `aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/starrocks-sql-access.md` | UPDATE | FR-5, FR-8; StarRocks SQL access | Two new service logins and their grants |
| `aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/lakehouse-product-access.md` | UPDATE | FR-3; product access | OpenMetadata teams and data-value visibility derived from the access levels |
| `aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/metabase-bi.md` | UPDATE | FR-6; Metabase module | The ingestion account created by the Metabase bootstrap |
| `aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/spark-lineage-capture.md` | RETAIN | FR-8 reads the audit product's gold tables, not the capture | Capture unchanged; the consumer is described in the new design |
| `aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/librechat-data-agent.md` | RETAIN | Q11 | The MCP server is a follow-up |
| other functional designs (audit exports, Jenkins, MV promotion, workload Python) | RETAIN | none | Unaffected |

## Stages

| Stage | Decision | Reason |
|---|---|---|
| Reverse Engineering | SKIP | Canonical knowledge is current |
| User Stories | SKIP | Personas exist in the admin, owner and analyst journeys |
| Application Design | EXECUTE (standard) | New component; its services, networks and interfaces (OpenMetadata API, Keycloak, StarRocks, Metabase, Airflow REST API); the platform DAG bundle; identities and secrets |
| Units Generation | SKIP | One unit `openmetadata`, built in a fixed order with a trial first |
| Functional Design | EXECUTE (standard) | Configuration generation, permission and data-value derivation, the lineage mapping and stale-edge removal; testable properties (PBT partial) |
| NFR Requirements / NFR Design | SKIP | NFRs are few and concrete (secrets, networks, memory, pins); covered in Application Design |
| Infrastructure Design | SKIP | Covered by Application Design (Compose module, networks, ports) |
| Code Generation | EXECUTE | Step 1 is the trial, with a gate |
| Build and Test | EXECUTE | Host tests; live start, Keycloak sign-in per persona, DAG run, assets, samples visibility, lineage, Metabase and Airflow assets, stop and start, memory |
| Deploy | EXECUTE (handoff) | PR and ordered deploy steps |

## Order of work

1. **Trial** (throwaway containers, before Application Design is finalized for the points it decides):
   - choose the OpenMetadata 2.1.x release and the matching OpenSearch and ingestion images;
   - the StarRocks connector against Iceberg external catalogs and MV databases (FR-5.4);
   - Keycloak SSO and admin mapping, and the break-glass path;
   - the Airflow connector against Airflow 3.3.2's REST API;
   - the Metabase connector with a non-admin account;
   - the lineage API: adding edges with column lineage and a pipeline, listing and deleting the edges the platform added;
   - policies hiding sample rows and profiles from non-members;
   - memory of the module and of one ingestion container.

   The gate: if the StarRocks connector, Keycloak SSO or the lineage API fail, the design is adjusted and the change presented before continuing.
2. **Identities and secrets**: the Keycloak client, the two StarRocks users and grants, the Metabase account, generated secrets.
3. **The module**: Compose, bootstrap, `lakehouse.sh` commands, `stop` and `reset`.
4. **The platform DAG bundle** and `openmetadata_sync` with its container tasks and generated configurations.
5. **The lineage publish and the team sync**, with their tests.
6. **Docs** (the reference page and cross-cutting pages, change log, follow-ups) and **canonical knowledge**.

## Workflow

```mermaid
flowchart TD
    Start(["User Request"])
    subgraph INCEPTION["INCEPTION PHASE"]
        WD["Workspace Detection<br/><b>COMPLETED</b>"]
        RE["Reverse Engineering<br/><b>SKIP</b>"]
        RA["Requirements Analysis<br/><b>COMPLETED</b>"]
        US["User Stories<br/><b>SKIP</b>"]
        WP["Workflow Planning<br/><b>COMPLETED</b>"]
        AD["Application Design<br/><b>EXECUTE</b>"]
        UG["Units Generation<br/><b>SKIP</b>"]
    end
    subgraph CONSTRUCTION["CONSTRUCTION PHASE"]
        FD["Functional Design<br/><b>EXECUTE</b>"]
        NFR["NFR Requirements and Design<br/><b>SKIP</b>"]
        ID["Infrastructure Design<br/><b>SKIP</b>"]
        TR["Code Generation step 1: trial"]
        G{"Connector, SSO and lineage API work?"}
        CG["Code Generation steps 2-6<br/><b>EXECUTE</b>"]
        ASK["Adjust the design and ask the user"]
        BT["Build and Test<br/><b>EXECUTE</b>"]
    end
    subgraph DEPLOY["DEPLOY PHASE"]
        DP["Deploy<br/><b>PREPARE HANDOFF</b>"]
    end
    Start --> WD
    WD --> RA
    RA --> WP
    WP --> AD
    AD --> FD
    FD --> TR
    TR --> G
    G -- yes --> CG
    G -- no --> ASK
    ASK --> CG
    CG --> BT
    BT --> DP
    DP --> End(["Complete"])

    style WD fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style RA fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style WP fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style CG fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style BT fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style AD fill:#FFA726,stroke:#E65100,stroke-width:3px,stroke-dasharray: 5 5,color:#000
    style FD fill:#FFA726,stroke:#E65100,stroke-width:3px,stroke-dasharray: 5 5,color:#000
    style RE fill:#BDBDBD,stroke:#424242,stroke-width:2px,stroke-dasharray: 5 5,color:#000
    style US fill:#BDBDBD,stroke:#424242,stroke-width:2px,stroke-dasharray: 5 5,color:#000
    style UG fill:#BDBDBD,stroke:#424242,stroke-width:2px,stroke-dasharray: 5 5,color:#000
    style NFR fill:#BDBDBD,stroke:#424242,stroke-width:2px,stroke-dasharray: 5 5,color:#000
    style ID fill:#BDBDBD,stroke:#424242,stroke-width:2px,stroke-dasharray: 5 5,color:#000
    style DP fill:#CE93D8,stroke:#6A1B9A,stroke-width:3px,color:#000
    style Start fill:#CE93D8,stroke:#6A1B9A,stroke-width:3px,color:#000
    style End fill:#CE93D8,stroke:#6A1B9A,stroke-width:3px,color:#000
    style INCEPTION fill:#BBDEFB,stroke:#1565C0,stroke-width:3px,color:#000
    style CONSTRUCTION fill:#C8E6C9,stroke:#2E7D32,stroke-width:3px,color:#000
    style DEPLOY fill:#E1BEE7,stroke:#6A1B9A,stroke-width:3px,color:#000

    linkStyle default stroke:#333,stroke-width:2px
```

Text alternative:
1. Workspace Detection, Requirements Analysis and Workflow Planning (done); Reverse Engineering and User Stories skipped.
2. Application Design.
3. Functional Design (Units Generation, NFR and Infrastructure Design skipped).
4. Code Generation, starting with the trial. If the StarRocks connector, Keycloak SSO or the lineage API fail, the design is adjusted and the user asked before going on.
5. Build and Test.
6. Deploy handoff.

## Extensions
- **Security Baseline:** disabled (user choice). NFR-1 to NFR-3 still apply as requirements.
- **Resiliency Baseline:** disabled.
- **Property-Based Testing:** partial; PBT-02, -03, -07, -08 and -09 are enforced.
  - Framework: Hypothesis (`tests/requirements-pbt.txt`).
  - Targets: the lineage mapping (gold rows to lineage requests; stale-edge set difference), the permission and data-value derivation (never wider than the access levels), and the configuration generation (round-trip of generated YAML).

## Risks
- **The StarRocks connector may not read Iceberg external catalogs.** Mitigation: tested first in the trial, with the gate.
- **Sample rows** put prod and uat data values into OpenMetadata's database and search index, read by one account. Mitigations: policies limit who sees them (FR-3.4); the volumes are covered by `reset`; documented in `security.md`.
- **The first platform-owned DAG bundle** changes the Airflow bundle list, so Airflow is recreated once on upgrade.
- **Memory**: OpenMetadata with OpenSearch is the heaviest module; measured in Build and Test.
- **OpenMetadata API drift** between releases. Mitigation: the release is pinned, and the trial records the exact calls.

## Success criteria
- `start-openmetadata` brings up the module; people sign in with Keycloak; admins come from `role-platform-admin`.
- After one `openmetadata_sync` run: prod and uat tables, views and MVs with statistics and samples; Metabase dashboards and questions; Airflow DAGs and tasks; each table's latest lineage with columns and its Airflow task.
- Non-members see no sample rows; owners and developers can edit their product's descriptions.
- `stop-openmetadata` and `start-openmetadata` keep core services and data; repeated runs make no duplicates.
