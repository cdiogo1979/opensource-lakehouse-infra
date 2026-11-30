# Execution Plan — Polaris Audit Capture

Intent `20261126-polaris-audit-capture`. Inputs: [requirements.md](../requirements/requirements.md) (approved 2026-11-26; FR-1.2 corrected after approval), the paired intent's Application Design (AD-1, P1–P7), canonical `aidlc-docs/knowledge/opensource-lakehouse-infra/`.

## Detailed Analysis Summary

### Transformation Scope
- **Transformation Type**: platform capability across existing components plus one small new service (`polaris-audit-purge`).
- **Primary Changes**: Polaris capture properties; `lakehouse_spark` reporting on (image rebuilds); TLS on `polaris-db`; schema `audit_export` with three views and two logins; vendored Postgres JDBC driver and StarRocks catalog `polaris_audit`; platform source `polaris_audit` in the product model and `audit.yaml`; the purge service; docs.
- **Related Components**: `scripts/setup/prepare-runtime.py`, `infra/polaris/` (schema init and a new export bootstrap), `compose.core.yml` (polaris-db TLS, purge service), `compose.starrocks.yml` (driver mount on FE and BE), `infra/starrocks/bootstrap-starrocks.py`, `infra/products/data_products.py`, `infra/workload-python/python/lakehouse_spark.py`, `scripts/lakehouse.sh`.

### Change Impact Assessment
- **User-facing changes**: Yes, small: audit owners, developers and the writer see a new StarRocks catalog; Spark jobs send reports (no behavior change, one possible WARN in Polaris logs on table-creating writes).
- **Structural changes**: Yes: a new scheduled service and TLS on `polaris-db`.
- **Data model changes**: Yes: a new schema of views in Polaris's database (read-only over Polaris tables); Polaris tables themselves unchanged.
- **API changes**: Yes: the AD-1 contract and the product-file source `polaris_audit`.
- **NFR impact**: Yes: security (new logins, TLS, driver), resiliency (purge, buffer), volume (events).

### Component Relationships
| Component | Change type | Reason | Priority |
|---|---|---|---|
| Polaris config (`prepare-runtime.py`) | Configuration | Capture | Critical |
| `lakehouse_spark` + Spark runtime and Jupyter images | Minor + rebuild | Reports from Airflow and Jupyter | Critical |
| `polaris-db` (TLS, `audit_export`, logins) | Major | Exposure | Critical |
| StarRocks bootstrap (driver, catalog, grant) | Minor | Exposure and access | Critical |
| Product model, `audit.yaml` | Minor | Declared access | Critical |
| `polaris-audit-purge` (new) | New service | 30-day retention | Important |
| Docs, `lakehouse.sh status` | Minor | Operability | Important |

### Risk Assessment
- **Risk Level**: Medium. TLS on the catalog's database (Polaris itself must keep working: its own connection rule unchanged), image rebuilds (disk pressure seen before), StarRocks JDBC over TLS with a vendored driver (to prove).
- **Rollback Complexity**: Moderate: revert the commit, re-run `prepare-runtime`, restart Polaris, `polaris-db` and StarRocks; the views and logins are additive and can stay or be dropped.
- **Testing Complexity**: Moderate: unit tests plus live checks.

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
        AD["Application Design<br/><b>EXECUTE</b>"]
        UG["Units Generation<br/><b>SKIP</b>"]
    end

    subgraph CONSTRUCTION["CONSTRUCTION PHASE"]
        FD["Functional Design<br/><b>EXECUTE</b>"]
        NFRA["NFR Requirements<br/><b>EXECUTE</b>"]
        NFRD["NFR Design<br/><b>EXECUTE</b>"]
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
    WP --> AD
    AD --> FD
    FD --> NFRA
    NFRA --> NFRD
    NFRD --> CG
    CG --> BT
    BT --> Deploy
    Deploy --> End(["Complete"])

    style WD fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style RA fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style WP fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style CG fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style BT fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style AD fill:#FFA726,stroke:#E65100,stroke-width:3px,stroke-dasharray: 5 5,color:#000
    style FD fill:#FFA726,stroke:#E65100,stroke-width:3px,stroke-dasharray: 5 5,color:#000
    style NFRA fill:#FFA726,stroke:#E65100,stroke-width:3px,stroke-dasharray: 5 5,color:#000
    style NFRD fill:#FFA726,stroke:#E65100,stroke-width:3px,stroke-dasharray: 5 5,color:#000
    style RE fill:#BDBDBD,stroke:#424242,stroke-width:2px,stroke-dasharray: 5 5,color:#000
    style US fill:#BDBDBD,stroke:#424242,stroke-width:2px,stroke-dasharray: 5 5,color:#000
    style UG fill:#BDBDBD,stroke:#424242,stroke-width:2px,stroke-dasharray: 5 5,color:#000
    style ID fill:#BDBDBD,stroke:#424242,stroke-width:2px,stroke-dasharray: 5 5,color:#000
    style Deploy fill:#CE93D8,stroke:#6A1B9A,stroke-width:3px,color:#000
    style Start fill:#CE93D8,stroke:#6A1B9A,stroke-width:3px,color:#000
    style End fill:#CE93D8,stroke:#6A1B9A,stroke-width:3px,color:#000
    style INCEPTION fill:#BBDEFB,stroke:#1565C0,stroke-width:3px,color:#000
    style CONSTRUCTION fill:#C8E6C9,stroke:#2E7D32,stroke-width:3px,color:#000
    style DEPLOY fill:#E1BEE7,stroke:#6A1B9A,stroke-width:3px,color:#000

    linkStyle default stroke:#333,stroke-width:2px
```

### Text alternative
```text
INCEPTION:    Workspace Detection (COMPLETED) -> Reverse Engineering (SKIP)
              -> Requirements Analysis (COMPLETED) -> User Stories (SKIP)
              -> Workflow Planning (IN PROGRESS) -> Application Design (EXECUTE)
              -> Units Generation (SKIP: U1, U2, U3 fixed here)
CONSTRUCTION: Functional Design (one consolidated) -> NFR Requirements + NFR Design (one short document)
              -> Infrastructure Design (SKIP) -> Code Generation U2, U3, U1, docs -> Build and Test
DEPLOY:       Deploy handoff (PR, ordered restart and rebuild steps, runbook)
```

## Phases to Execute

### INCEPTION PHASE
- [x] Workspace Detection (COMPLETED)
- [x] Reverse Engineering (SKIPPED): canonical knowledge current.
- [x] Requirements Analysis (COMPLETED, approved 2026-11-26)
- [x] User Stories (SKIPPED): platform plumbing for one known consumer.
- [x] Execution Plan (IN PROGRESS)
- [ ] Application Design — EXECUTE
  - **Rationale**: new interfaces: the view definitions (AD-1 made concrete), the two logins and `pg_hba` rules, where the export bootstrap runs in the start order, the purge service's definition and health, the driver lock and mount, the catalog properties over TLS, and the `polaris_audit` platform source in the product model.
- [ ] Units Generation — SKIP
  - **Rationale**: units follow component boundaries: **U1 `polaris-capture`** (properties, `lakehouse_spark` reporting, image rebuilds); **U2 `polaris-db-export`** (TLS, schema and views, logins, purge service); **U3 `starrocks-polaris-catalog`** (driver, catalog, platform source grant, `audit.yaml`). U3 needs U2; U1 is independent (already live as a probe).

### CONSTRUCTION PHASE
- [ ] Functional Design — EXECUTE, one consolidated design for U1–U3
  - **Rationale**: rules for view content (realm filter, name resolution, nested namespaces), login privileges, purge batching and window, catalog create/check/update, grant planning; PBT-01 properties; security misuse cases.
- [ ] NFR Requirements — SKIP (changed 2026-11-26: Resiliency Baseline off, PoC; security handled in Application Design, Functional Design and Code Generation)
  - **Original rationale (superseded)**:
  - **Rationale**: Security and Resiliency baselines on: criticality per component (RESILIENCY-01), monitoring and health (RESILIENCY-05, -06: purge health, `status`), event volume and table growth sizing (NFR-4), the platform exceptions with owner (SECURITY-01, -14).
- [ ] NFR Design — SKIP (as NFR Requirements)
  - **Original rationale (superseded)**:
  - **Rationale**: the patterns: fail-closed bootstrap checks, purge bounded deletes and health, TLS verification, the runbook and deferred resiliency scenarios.
- [ ] Infrastructure Design — SKIP
  - **Rationale**: one Compose service, mounts and certificates follow existing patterns (reconciler service, StarRocks and LDAP certificates) and are settled as interfaces in Application Design.
- [ ] Code Generation — EXECUTE (ALWAYS): U2, U3, U1, then docs.
- [ ] Build and Test — EXECUTE (ALWAYS): unit tests, lint; image rebuilds and vulnerability scan; live checks (Polaris still healthy with TLS on its database; views and logins; catalog over TLS and `SHOW CREATE CATALOG` masking; audit grants for writer, owner, developer, none for analyst; Spark reports from an Airflow run and Jupyter; create, rename and drop events on a scratch table in the dev catalog; purge run).

### DEPLOY PHASE
- [ ] Deploy — EXECUTE (ALWAYS): PR request; ordered steps (prepare-runtime, certificates, restart `polaris-db` then Polaris, export bootstrap, StarRocks restart for the driver mount, rebuild images); runbook.

## Canonical Knowledge Impact Inventory
| Canonical path | Action | Requirement and owning component | Reason |
|---|---|---|---|
| `knowledge/opensource-lakehouse-infra/application-design.md` | UPDATE | FR-1 to FR-6; components (Polaris, polaris-db, new purge service, StarRocks), start order, security exceptions | New capability across components |
| `knowledge/opensource-lakehouse-infra/functional-design/polaris-audit-export.md` | CREATE | FR-2, FR-3, FR-5; component `polaris-audit-export` (polaris-db TLS, `audit_export` views, logins, purge) | New boundary: no existing component owns Polaris's database exposure or a purge; the audit capture of StarRocks lives in `starrocks-sql-access.md`, which is StarRocks-specific |
| `knowledge/opensource-lakehouse-infra/functional-design/starrocks-sql-access.md` | UPDATE | FR-4.1, FR-4.2; StarRocks component | JDBC catalog `polaris_audit`, driver lock and mount |
| `knowledge/opensource-lakehouse-infra/functional-design/lakehouse-product-access.md` | UPDATE | FR-4.3, FR-4.4; product access model | New platform source `polaris_audit` |
| `knowledge/opensource-lakehouse-infra/functional-design/workload-python-environment.md` | UPDATE | FR-1.2; workload Python | `lakehouse_spark` reports to Polaris |
| `knowledge/opensource-lakehouse-infra/functional-design/airflow-workflows.md` | RETAIN | — | Run containers unchanged (reporting is a Spark setting) |
| `knowledge/opensource-lakehouse-infra/functional-design/materialized-view-promotion.md` | RETAIN | — | Unchanged |
| `knowledge/opensource-lakehouse-infra/functional-design/jenkins-ci-access.md` | RETAIN | — | Unchanged |

## Package Change Sequence
1. U2 `polaris-db-export` (certificates and TLS, schema and views, logins, purge service).
2. U3 `starrocks-polaris-catalog` (driver, catalog, platform source, `audit.yaml`): needs U2's reader login and TLS.
3. U1 `polaris-capture` (properties in `prepare-runtime.py`, `lakehouse_spark`, image rebuilds): independent; done last so the image rebuilds happen once.
4. Docs; then Build and Test; then the paired intent's Code Generation can run against the real catalog.

## Estimated Timeline
- **Stages to execute**: 7. About 2 working sessions; image rebuilds are the slowest step.

## Success Criteria
- **Primary goal**: the audit product's bronze task can read the three views through `polaris_audit` as `srv-audit-writer` and audit developers, over TLS, with Spark reads and writes reported and rows older than 30 days purged.
- **Quality gates**: tests and lint green; images scanned; Polaris healthy after TLS; analysts and other products get nothing; no secret in logs or `SHOW CREATE CATALOG`; security and resiliency compliance without open blocking findings.
- **Release handoff**: PR request and ordered deploy steps.

## Extension Compliance (this stage)
- **Security**: plan only, rules assigned to stages (SECURITY-01, -06, -12 at Application and Functional Design; -03, -05, -10, -13, -15 at Code Generation; -14 and exceptions at NFR); N/A: -02, -04, -08 (no web endpoints added), -11 at Application Design.
- **Resiliency**: decisions from requirements (RESILIENCY-02, -03, -04, -08, -14, -15); -01, -05, -06, -07, -09 to -13 at NFR stages. No blocking finding.
- **PBT (Partial)**: properties at Functional Design; Hypothesis.
