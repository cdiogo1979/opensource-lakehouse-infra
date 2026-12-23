# PR Request: Glossary Steward, glossary-mcp and the OpenMetadata glossary setup

**Branch**: `om-glossary` -> `main` (opened and merged as #34). **Intent**: `20261221-openmetadata-glossary-stewardship`. Closure records: `om-glossary-closure`.

## Problem
A data product owner has no help to build the glossary of their domain in OpenMetadata and to map each column of their tables to a term, keep the mapping consistent along lineage and when terms change, and measure how far each table is covered.

## Solution
- **Glossary setup** (unit 1, access sync): relation types with inverses, term properties, column status, layer and lifecycle classifications, the `Certification.Certified` tag, and a deprecation step in OpenMetadata's `GlossaryTermApprovalWorkflow` (the only writer of a term's status in OpenMetadata 2.1.1).
- **glossary-mcp** (unit 2): the glossary rules as MCP tools, run with the person's OpenMetadata token: validation, coverage and certification eligibility, work queue, propagation candidates, change-set planning with versions and a digest, verification, uat copy, term impact; one guarded write, `delete_unused_term`.
- **Glossary Steward** (unit 3): a LibreChat model spec with skill files, OpenMetadata's MCP server for the writes (only approved change-set items, as the person) and glossary-mcp for the rules; one OAuth sign-in client per server.
- Change requests of 2026-12-22: table onboarding (layer, lifecycle, description first; active focus) and glossary management with mapping impact (improve, move, replace, combine, split, remove).

## Main changes
`infra/openmetadata/lakehouse_openmetadata/glossary_setup*.py`, `access.py`; `infra/glossary-mcp/`; `infra/librechat/skills/glossary-steward/`, `infra/librechat/librechat.yaml`; `compose.librechat.yml` (service `glossary-mcp`, LibreChat on `openmetadata-web`); `scripts/setup/assemble-agent-instructions.py`, `register-openmetadata-mcp-client.py`, `prepare-librechat.py`; `scripts/operations/glossary-certify.py`, `openmetadata-status.py`; `scripts/lakehouse.sh`; docs (`docs/reference/glossary-steward.md`, `openmetadata.md`, `librechat-agent.md`, journeys, limitations); tests.

## Verification
- Host suite 1425 passed, 6 skipped; glossary-mcp in its image 83 passed, 1 skipped; assembler `--check`; Compose config; `librechat.yaml` against LibreChat's schema.
- Live: the glossary setup applied (a second plan empty); with the Steward through LibreChat: term creation, mapping, the OpenMetadata check, uat copy; acceptance 8 (glossary management) at tool level against OpenMetadata as an owner, 19 of 19.
- **Not run (verification waiver accepted by the owner at Build and Test and closure, 2026-12-22/23)**: through LibreChat, batch onboarding (step 6), propagation, the reply without an approval code, integration steps 10 to 12 and glossary management in conversation (step 13), because LibreChat had no model credits. Their tools are covered by tests and, for step 13, by the tool-level live check. Recorded as a follow-up in `docs/future-work.md`.

## Deployment
Ordered steps in `deploy_instructions.md`: bring the merge into the main checkout, start LibreChat from it (rebuilds glossary-mcp, recreates LibreChat), let the access sync confirm the glossary setup.

## Risks and limitations
- OpenMetadata 2.1.1: a term's status changes only through its approval workflow (the platform adds a step; resetting the workflow in OpenMetadata's screens removes it until the next access sync); deleting a term in use in OpenMetadata's screens drops its column tags without warning; core terms are a label, not enforced; moves within one glossary only.
- The Steward sends metadata, and the profiles and sample rows the person may see, to the Anthropic API.
- Environment (outside the repository): LibreChat's MongoDB needed a higher live memory limit during the tests, lost when the container is recreated.

## Change log
Under "Unreleased", Added: the Glossary Steward with glossary-mcp, and the glossary setup in OpenMetadata (added by the closure change). Follow-up added to `docs/future-work.md`: the Steward's remaining live acceptance through LibreChat. The future-work row "a business glossary and ontology per product" is narrowed to what remains (the glossary as code in the product repositories).
