# Execution Plan: LibreChat Semantic Agent (`20261208-librechat-semantic-agent`)

## Scope and impact

| Area | Change | Component (existing boundary) |
|---|---|---|
| `compose.librechat.yml` (new) | LibreChat, MongoDB, StarRocks MCP server, semantic-model MCP server; own internal network; joins `starrocks` | New Compose module (same pattern as `compose.airflow.yml`) |
| `infra/librechat/` (new) | `librechat.yaml`, agent provisioning script, StarRocks MCP image (pinned source) | New component: LibreChat module |
| `infra/semantic-models-mcp/` (new) | Python MCP server: discovery, fetch, rewrite, tools; Dockerfile | New component: semantic-model server |
| `scripts/lakehouse.sh` | `start-librechat`, `librechat-status`, `stop-librechat`; `stop` also stops the module | Host scripts |
| Keycloak bootstrap | `librechat` OIDC client (secret file); StarRocks OAuth2 client if the spike's design needs one | Keycloak (existing) |
| StarRocks FE config and `infra/starrocks/reconcile-starrocks-users.py` | Per-user OAuth2 login design chosen by the spike (FR-3) | StarRocks SQL access (existing) |
| `tests/` | model server (incl. PBT), Compose contract, `lakehouse.sh`, reconciler | Existing test suites |
| `docs/` | reference and operations pages | Docs |

A new component boundary is justified for both new parts: LibreChat is a separate, optional runtime (like Airflow and Jenkins), and the semantic-model server is a new service with its own image and tests. Cross-cutting changes (Keycloak client, StarRocks login, `lakehouse.sh`) stay in their existing components.

## Canonical knowledge impact inventory

| Path | Action | Reason |
|---|---|---|
| `aidlc-docs/knowledge/opensource-lakehouse-infra/application-design.md` | UPDATE | Components list (LibreChat module, semantic-model server), Compose modules table, operational entry points, verification status |
| `aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/starrocks-sql-access.md` | UPDATE | Login methods: the per-user OAuth2 design from the spike |
| `aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/lakehouse-product-access.md` | UPDATE | Keycloak `librechat` client; realm-wide sign-in to LibreChat |
| `aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/librechat-data-agent.md` | CREATE | One consolidated functional design for the module: agent, model server rules (discovery, rewrite, tools), sessions, sign-in flow |
| `aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/airflow-workflows.md` | RETAIN | Unaffected |
| `aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/materialized-view-promotion.md` | RETAIN | Unaffected; the model server only reads MV names |
| other functional designs | RETAIN | Unaffected |

## Stages

| Stage | Decision | Reason |
|---|---|---|
| Reverse Engineering | SKIP | Canonical knowledge is current |
| User Stories | SKIP | One operator persona; infrastructure module |
| Application Design | EXECUTE (standard) | Two new components, their interfaces (MCP tools, Compose services, networks), and the sign-in flow |
| Units Generation | SKIP | One unit, built in a fixed order (spike first) |
| Functional Design | EXECUTE (standard) | Model server rules (discovery, environment rewrite, tool contracts) and testable properties (PBT partial) |
| NFR Requirements / NFR Design | SKIP | NFRs are few and concrete (memory, pins, secrets); covered in Application Design |
| Infrastructure Design | SKIP | Covered by Application Design (Compose module, networks, ports) |
| Code Generation | EXECUTE | Step 1 is the FR-3 spike, with the FR-3.3 gate |
| Build and Test | EXECUTE | Host tests, image tests, live module start with a real sign-in and query |
| Deploy | EXECUTE (handoff) | PR and ordered deploy steps |

## Order of work

1. Spike (FR-3.1): StarRocks OAuth2 next to LDAP; StarRocks MCP server OAuth2 mode; LibreChat per-user MCP sessions. Gate FR-3.3.
2. Semantic-model server and its tests.
3. LibreChat module: Compose file, configuration, Keycloak client, `lakehouse.sh` commands.
4. StarRocks login design applied (FE config, reconciler).
5. Agent provisioning.
6. Docs and knowledge.

## Workflow

```mermaid
flowchart TD
    RA[Requirements Analysis - done] --> WP[Workflow Planning]
    WP --> AD[Application Design]
    AD --> FD[Functional Design]
    FD --> CG[Code Generation - spike first]
    CG --> G{Spike passes FR-3.1?}
    G -- yes --> BT[Build and Test]
    G -- no --> ASK[Ask the user: service user or token pass-through]
    BT --> DP[Deploy handoff]
```

Text alternative: Requirements Analysis, Workflow Planning, Application Design, Functional Design, Code Generation (spike first; if the spike fails, stop and ask the user), Build and Test, Deploy handoff.

## Extensions
- Security Baseline: disabled (user choice).
- Resiliency Baseline: disabled (PoC).
- Property-Based Testing: partial; PBT-02, -03, -07, -08, -09 enforced. Framework: Hypothesis (already used by the repo, `tests/requirements-pbt.txt`), run inside the model server's test image as other image suites do.
