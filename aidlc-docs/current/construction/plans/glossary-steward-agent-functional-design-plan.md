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

## Amendment: change request 2026-12-22 (table onboarding, active focus, process in skill files, sign-in per server)

### CR-Q1 How does the Steward ask for a table's layer, lifecycle and description?
A) All three in one message (recommended)
B) One at a time: layer, then lifecycle, then description, each confirmed before the next

[Answer]: B

### CR-Q2 Several tables not onboarded: one by one or as a batch?
A) One table at a time (recommended)
B) Batch per product
C) Owner chooses: one at a time by default, a batch when the owner asks

[Answer]: C

### Steps
- [x] Domain entities: sixth skill file `01-table-onboarding` (assembled right after the contract); one client id per MCP server; the client record holds both clients.
- [x] Business rules: AR-7 and AR-14 amended; AR-15 to AR-20 added (onboard first, one question at a time, batch on request, active focus, description later, process in skill files).
- [x] Business logic model: skills table, deploy, error handling.
- [x] Infrastructure design: per-server `client_id`, registration of two clients with migration of the existing record, status lines, a conversation starter.
- [x] Addition during code generation: AR-21 working glossary (FR-21), kept in the skill files.

## Amendment: change request 2026-12-22 (glossary management with mapping impact, GR-11, FR-22, FR-23)

Settled by the requirements and the unit 2 design: a sixth skill, file `glossary-management.md` (assembled in name order, after `glossary-health`); deprecate, split and merge move from `glossary-terms` to it (`glossary-terms` keeps creating terms and drafting descriptions); the decisions are asked one at a time (AR-16); deletes run through glossary-mcp's `delete_unused_term`.

### GM3-Q1 How is a term's impact shown before the first decision?
A) A summary: columns per table with environment and owner, your own tables and others' apart, child terms, relations, core marker, and what blocks the action; the full column list on request (recommended)
B) The full list of columns every time

[Answer]: A (asked through the wizard 2026-12-22)

### GM3-Q2 Columns in other owners' tables (not written, the old term stays deprecated)
A) List each owner with their tables and columns, and offer a short message the owner can send them (what changed and the term to remap to) (recommended)
B) List only

[Answer]: A (asked through the wizard 2026-12-22)

### GM3-Q3 A conversation starter for glossary management
A) Yes: "Change the glossary: improve, move, combine, split or remove terms" (recommended)
B) No

[Answer]: A (asked through the wizard 2026-12-22)

### Steps
- [x] Domain entities: sixth skill, file `glossary-management.md`; glossary change conversation, impact summary, owner message.
- [x] Business rules: AR-22 impact first, AR-23 decisions one at a time, AR-24 resolve conflicts, AR-25 delete, AR-26 other owners; assembler property.
- [x] Business logic model: `glossary-terms` narrowed to creating terms; `glossary-management` row; apply protocol names `delete_unused_term`.
- [x] Infrastructure design: a fourth conversation starter; nothing else (same servers, same tools list through MCP).
