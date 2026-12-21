# Application Design Plan: 20261221-openmetadata-glossary-stewardship

Inputs: `requirements/requirements.md` (GR-1 to GR-9, FR-1 to FR-17, NFR-1 to NFR-5), `probes/probe-findings.md`, `probes/probe-decision-questions.md`, canonical `knowledge/opensource-lakehouse-infra/application-design.md`, `functional-design/openmetadata-catalog.md`, `functional-design/librechat-data-agent.md`; the existing MCP servers `infra/semantic-models-mcp/` and `infra/starrocks-mcp/` (Python, `mcp` 2.3.0 `MCPServer`, Streamable HTTP, Host allow-list).

## Plan
- [x] Answer the design questions below (2026-12-21; Q1 A, Q2 B, Q3 A, Q4 A, Q5 B, clarification A)
- [ ] Generate `application-design/components.md` (components, responsibilities, interfaces)
- [ ] Generate `application-design/component-methods.md` (tool and function signatures, inputs and outputs, the FR-16 envelope)
- [ ] Generate `application-design/services.md` (the owner's flows: map a table, propagate, describe a term, health; certify)
- [ ] Generate `application-design/component-dependency.md` (dependency matrix, communication, data flow)
- [ ] Generate `application-design/application-design.md` (consolidated)
- [ ] Validate completeness and consistency against the requirements and the probe findings

## Questions

## Question 1
How does glossary-mcp act as the person in the chat towards OpenMetadata's REST API (FR-2, NFR-3)?

A) As an OAuth resource server whose authorization server is OpenMetadata's (`/.well-known/oauth-protected-resource` points to `http://localhost:8585/mcp`): LibreChat signs the person in for glossary-mcp the same way as for OpenMetadata's MCP server, and glossary-mcp passes the person's OpenMetadata token on to the REST API. Whether a token from `/mcp/token` is accepted on `/api/v1` is checked first in Code Generation (step 1, with a gate)

B) LibreChat sends the person's username in a header (as for the StarRocks MCP server) and glossary-mcp signs a short-lived OpenMetadata token for that user with the server's signing key

C) glossary-mcp calls OpenMetadata with a bot token and records the person's name in each change description

X) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 2
Q3 chose OpenMetadata's MCP server for reads and writes. With glossary-mcp checking the rules, which path do writes take?

A) Every write to terms, column mappings, column statuses and table layers goes through glossary-mcp's `apply_changes`, so GR-4 (descriptions follow terms) and GR-5 (one term per table) are always checked and every change set is reported the same way; the agent uses OpenMetadata's MCP server for reads, search, lineage and term context only

B) The agent writes with OpenMetadata's `create_entity` and `patch_entity`; glossary-mcp only validates before and scores after

X) Other (please describe after [Answer]: tag below)

[Answer]: B

## Question 3
Where does a change set live between the preview and the owner's approval (FR-3)?

A) Nowhere on the server: `plan_changes` returns the change set with each target's OpenMetadata version and a digest; the agent shows it, and after approval passes the same change set back to `apply_changes`, which refuses it if the digest doesn't match or a target changed since the preview

B) In glossary-mcp, by id, in a volume, until applied or expired

X) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 4
How do the four skill files become the Glossary Steward's instructions (FR-1, C1)?

A) The skill files live in `infra/librechat/skills/glossary-steward/` with one shared file for the output contract; a script writes the assembled text into the agent's `promptPrefix` in `librechat.yaml`, and a test fails when the two are out of step (no render step at start; the committed `librechat.yaml` stays the file LibreChat reads)

B) `lakehouse.sh start-librechat` renders `librechat.yaml` from a template and the skill files into `.runtime/` and mounts the rendered file

X) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 5
How do LibreChat and glossary-mcp reach OpenMetadata (`openmetadata:8585`)?

A) A new internal network (`lakehouse-local_librechat-openmetadata`, declared in both Compose files) joined by OpenMetadata, LibreChat and glossary-mcp; internal, so nobody's internet route changes; when OpenMetadata isn't running, the Glossary Steward's servers are unreachable and the data agent is unaffected

B) Attach LibreChat and glossary-mcp to OpenMetadata's existing network `lakehouse-local_openmetadata-web`

X) Other (please describe after [Answer]: tag below)

[Answer]: B

## Clarification 1 (Question 2 with Question 3)
Question 2 (B) sends writes through OpenMetadata's MCP server, so glossary-mcp has no `apply_changes`; Question 3 (A) assumed one.

### Clarification Question 1
How do the stateless change set and the bulk tools (uat copy, description refresh) work?

A) glossary-mcp never writes: `plan_changes` validates and returns the exact OpenMetadata MCP calls (`create_entity` and `patch_entity` arguments) with each target's version and a digest; the agent shows the preview, runs the calls after approval, then calls `verify_changes`, which compares OpenMetadata with the plan; `plan_copy_to_uat` and `plan_refresh_descriptions` also return calls to run

B) Single writes through OpenMetadata's MCP server; the bulk ones applied by glossary-mcp itself, as the person

C) Change Question 2: every write through glossary-mcp's `apply_changes`

X) Other (please describe after [Answer]: tag below)

[Answer]: A
