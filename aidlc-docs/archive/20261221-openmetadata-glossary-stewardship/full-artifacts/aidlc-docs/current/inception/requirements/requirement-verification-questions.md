# Requirements Clarification Questions

Intent `20261221-openmetadata-glossary-stewardship`: the data product owner's glossary work in OpenMetadata (terms, column mapping, propagation over lineage, coverage and certification), as a proof of concept on the tpch tables of the `default` product.

## Proposal under discussion: one agent, four skills, one tool layer

The owner talks to one agent, the **Glossary Steward**. It loads one skill per kind of task and never writes to OpenMetadata without the owner's approval of a change set. Each skill describes a way of working, and the deterministic work (reads, writes, checks, scores) is done by tools.

| Skill | Role | Rules it covers |
|---|---|---|
| `glossary-terms` | Create and refine terms: name, type (entity, identifier, attribute, code, measure, metric, technical), parent, synonyms, related terms, allowed values; draft a description on request; find duplicates against existing and core terms; deprecate, replace, split, merge | core terms, description on request |
| `column-mapping` | Per table, propose a term for every column from names, types, current descriptions, the product's Ossie model, sample rows and profiles, and the Spark code; mark columns not relevant (with a reason) or obsolete; check whether the table is itself an entity term | every column maps to a term; one term per table; table as a term |
| `lineage-propagation` | Walk column lineage up and down from accepted mappings; decide same versus derivative per edge (transformation, then profiles); for a column with several upstream columns, propose the real upstream column or a new derived term; never apply across products | propagation; profile in doubt; several upstream columns |
| `glossary-health` | Run the checks and the score, explain gaps, and order the owner's work queue (tables just under 90% first, columns one propagation away) | coverage, certification |

A read-only subagent (`lineage-analyst`) may do multi-table lineage walks for `lineage-propagation`, so the owner's conversation keeps only the result.

Tool layer (Python, in the infra repo; command line first, MCP later):

| Group | Tools | Used by |
|---|---|---|
| Read | list tables of a product; get a table (columns, types, descriptions, terms, status tags, certification); get profile; get sample rows; get column lineage up/down; search terms (names, synonyms, core included); get a term (properties, relations, assets) | all skills |
| Change set | plan (collect proposed writes), preview (diff), apply (atomic, as the owner), log | `glossary-terms`, `column-mapping`, `lineage-propagation` |
| Write (only through apply) | upsert term; deprecate, replace, split, merge (relations kept); bind or unbind a column; set a column status (not relevant with reason, obsolete); bind a table to an entity term | as above |
| Checks | validate a table or product: coverage, one term per table, entity checks, deprecated or missing terms; compare two columns' profiles (same or derivative evidence) | `column-mapping`, `lineage-propagation`, `glossary-health` |
| Score | coverage and meaningful coverage per table and product; certification eligibility; set or remove certification | `glossary-health` |
| Setup (platform, once) | term custom properties (type, identifies, home entity, aggregation, formula, allowed values); classification for column status; core glossary | platform admin |

## Question 1
Where does the product owner work with the agent in this proof of concept?

A) Claude Code with the skills (in the product repository, which also holds the Spark code and the Ossie model); LibreChat later, once the tools are stable

B) LibreChat, with an agent and a glossary MCP server

C) Both from the start

X) Other (please describe after [Answer]: tag below)

[Answer]: B

## Question 2
How should the agent work be split?

A) One agent (Glossary Steward) with four skills and a read-only lineage subagent, as proposed

B) One agent per role (curator, mapper, lineage analyst, health), coordinated by a steward agent

C) One agent with one prompt, no skills

X) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 3
What tool layer do the skills call?

A) A purpose-built Python module with a command line in the infra repo (deterministic checks, change sets), wrapped as an MCP server later

B) OpenMetadata 2.1.1's own MCP server, plus scripts only for what it lacks

C) A purpose-built MCP server from the start

X) Other (please describe after [Answer]: tag below)

[Answer]: B

## Question 4
What are the core terms?

A) A platform-wide core glossary (for example Country Code, Currency, Load Timestamp, Email Address), owned by the platform admins, used by every domain, not editable by product owners

B) Each product's protected base terms

C) Both layers: platform core, then domain glossaries that products extend

X) Other (please describe after [Answer]: tag below)

[Answer]: B

## Question 5
How are the agent's changes approved and applied?

A) The agent builds a change set, shows a preview, and applies it after the owner approves, with the owner's own OpenMetadata token (so OpenMetadata's permissions and version history apply to the owner)

B) The agent applies directly; the owner reviews afterwards in OpenMetadata's version history

C) The agent creates terms in Draft status and the owner approves them in the OpenMetadata UI

X) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 6
What data values may the agent read to decide same versus derivative?

A) OpenMetadata's stored profiles and sample rows, through the owner's own value role (nothing beyond what the owner sees)

B) Also live StarRocks comparison queries (value overlap, distinct counts) under the owner's identity

C) Statistics only, no sample rows

X) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 7
OpenMetadata holds the prod and uat tables as separate entities. Which do the mappings apply to?

A) The owner maps prod tables; the tool copies each mapping to the uat table where the same column exists, and the score is per environment

B) Prod only in the proof of concept

C) Each environment mapped separately

X) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 8
Should the proof of concept set OpenMetadata certification?

A) Yes: the score tool sets or removes certification at 90% coverage (with no two live columns sharing a term and the entity check passing), run by hand in the proof of concept; the sync DAG runs it later

B) Report the score only; no certification set in the proof of concept

C) Yes, and add it to the daily sync DAG now

X) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question: Security Extensions
Should security extension rules be enforced for this project?

A) Yes — enforce all SECURITY rules as blocking constraints (recommended for production-grade applications)

B) No — skip all SECURITY rules (suitable for PoCs, prototypes, and experimental projects)

X) Other (please describe after [Answer]: tag below)

[Answer]: B

## Question: Property-Based Testing Extension
Should property-based testing (PBT) rules be enforced for this project?

A) Yes — enforce all PBT rules as blocking constraints (recommended for projects with business logic, data transformations, serialization, or stateful components)

B) Partial — enforce PBT rules only for pure functions and serialization round-trips (suitable for projects with limited algorithmic complexity)

C) No — skip all PBT rules (suitable for simple CRUD applications, UI-only projects, or thin integration layers with no significant business logic)

X) Other (please describe after [Answer]: tag below)

[Answer]: B

## Question: Resiliency Extensions
Should the resiliency baseline be applied to this project?

A) Yes — apply the resiliency baseline as directional best practices and design-time guidance (recommended for business-critical workloads, as an informed starting point that you can validate and harden before go-live)

B) No — skip the resiliency baseline (suitable for PoCs, prototypes, and experimental projects where rapid iteration matters more than reliability)

X) Other (please describe after [Answer]: tag below)

[Answer]: B
