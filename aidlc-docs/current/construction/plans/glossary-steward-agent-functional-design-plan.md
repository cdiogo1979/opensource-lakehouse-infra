# Functional Design Plan: unit 3 `glossary-steward-agent`

Unit: `../../inception/application-design/unit-of-work.md` (C1, C2, C7). Requirements: FR-1, FR-2, FR-3, FR-5, FR-15, FR-16, NFR-4; acceptance 1 to 6. Canonical baseline: `aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/librechat-data-agent.md` (UPDATE at closure).

## Context read
- `infra/librechat/librechat.yaml`: the data agent is a model spec (`lakehouse-data-agent`, Sonnet 5.5, two MCP servers, rules in `promptPrefix`); `modelSelect: false`, `enforce: true`.
- Unit 2: twelve glossary-mcp tools; change sets with items for OpenMetadata's MCP `create_entity`/`patch_entity`, a digest and `verify_changes`; tokens last 600 s.
- T-2: LibreChat MCP OAuth needs both OAuth URLs in `mcpSettings.allowedDomains`; titles must match LibreChat's title rule; one public client registered at `/mcp/register` (no client API in OpenMetadata).

## Steps
- [x] Domain entities: skill files, assembled instructions, model spec, MCP server entries, OAuth client record
- [x] Business logic: the conversation flow per skill, the answer contract, approval and apply, sign-in
- [x] Business rules: AR-1 to AR-n
- [x] Testable properties (assembler)

## Questions

### Q1 Model
A) claude-sonnet-5-5, as the data agent
B) claude-opus-5-5
[Answer]: A (wizard, 2026-12-21)

### Q2 Approval of a change set
A) The preview ends with a code (the first 8 characters of the digest); the agent writes only after a message containing `apply <code>`
B) Any clear yes to the preview
[Answer]: A (wizard, 2026-12-21)

### Q3 A conversation that names nothing
A) Find the person's products from their owner teams and show the work queue, then offer to map the first table
B) Explain and wait
[Answer]: A (wizard, 2026-12-21)
