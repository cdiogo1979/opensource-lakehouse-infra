# Component Dependencies

## Dependency matrix

| From \ To | C1 agent | C2 skills | C3 OM MCP | C4 glossary-mcp | C5 certify | C6 setup | OpenMetadata REST | Keycloak |
|---|---|---|---|---|---|---|---|---|
| C1 agent | | instructions (at deploy) | reads, writes (OAuth, as the person) | rules, plans (OAuth, as the person) | | | | via OpenMetadata's sign-in |
| C4 glossary-mcp | | | | | | relation types, properties, classifications must exist | reads as the person (passed token) | |
| C5 certify | | | | pure modules (`catalog`, `rules`, `scoring`) | | | reads, certification writes (admin) | |
| C6 setup | | | | | | | admin writes (bootstrap, access sync) | |
| C3 OM MCP | | | | | | | inside OpenMetadata | sign-in |

## Communication

| Path | Protocol | Network | Identity |
|---|---|---|---|
| LibreChat → OpenMetadata `/mcp` | MCP Streamable HTTP | `openmetadata-web` | person's OpenMetadata token (OAuth) |
| LibreChat → glossary-mcp `/mcp` | MCP Streamable HTTP | `librechat` | person's OpenMetadata token (OAuth; authorization server OpenMetadata's) |
| LibreChat → OpenMetadata `/mcp/token` | HTTP | `openmetadata-web` | OAuth client (public, PKCE) |
| Browser → OpenMetadata `/mcp/authorize` → Keycloak | HTTP on loopback | host | person |
| glossary-mcp → OpenMetadata `/api/v1` | REST | `openmetadata-web` | the token LibreChat sent, unchanged |
| certify command → OpenMetadata `/api/v1` | REST on loopback | host | short-lived admin token (as `openmetadata-status.py`) |

## Data flow (one table mapping)

```
Owner --chat--> C1 agent
C1 --get_entity_details, search--> C3 OM MCP --> OpenMetadata
C1 --table_overview, check_entity--> C4 glossary-mcp --REST--> OpenMetadata
C1 --plan_changes--> C4 --> change set (calls, versions, digest)
C1 --preview--> Owner --approve--> C1
C1 --create_entity / patch_entity (listed calls)--> C3 --> OpenMetadata
C1 --verify_changes, score--> C4 --REST--> OpenMetadata
C1 --result, analysis_plan, unknowns, recommendations--> Owner
```

Text alternative: the owner asks the agent; the agent reads through OpenMetadata's MCP server and glossary-mcp, asks glossary-mcp for a change set, shows it, runs the listed OpenMetadata MCP calls after the owner approves, then verifies and scores through glossary-mcp, and answers in four parts.

## Coupling notes
- glossary-mcp depends on the setup (C6) objects by name; when one is missing it says so in `unknowns` instead of failing.
- The change set binds C4 and C3: glossary-mcp writes C3 call arguments, so a change in OpenMetadata's MCP tool arguments breaks plans; `verify_changes` detects it and the contract is pinned by tests against the 2.1.1 tool schemas (`describe_entity_type`, tool list).
- C1 can still read when glossary-mcp is down, but can't plan or validate; the skills tell the agent not to write without a plan.
- The LibreChat module joins OpenMetadata's network `openmetadata-web` (Q5 B): that network must exist when LibreChat starts, so the module's start and the network declaration need care when OpenMetadata is not running (Infrastructure Design).
