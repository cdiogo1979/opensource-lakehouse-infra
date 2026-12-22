# Unit of Work Plan: 20261221-openmetadata-glossary-stewardship

The execution plan (approved 2026-12-21) names three units; the application design (approved 2026-12-21) gives their components. No new unit boundary is proposed beyond them.

| Unit | Components | Canonical knowledge |
|---|---|---|
| 1 `openmetadata-glossary-setup` | C6 (relation types, term properties, classifications, in the bootstrap and the access sync) | UPDATE `functional-design/openmetadata-catalog.md` |
| 2 `glossary-mcp` | C4 (read-only MCP server), C5 (`glossary-certify`, reusing C4's pure modules), the `glossary-mcp` service in `compose.librechat.yml` | CREATE `functional-design/glossary-stewardship.md` |
| 3 `glossary-steward-agent` | C1 (agent spec), C2 (skill files, assembler, drift test), C7 (LibreChat on `openmetadata-web`, `allowedDomains`, the two MCP entries with OAuth, client registration at start) | UPDATE `functional-design/librechat-data-agent.md`; `application-design.md` at closure |

Order: 1 → 2 → 3. Unit 2 needs unit 1's objects to test against; unit 3 needs both MCP servers. Unit 2's code generation starts with the trial carried from the application design (a token from `/mcp/token` accepted on `/api/v1`), with a gate.

## Plan
- [x] Answer the question below (A, 2026-12-21)
- [x] Generate `application-design/unit-of-work.md`
- [x] Generate `application-design/unit-of-work-dependency.md`
- [x] Generate `application-design/unit-of-work-story-map.md` (requirements to units; no user stories in this intent)

## Question 1
How is the work delivered for review?

A) One branch (`om-glossary`) and one pull request for all three units, after Build and Test, as earlier intents did; each unit's code generation ends with a commit on the branch

B) One pull request per unit, merged in order (1, 2, 3), each with its own deploy steps

X) Other (please describe after [Answer]: tag below)

[Answer]: A
