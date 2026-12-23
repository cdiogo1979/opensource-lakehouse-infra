# Intent Summary: OpenMetadata glossary stewardship

## Intent
OpenMetadata glossary stewardship (`20261221-openmetadata-glossary-stewardship`)

## Objective
A proof of concept for the data product owner's glossary work in OpenMetadata: the Glossary Steward, a LibreChat agent with skill files, which onboards tables, builds the domain's glossary (typed terms with hierarchy and relations), maps every column to a term, propagates terms over lineage, scores coverage for certification, and changes the glossary with its impact on the mapped columns resolved, writing only what the owner approved.

## Date
2026-12-23

## Scope
Included: glossary setup in OpenMetadata by the access sync (relation types, term properties, column status, layer and lifecycle classifications, Certification.Certified, a deprecation step in GlossaryTermApprovalWorkflow); glossary-mcp (rules as MCP tools, change-set planning and verification, scores, work queue, term impact, guarded delete); the Glossary Steward model spec and skills with OpenMetadata's MCP server and one sign-in client per server; glossary-certify; change requests of 2026-12-22 (table onboarding and active focus; glossary management with mapping impact); docs and tests. Excluded: Git versioning of the glossary, the developer's model agent, Metabase use of the glossary, model drift, Semantica.

## Units / workstreams
Unit 1: OpenMetadata glossary setup, Unit 2: glossary-mcp, Unit 3: Glossary Steward agent, Change request: table onboarding and active focus, Change request: glossary management with mapping impact

## Major requirements
- Glossary rules GR-1 to GR-11: typed terms with relations, core terms as a label, one term or a status per column, descriptions follow terms, one live term per table, entity tables, propagation as proposals within the product, coverage and certification at 90%, onboarding first, active focus, glossary changes with mapping impact.
- The agent works as the signed-in person in OpenMetadata and writes only items of a change set the owner approved (approval code), then verifies them.
- Every answer has Result, Analysis plan, Unknowns, Recommendations and the same as JSON; every step of a process lives in its skill file.

## Architecture and design decisions
- OpenMetadata is the store and truth for terms and mappings; writes through OpenMetadata's own MCP server; rules in a separate read-only server, glossary-mcp, using the person's token.
- Term types and relations as OpenMetadata relation types with inverses and custom properties (probe T-3); core marker is a label only (T-4 failed).
- Certification as one tag, Certification.Certified, set by a bot command (owners may not certify).
- One OAuth sign-in client per MCP server: OpenMetadata revokes a client's refresh tokens per person at each refresh.
- Glossary management: delete only when unused through glossary-mcp's guarded delete; replace and split in one change set with the owner's own column moves; other owners reported with a message; moves within one glossary.
- Deprecation by the workflow: OpenMetadata 2.1.1 lets only GlossaryTermApprovalWorkflow set a term's status, so the setup adds a step that deprecates a term with a replacedBy relation (trial T-9).

## Implementation decisions
- Pure models with I/O shells (glossary_setup_model, glossary-mcp catalog/rules/scoring/changes) and Hypothesis properties against fakes of OpenMetadata.
- Skill files assembled into librechat.yaml's promptPrefix by scripts/setup/assemble-agent-instructions.py, with --check in the tests.
- Change sets carry entity versions and a digest; verify_changes reports applied, missing or changed.

## Deviations
- Probe T-4 failed (term owners do not stop other glossary owners): core terms became a label (probe decision 1).
- Two change requests during Construction (2026-12-22): table onboarding and active focus; glossary management with mapping impact.
- Build and Test found OpenMetadata refusing owners' status patches (403); deprecation moved to a workflow step (unit 1 SR-10, unit 2 BR-33).
- Live LibreChat steps not run for lack of model credits; verification waiver accepted by the owner.

## Verification
construction/build-and-test/build-and-test-summary.md. Passed: host suite 1425 passed, 6 skipped; glossary-mcp in its image 83 passed, 1 skipped; assembler --check, Compose config, LibreChat schema; live glossary setup (second plan empty); live Steward steps (term creation, mapping, OpenMetadata check, uat copy); acceptance 8 at tool level against OpenMetadata, 19 of 19. Waived (accepted by the owner, no LibreChat model credits): through LibreChat, integration step 6 (batch onboarding), propagation, the reply without an approval code, steps 10 to 12 and step 13 (glossary management in conversation); follow-up in docs/future-work.md.

## Canonical documents updated
- aidlc-docs/knowledge/opensource-lakehouse-infra/application-design.md
- aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/glossary-stewardship.md
- aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/openmetadata-catalog.md
- aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/librechat-data-agent.md

## Superseded decisions
- deprecate_term patching entityStatus to Deprecated was replaced by the replacedBy relation plus the workflow step (T-9).
- Unit 1 'unchanged by the glossary management change request' no longer holds: it gained the deprecation step.
- One sign-in client shared by both MCP servers was replaced by one client per server (change request 2026-12-22).
- The future-work item 'a business glossary and ontology per product' is delivered in OpenMetadata; what remains is the glossary as code.

## Archived artifacts
- aidlc-docs/archive/20261221-openmetadata-glossary-stewardship/full-artifacts/aidlc-docs/current/inception
- aidlc-docs/archive/20261221-openmetadata-glossary-stewardship/full-artifacts/aidlc-docs/current/construction
- aidlc-docs/archive/20261221-openmetadata-glossary-stewardship/full-artifacts/aidlc-docs/current/deploy
- aidlc-docs/archive/20261221-openmetadata-glossary-stewardship/full-artifacts/CHANGELOG.md
- aidlc-docs/archive/20261221-openmetadata-glossary-stewardship/full-artifacts/docs/future-work.md
- aidlc-docs/archive/20261221-openmetadata-glossary-stewardship/full-artifacts/docs/reference/glossary-steward.md
- aidlc-docs/archive/20261221-openmetadata-glossary-stewardship/full-artifacts/docs/reference/openmetadata.md
- aidlc-docs/archive/20261221-openmetadata-glossary-stewardship/full-artifacts/infra/librechat/skills/glossary-steward
- aidlc-docs/archive/20261221-openmetadata-glossary-stewardship/full-artifacts/infra/openmetadata/lakehouse_openmetadata/glossary_setup_model.py
- aidlc-docs/archive/20261221-openmetadata-glossary-stewardship/full-artifacts/infra/glossary-mcp/glossary_mcp/changes.py
- aidlc-docs/archive/20261221-openmetadata-glossary-stewardship/full-artifacts/infra/glossary-mcp/glossary_mcp/server.py

## Archive
- Full artifacts and audit snapshot: `aidlc-docs/archive/20261221-openmetadata-glossary-stewardship/full-artifacts/`
