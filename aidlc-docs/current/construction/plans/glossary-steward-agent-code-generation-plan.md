# Code Generation Plan: unit 3 `glossary-steward-agent`

Single source of truth for this unit's code generation. Design: `../glossary-steward-agent/functional-design/` and `../glossary-steward-agent/infrastructure-design/` (approved 2026-12-21). Requirements: FR-1, FR-2, FR-3, FR-5, FR-15, FR-16, NFR-4. Branch `om-glossary`, one commit for the unit.

## Context
- Brownfield: the data agent's model spec in `infra/librechat/librechat.yaml`; `start_librechat` in `scripts/lakehouse.sh`; `scripts/setup/prepare-librechat.py`; `tests/librechat/test_librechat_module_contract.py`.
- Depends on unit 2 (the `glossary-mcp` tool names and change-set shape) and on OpenMetadata's MCP tool names (`tests/glossary_mcp/fixtures/openmetadata-mcp-tools.json`).
- `librechat.yaml` is a single-file bind mount: every write edits the file in place (same inode).

## Steps
- [x] **Step 1 Skill files**: `infra/librechat/skills/glossary-steward/00-contract.md` (role, sign-in AR-9, approval AR-4, apply and verify AR-3/AR-5, answer contract AR-1, tool map, start AR-7, values AR-8, environments AR-10, certification AR-12) and `glossary-terms.md`, `column-mapping.md`, `lineage-propagation.md`, `glossary-health.md` (the flows of business-logic-model.md, the GR rules they rely on, what each answer part holds).
- [x] **Step 2 Assembler**: `scripts/setup/assemble-agent-instructions.py`: assemble (files in name order, `## Skill: <name>` headings, generated-file header), write into the marked `promptPrefix` block of the `glossary-steward` spec in place, `--check` (exit 1 with a diff summary on drift). Standard library only (text block replacement, no YAML rewrite, so comments and layout stay).
- [x] **Step 3 `librechat.yaml`**: `allowedDomains` + three; `mcpServers.openmetadata` and `mcpServers.glossary` with OAuth (infrastructure-design.md); the `glossary-steward` model spec (not default, starters); the assembled block from step 2.
- [x] **Step 4 Sign-in client**: `scripts/setup/register-openmetadata-mcp-client.py` (record in `.runtime/credentials/openmetadata-librechat-oauth-client.json`, re-register when the redirect URIs differ, keep on OpenMetadata down, exit 0); `prepare-librechat.py` writes `OPENMETADATA_MCP_CLIENT_ID` (or `not-registered`); `start_librechat` runs the registration first; `librechat-status` line; final message names the Glossary Steward.
- [x] **Step 5 Compose**: `librechat` joins `openmetadata-web`, depends on `glossary-mcp` healthy.
- [x] **Step 6 Tests**: `tests/librechat/test_glossary_steward_agent.py`: properties (assemble deterministic; check after write holds; every skill once in order), drift test (committed `librechat.yaml` equals the assembly), every tool name the skills mention exists (glossary-mcp's twelve, OpenMetadata's fixture); registration with a fake `/mcp/register` (new, kept, port change, down); prepare writes the client id; the contract test updated (networks, depends_on, allowedDomains, two model specs, the data agent stays default).
- [x] **Step 7 Documentation**: `docs/reference/glossary-steward.md` (FR-15: who it is for, sign-in, the four skills, approval code, verify, certification by an admin, limits); `docs/journeys/data-product-owner.md` (the stewardship journey); `docs/components.md`, `docs/reference/librechat-agent.md` (the second spec), `docs/reference/scripts.md`, README index; `aidlc-docs/current/construction/glossary-steward-agent/code/summary.md`.
- [x] **Step 8 Run the tests**: host suite (`tests`, without jupyterhub) and `--check`; fix failures.
- [x] **Step 9 Commit**: one local commit on `om-glossary` for unit 3 (not pushed).

Live checks (sign-in through LibreChat, token refresh, a full mapping on tpch) wait for Build and Test.

## Traceability
| Steps | Requirements |
|---|---|
| 1 | FR-1, FR-2, FR-3, FR-5, FR-16 |
| 2, 6 | C2 (assembler, drift) |
| 3, 4, 5 | C7, NFR-3, NFR-4 |
| 7 | FR-15 |
