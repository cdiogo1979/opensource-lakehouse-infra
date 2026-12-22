# Components

Design decisions: `../plans/application-design-plan.md` (Q1 A, Q2 B, Q3 A, Q4 A, Q5 B, clarification A). Requirements: `../requirements/requirements.md`.

## C1 Glossary Steward agent (LibreChat model spec, new)
- **Purpose**: the data product owner's assistant for the glossary, in LibreChat next to the Lakehouse Data Agent.
- **Responsibilities**: holds the instructions assembled from the skill files (C2); lists the two MCP servers it may call (C3, C4); answers every request with the FR-16 envelope (`result`, `analysis_plan`, `unknowns`, `recommendations`); never runs a write before the owner approves a previewed change set (FR-3).
- **Interfaces**: a `modelSpecs` entry in `infra/librechat/librechat.yaml` (`name: glossary-steward`, endpoint `anthropic`, `mcpServers: [openmetadata, glossary]`, `promptPrefix` written by C2's assembler).

## C2 Skill files and assembler (new)
- **Purpose**: keep the agent's way of working as four reviewable skill files plus one shared output contract (C1, FR-16).
- **Responsibilities**: `infra/librechat/skills/glossary-steward/` holds `00-contract.md` (role, approval rule, output contract, tool map), `glossary-terms.md`, `column-mapping.md`, `lineage-propagation.md`, `glossary-health.md`. A script assembles them in order into C1's `promptPrefix` in `librechat.yaml`; a test fails when the committed `promptPrefix` differs from the assembly (Q4 A). The same files can be used by Claude Code later.
- **Interfaces**: `scripts/setup/assemble-agent-instructions.py [--check]`; the test in the host suite.

## C3 OpenMetadata MCP server (existing, `McpApplication` at `/mcp`)
- **Purpose**: the agent's reads and writes in OpenMetadata, as the person (Q2 B).
- **Used tools**: reads `search_metadata`, `semantic_search`, `find_context`, `get_entity_details`, `get_concept_context`, `get_entity_lineage`, `describe_entity_type`, `get_user_context`; writes `create_entity`, `patch_entity` (only the calls a change set lists).
- **Interfaces**: Streamable HTTP; OAuth 2.1 authorization server (dynamic registration, PKCE) in front of Keycloak (T-2).

## C4 glossary-mcp (new MCP server, `infra/glossary-mcp/`)
- **Purpose**: the platform's glossary rules as deterministic, read-only tools (NFR-1); it never writes to OpenMetadata (clarification A).
- **Responsibilities**:
  - reads OpenMetadata's REST API as the person, with the person's OpenMetadata token passed through (Q1 A): tables, columns, terms, relation types, lineage, profiles and sample rows (the probe showed C3 has no per-table profile or sample tool);
  - checks GR-3 to GR-9 (`validate_*`, `check_entity`), compares profiles (`compare_profiles`), finds propagation candidates (`propagation_candidates`), scores (`score`, `work_queue`);
  - builds change sets: turns proposed changes into the exact C3 calls, adds the description refresh GR-4 needs, refuses GR-5 conflicts, records each target's version and a digest (`plan_changes`, `plan_copy_to_uat`, `plan_refresh_descriptions`); checks the result after the agent ran them (`verify_changes`);
  - returns `unknowns` with every result (FR-16), for example a profile the person may not see.
- **Interfaces**: Streamable HTTP MCP server (`mcp` 2.3.0 `MCPServer`, as `semantic-models-mcp`); an OAuth protected-resource document naming OpenMetadata's `/mcp` as its authorization server; a Host allow-list.
- **Internal modules**: `server` (tools, OAuth metadata, Host guard), `om_client` (REST as the caller), `catalog` (pure: OpenMetadata JSON to table, column, term and edge objects), `rules` (pure: GR checks), `evidence` (pure: profile comparison, edge classification), `scoring` (pure: coverage, certification eligibility, queue), `changes` (pure: change set build, call generation, digest, verification), `envelope` (results with `unknowns`).

## C5 certify command (new, admin)
- **Purpose**: set or remove `Certification.Certified` from the score (one level: unit 2 clarification C1, 2026-12-21) (GR-8, FR-12), as a platform bot, since owners may not certify (T-5) and glossary-mcp never writes.
- **Responsibilities**: reuses C4's pure `catalog`, `rules` and `scoring` modules; reads as admin; prints what it would change (`--dry-run`) and applies it; reports tables whose certification will expire within 7 days (30-day validity).
- **Interfaces**: `./scripts/lakehouse.sh glossary-certify <product> [--env prod|uat] [--dry-run]` (runs `scripts/operations/glossary-certify.py`). By hand in the proof of concept; the sync DAG later.

## C6 OpenMetadata glossary setup (existing component, extended)
- **Purpose**: the platform objects the rules need (FR-14).
- **Responsibilities** (bootstrap and access sync, idempotent): relation types with inverses `identifies`/`identifiedBy`, `measureOf`/`hasMeasure`, `replacedBy`/`replaces` in `glossaryTermRelationSettings`, keeping the built-in ones; custom properties on `glossaryTerm`: `termType` (enum of the seven types), `coreOf` (the product whose core term it is; a label, GR-2), `defaultAggregation` (enum), `formula` (text), `allowedValues` (text); classification `LakehouseColumnStatus` (`NotRelevant`, `Obsolete`); classification `LakehouseLayer` (`Bronze`, `Silver`, `Gold`) for the table layer (GR-9).
- **Interfaces**: `infra/openmetadata/` bootstrap and the access task of `platform-openmetadata_sync`.

## C7 Module wiring (Compose, Keycloak-free)
- **Purpose**: run glossary-mcp and connect LibreChat and glossary-mcp to OpenMetadata.
- **Responsibilities**: a `glossary-mcp` service in `compose.librechat.yml` (networks `librechat` and `openmetadata-web`); LibreChat also joins `openmetadata-web` (Q5 B); `mcpSettings.allowedDomains` gets `http://openmetadata:8585`, `http://localhost:8585` and `http://glossary-mcp:8000` (T-2); MCP entries `openmetadata` and `glossary` with OAuth (browser URL `http://localhost:8585/mcp/authorize`, server URL `http://openmetadata:8585/mcp/token`); one OAuth client registered once with OpenMetadata, its id kept in `.runtime/` and passed as an environment variable (OpenMetadata has no client management API, T-2).
- **Interfaces**: `lakehouse.sh start-librechat` (registers the client when missing, then starts), status lines.
