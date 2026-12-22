# Requirements Clarification Questions

The answers in `requirement-verification-questions.md` leave four points open.

## Ambiguity 1: skills in LibreChat (Q1: B, Q2: A)
LibreChat runs agents with instructions and MCP tools; it has no skills like Claude Code's. The four skills need a form LibreChat can use.

### Clarification Question 1
How do the four skills exist in LibreChat?

A) Each skill is a Markdown file in the infra repo; the platform assembles them into the one Glossary Steward agent's instructions when it deploys LibreChat (same files usable in Claude Code later). The lineage subagent is left out of the proof of concept.

B) Skills are served on demand by a tool (`get_skill(name)`), so the agent loads only the one it needs

C) One LibreChat agent per skill, with handoffs between them

X) Other (please describe after [Answer]: tag below)

[Answer]: A

## Ambiguity 2: what OpenMetadata's MCP server lacks (Q3: B, Q8: A)
OpenMetadata's MCP server reads and writes entities, but the coverage score, the one-term-per-table check, the entity check, the copy of mappings to uat and setting certification are platform rules it does not have. In LibreChat, anything the agent calls must be an MCP tool.

### Clarification Question 2
Where do the missing deterministic tools live?

A) A small companion MCP server (`glossary-mcp`) with only the missing tools (validate, score, certify, copy to uat, compare profiles), calling OpenMetadata's API with the owner's token

B) No extra server: the agent computes checks and scores itself from what OpenMetadata's MCP server returns

C) Command-line scripts run outside the chat (by the owner or an admin)

X) Other (please describe after [Answer]: tag below)

[Answer]: A

## Ambiguity 3: the owner's own token in LibreChat (Q1: B, Q5: A)
Changes are applied with the owner's own OpenMetadata token, so OpenMetadata's permissions and history name the owner. LibreChat needs a way to hold that token per person.

### Clarification Question 3
How does LibreChat call OpenMetadata as the owner?

A) Each owner enters their OpenMetadata personal access token in LibreChat's per-user MCP settings (checked in a trial first)

B) A platform bot token, with the agent naming the owner in each change's description (OpenMetadata's history then shows the bot)

C) OAuth between LibreChat and OpenMetadata

X) Other (please describe after [Answer]: tag below)

[Answer]: C

## Ambiguity 4: protecting product base terms (Q4: B)
Glossaries are per domain and owned by the owners of all the domain's products, so every one of them can edit every term today.

### Clarification Question 4
How are a product's base (core) terms protected?

A) Marked as core with a term property and owned by that product's owner group, so only they edit them (enforced by term owners where OpenMetadata 2.1.1 allows, verified in a trial); the agent never changes a core term unless that owner asks, and other products only reuse it

B) A separate glossary per product for its core terms

C) A label only, no protection

X) Other (please describe after [Answer]: tag below)

[Answer]: A
