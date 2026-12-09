# Execution Plan: Metabase BI (`20261209-metabase-bi`)

## Scope and impact

| Area | Change | Component (existing boundary) |
|---|---|---|
| `compose.metabase.yml` (new) | `metabase`, `metabase-db` (Postgres 17), `metabase-sync`; internal networks; Metabase joins `starrocks` and reaches LDAP | New Compose module (the LibreChat module's pattern) |
| `infra/metabase/` (new) | Dockerfile (pinned Metabase, OS upgrade, vendored driver with SHA-256 check), bootstrap (setup, LDAP, API key, connections, groups, permissions) | New component: Metabase module |
| `infra/metabase/sync/` (new) | Ossie-to-Metabase mapping, sync planner and applier, membership sync from Keycloak; its image | New, inside the Metabase component |
| `infra/semantic-models-mcp/semantic_models_mcp/` | Fetch, validation, catalog and uat rewrite used by the sync as a shared package (no behaviour change for the agent) | Semantic-model server (existing, LibreChat module) |
| `infra/starrocks/reconcile-starrocks-users.py`, `starrocks_common.py` | `srv-<product>-bi[-uat]` native-password users and their SELECT grants, kept out of the LDAP and agent-login plans | StarRocks SQL access (existing) |
| `scripts/setup/` | Secrets for Metabase (encryption key, admin, app DB, service users) | Host setup (existing) |
| `scripts/lakehouse.sh`, `reset-lakehouse.py`, `.env.example` | `start-metabase`, `stop-metabase`, `metabase-status`; `stop` and `reset` cover the module | Host scripts (existing) |
| Vulnerability scan list | The Metabase and sync images | Supply chain (existing) |
| `tests/` | Mapping and planner (PBT partial), contract tests (Compose, secrets, commands, permissions), reconciler | Existing suites |
| `docs/` | New `reference/metabase.md`; README and every cross-cutting page (the LibreChat docs gap, avoided) | Docs |

A new component boundary is justified for Metabase: it is a separate, optional runtime (like LibreChat and Jenkins), with its own image and data. The sync belongs to it, because Metabase is its only target. Ossie reading stays with the semantic-model server's package: there is one parser and one environment rewrite for both consumers. Service users stay in StarRocks SQL access; derived permissions follow the product access model.

## Canonical knowledge impact inventory

| Path | Action | Reason |
|---|---|---|
| `aidlc-docs/knowledge/opensource-lakehouse-infra/application-design.md` | UPDATE | Components and Compose modules (Metabase), operational entry points, the shared Ossie package, verification status |
| `aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/metabase-bi.md` | CREATE | One consolidated functional design for the module: bootstrap, connections, derived permissions, membership sync, Ossie mapping, ownership and failures |
| `aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/starrocks-sql-access.md` | UPDATE | New login kind: BI service users (native password, SELECT on one environment's namespace) |
| `aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/lakehouse-product-access.md` | UPDATE | Metabase groups and connections derived from the access levels; audit analysts excluded |
| `aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/librechat-data-agent.md` | UPDATE | The model server's Ossie code becomes a package shared with the Metabase sync |
| `aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/materialized-view-promotion.md` | RETAIN | Unaffected: the sync doesn't model MVs |
| other functional designs (Airflow, audit exports, Jenkins, lineage, workload Python) | RETAIN | Unaffected |

## Stages

| Stage | Decision | Reason |
|---|---|---|
| Reverse Engineering | SKIP | Canonical knowledge is current |
| User Stories | SKIP | Personas exist in the analyst, owner and admin journeys |
| Application Design | EXECUTE (standard) | New component, its services, interfaces (Metabase API, Keycloak, Git), identities and the shared package |
| Units Generation | SKIP | One unit `metabase-bi`, built in a fixed order (trial first) |
| Functional Design | EXECUTE (standard) | Ossie-to-Metabase mapping, sync planning and ownership, derived permissions, membership sync; testable properties (PBT partial) |
| NFR Requirements / NFR Design | SKIP | NFRs are few and concrete (secrets, network, memory); covered in Application Design |
| Infrastructure Design | SKIP | Covered by Application Design (Compose module, networks, ports) |
| Code Generation | EXECUTE | Step 1 is the trial (T-10, API calls, membership, audit remark, memory), with a gate |
| Build and Test | EXECUTE | Host and image tests; live start, sign-in per role, synced models, metric question, stop and start, memory |
| Deploy | EXECUTE (handoff) | PR and ordered deploy steps |

## Order of work

1. **Trial.** A throwaway Metabase with the community driver checks:
   - T-10, foreign-key joins;
   - the API calls for field and table metadata, metrics, schema sync, API keys and LDAP;
   - setting group membership for LDAP-created users;
   - the user remark in StarRocks' audit log;
   - memory with Postgres.

   The gate: if T-10 or the metric API fails, the design is adjusted and the change presented before continuing.
2. **The shared Ossie package** taken from the semantic-model server (the agent's tests must still pass).
3. **StarRocks BI service users** in the reconciler, and their secrets.
4. **The Metabase image and module:** Compose, the bootstrap, and the `lakehouse.sh` commands.
5. **The sync:** mapping, planner, applier and membership, with its tests.
6. **Docs** (the reference page and all cross-cutting pages) and **canonical knowledge**.

## Workflow

```mermaid
flowchart TD
    RA[Requirements Analysis - done] --> WP[Workflow Planning]
    WP --> AD[Application Design]
    AD --> FD[Functional Design]
    FD --> TR[Code Generation step 1: trial]
    TR --> G{T-10 and metric API work?}
    G -- yes --> CG[Code Generation steps 2-6]
    G -- no --> ASK[Adjust the design and ask the user]
    ASK --> CG
    CG --> BT[Build and Test]
    BT --> DP[Deploy handoff]
```

Text alternative:
1. Requirements Analysis (done).
2. Workflow Planning.
3. Application Design.
4. Functional Design.
5. Code Generation, starting with the trial. If foreign-key joins or the metric API fail, the design is adjusted and the user asked before going on.
6. Build and Test.
7. Deploy handoff.

## Extensions
- **Security Baseline:** disabled (user choice). The secret-handling and network requirements (NFR-1, NFR-2) still apply as requirements.
- **Resiliency Baseline:** disabled (PoC).
- **Property-Based Testing:** partial; PBT-02, -03, -07, -08 and -09 are enforced.
  - Framework: Hypothesis (`tests/requirements-pbt.txt`).
  - Targets: the Ossie-to-Metabase mapping (invariants), the sync planner (idempotence, ownership invariants), and the permission derivation (never wider than the access levels).

## Risks
- **The community driver** is third-party code inside Metabase, with untested foreign-key support. Mitigations: vendored with a pinned SHA-256, scanned, and T-10 tested first.
- **Metabase API drift between releases.** Mitigation: the release is pinned, and the trial records the exact calls.
- **Memory.** The module is on demand and measured in Build and Test.
- **Group membership.** If an LDAP sign-in resets memberships, the sync's 15-minute cycle restores them. The trial measures this.
