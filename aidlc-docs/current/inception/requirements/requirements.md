# Requirements: glossary stewardship for data product owners (proof of concept)

Intent `20261221-openmetadata-glossary-stewardship`. Answers: `requirement-verification-questions.md` (Q1 to Q8, extensions) and `requirement-clarification-questions.md` (C1 to C4).

## Intent analysis

- **Request**: "lets create an intent focusing on PO work of managing glossaries, mapping columns to it . propose how many agents/skills , the role of each and additional tools that are needed for each agent/skill" (after a brainstorm whose decisions are in `audit.md`).
- **Type**: new feature (proof of concept).
- **Scope**: multiple components: OpenMetadata setup, a new MCP server, the LibreChat module, documentation.
- **Complexity**: moderate to complex; several behaviours of OpenMetadata 2.1.1 and LibreChat are unverified and are settled by trials first (see Open points).

## Goal

A data product owner builds their product's glossary step by step in OpenMetadata and applies it to the product's tables and columns. An agent in LibreChat proposes and the owner decides. The rules below are enforced by tools, not left to the agent. The first product is the tpch subproject of `default`.

The developer's agent that generates the Ossie model from this metadata, model drift, Metabase and Git snapshots of the glossary are later intents.

## Glossary rules

| ID | Rule |
|---|---|
| GR-1 | Every term has a type: `entity`, `identifier` (with `identifies`: an entity term), `attribute`, `code` (with allowed values), `measure` (with home entity and default aggregation), `metric` (with a formula over terms), `technical`. Stored in OpenMetadata (probe decision 2, 2026-12-21) as relation types between terms, each with an inverse: `identifies` / `identifiedBy`, `measureOf` / `hasMeasure` (home entity), `replacedBy` / `replaces` (deprecation), and the built-in `calculatedFrom` / `usedToCalculate` (derivatives, metric formulas); custom properties only for term type, aggregation, formula text and allowed values. |
| GR-2 | A product's base terms are **core**: a marker on the term names the product. The marker is a label only (probe decision 1, after T-4 showed that term owners don't stop other glossary owners): the agent changes a core term only when that product's owner asks and proposes reuse to other products; OpenMetadata does not enforce it. |
| GR-3 | Every column should map to one term. A column without a term is allowed and counted (GR-8). Instead of a term, a column can be marked **not relevant** (with a reason) or **obsolete**. |
| GR-4 | A mapped column's description is its term's description. When a term's description changes, the descriptions of all its columns change with it. |
| GR-5 | In one table, no two live columns have the same term. An obsolete column may share a term with its replacement. |
| GR-6 | A table can be mapped to an `entity` term when one row is one instance of the entity: it has the entity's identifier column(s), unique by profile when a profile exists, and it is not a rollup of another table. |
| GR-7 | Terms propagate upstream and downstream over column lineage. A propagation is a proposal, never applied without the owner. Propagation stays within the product; for another product's tables it is reported only. |
| GR-8 | **Coverage** of a table = (mapped + not relevant + obsolete) ÷ counted columns; Iceberg metadata columns (`_file`, `_pos`) are not counted (unit 2 Q1). **Meaningful coverage** = mapped ÷ (counted − not relevant − obsolete). A table is **certified** (tag `Certification.Certified`, one level only) when coverage ≥ 90%, GR-5 holds, and, if it is mapped to an entity term, GR-6 holds; otherwise it is not certified, and `glossary-certify` removes a certification that no longer holds at its next run. Bronze, Silver and Gold are layers (GR-9), not certification levels; more certification rules may come later (unit 2 functional design Q3 and clarification, 2026-12-21, replacing the Silver/Gold levels of probe decision 3). A certification expires after 30 days in OpenMetadata and is set again by `glossary-certify` (by hand in the proof of concept, probe decision 4). |
| GR-9 | The owner confirms each table's **layer** (bronze, silver or gold), proposed by the agent from the table's name and lineage; the layer is kept on the table and is independent of certification (probe decision 3, clarification C). |

## Agent, skills and tools (Q2, C1, Q3, C2)

One LibreChat agent, the **Glossary Steward**, for data product owners. Its instructions are assembled from four skill files kept in the infra repo (C1); the same files can serve Claude Code later. The read-only lineage subagent is left out of the proof of concept.

| Skill | Role | Rules | Tools it uses |
|---|---|---|---|
| `glossary-terms` | Create and refine terms (name, type and type properties, parent, synonyms, related terms); draft a new term's description when the owner asks, from the columns that use it, sample rows, the Ossie model and the existing glossary; find duplicates against existing and core terms; deprecate, replace, split and merge with the relations kept | GR-1, GR-2, GR-4 | OpenMetadata MCP: search, get term, create and update term (typed relations: create, then patch, T-3). glossary-mcp: `plan_refresh_descriptions`, `plan_changes`, `verify_changes` |
| `column-mapping` | For one table, propose a term (existing first, new ones flagged) for every column, with evidence and confidence; propose not relevant (with reason) or obsolete; propose the table's entity term and its layer | GR-3, GR-5, GR-6, GR-9 | OpenMetadata MCP: get table, sample rows, profile, search terms. glossary-mcp: `table_overview`, `validate_table`, `check_entity`, `plan_changes`, `verify_changes` |
| `lineage-propagation` | From accepted mappings, walk column lineage up and down; per edge decide **same** (identity, rename, filter: same term) or **derivative** (cast, rescale, aggregation, expression: a new term derived from the source term), using the transformation when known and the profiles otherwise; for a column with two or more upstream columns, propose the real upstream column or a new derived term | GR-7 | OpenMetadata MCP: lineage. glossary-mcp: `compare_profiles`, `propagation_candidates`, `plan_changes`, `verify_changes` |
| `glossary-health` | Show coverage, meaningful coverage and certification per table and for the product; explain the gaps; order the owner's queue (tables just under 90% first, then columns one accepted propagation away); certify | GR-8 | glossary-mcp: `score`, `work_queue`; the admin command `glossary-certify` |

### Skill output contract (change request, 2026-12-21)

Every skill answers with the same four parts, in this order, together with its result:

| Part | Type | Content |
|---|---|---|
| `result` | the skill's own output | `glossary-terms`: the proposed or changed terms; `column-mapping`: the per-column proposals and the table's entity proposal; `lineage-propagation`: the candidates with same-or-derivative decisions; `glossary-health`: scores, findings and the queue. A change set preview, when there is one, is part of `result` |
| `analysis_plan` | array of strings | The numbered steps the skill took (for example "1. Read table tpch_orders (9 columns)", "2. Searched terms for o_custkey: Customer Key, Customer"), so the owner can check how a proposal was reached |
| `unknowns` | array of strings | What could not be decided or read, and why: profiles or sample rows not visible to the person, lineage edges without a transformation type, columns with no candidate term, conflicting evidence |
| `recommendations` | array of strings | The owner's next actions, most useful first: approve a change set, ask for a description, map an upstream table, mark a column not relevant |

In LibreChat the four parts are shown as headed sections (Result, Analysis plan, Unknowns, Recommendations). The same parts are kept as a JSON object so another client (Claude Code later) can read them. An empty part is shown as "none", never left out. glossary-mcp tools return an `unknowns` list with their results (for example a profile the caller may not see), and the skill carries those items into its own `unknowns`.

### Tools

- **OpenMetadata's MCP server (Q3)**: reads and writes entities: search, terms, tables and columns, lineage, sample rows and profiles. Whether 2.1.1 ships it, with which tools, is trial T-1.
- **glossary-mcp, a new companion MCP server (C2)**: holds only the platform rules, as deterministic tools calling OpenMetadata's API as the owner:

| Tool | Does |
|---|---|
| `validate_table`, `validate_product` | GR-3, GR-5, GR-6 findings; deprecated or missing terms in use |
| `check_entity` | GR-6 for one table and an entity term |
| `compare_profiles` | Same-or-derivative evidence for two columns from stored profiles: type, null ratio, distinct count, min, max, and sample overlap when sample rows are visible |
| `propagation_candidates` | Lineage edges from or to mapped columns, with proposed terms, conflicts (GR-5) and columns with several upstream columns |
| `plan_changes` | Turns proposed term and column writes into one change set with a preview (before → after): the exact OpenMetadata MCP calls, each target's version and a digest (Application Design Q2 B, Q3 A: glossary-mcp never writes) |
| `verify_changes` | After the agent ran an approved change set's calls, reports what applied, what is missing and what changed since the preview |
| `plan_refresh_descriptions` | A change set setting every column of a term to the term's description (GR-4) |
| `plan_copy_to_uat` | A change set copying prod mappings, statuses, descriptions, entity term and layer to the uat table where the same column exists (Q7) |
| `score`, `work_queue` | GR-8 per table and product, per environment; the ordered queue |

- **Platform setup, once (admin)**: the tag `Certification.Certified` (unit 2 clarification); relation types with inverses (GR-1); custom properties on glossary terms (type, aggregation, formula, allowed values); the core marker (GR-2); a classification for column status (`NotRelevant`, `Obsolete`); the layer marker on tables (GR-9). Certification uses OpenMetadata's `Certification` classification as it is.

## Functional requirements

- **FR-1 Agent**: LibreChat offers the Glossary Steward next to the data agent, when the LibreChat module runs. Its instructions are assembled from the four skill files at deploy; changing a skill means changing a file and redeploying.
- **FR-2 As the owner (Q5, C3)**: every read and write goes to OpenMetadata as the person in the chat, through OAuth with Keycloak (C3), so OpenMetadata's permissions apply and its version history names that person. Non-owners can use the agent but their writes are refused by OpenMetadata.
- **FR-3 Preview, then apply (Q5)**: the agent never writes before the owner approves a previewed change set in the chat; it then runs exactly the change set's calls through OpenMetadata's MCP server and verifies them. A change set lists terms to create or change and columns to map, mark or unmark, with before → after values.
- **FR-4 Terms**: create, change, deprecate (with replacement), split and merge terms, with GR-1 properties and the relations kept (`replacedBy`, related terms).
- **FR-5 Description on request**: the owner can ask for a draft description of a term; the draft is part of a change set.
- **FR-6 Column mapping**: per table, a proposal for every unmapped column, with evidence (name, type, description, Ossie field, profile, sample, Spark code where relevant) and a confidence; GR-5 is checked before a change set is offered.
- **FR-7 Descriptions follow terms (GR-4)**: applying a mapping sets the column's description to the term's; a term's description change refreshes its columns in the same change set.
- **FR-8 Propagation (GR-7)**: after mappings are applied, the agent offers the propagation candidates up and down the lineage, with the same-or-derivative decision and its evidence; columns with several upstream columns get a proposal of the real upstream column or a new derived term.
- **FR-9 Data values (Q6)**: the agent reads only OpenMetadata's stored profiles and sample rows, and only what the person may see (their value role); without them it says so and decides from metadata and lineage.
- **FR-10 Environments (Q7)**: the owner maps prod tables; `plan_copy_to_uat` gives the change set that applies the same mappings to uat, where the same columns exist; scores are per environment.
- **FR-11 Table as a term (GR-6)**: the agent proposes an entity term for a table when GR-6 holds, and says why not when it doesn't.
- **FR-12 Health and certification (Q8)**: `score` and `work_queue` per table and product; the admin command `glossary-certify` sets or removes `Certification.Certified` from GR-8 (unit 2 clarification), as a platform bot (T-5: owners may not set certification; Application Design: glossary-mcp never writes), by hand in the proof of concept.
- **FR-13 Core terms (C4, probe decision 1)**: core terms carry a marker naming their product; the agent refuses to change another product's core term and proposes reuse instead. No OpenMetadata enforcement.
- **FR-14 Setup**: the platform setup (relation types with inverses, term custom properties, core marker, status classification, layer marker) is applied by the OpenMetadata bootstrap and the access sync, idempotently.
- **FR-15 Documentation**: a reference page for the owner journey and the tools; the data product owner journey and the components page updated.
- **FR-16 Skill output contract**: every skill's answer has `result`, `analysis_plan`, `unknowns` and `recommendations` (see Skill output contract); each skill file states its contract, and glossary-mcp tools return their own `unknowns`.
- **FR-17 Table layer (GR-9)**: `column-mapping` proposes the table's layer; the owner confirms it; it is written to the table in the same change set.

## Non-functional requirements

- **NFR-1 Deterministic rules**: GR-3 to GR-9 checks are computed by glossary-mcp, never by the language model; the same OpenMetadata state gives the same results.
- **NFR-2 Re-runnable writes**: running a change set's calls twice gives the same state; `verify_changes` reports a partial run per item, and the missing calls can be run again.
- **NFR-3 Least privilege**: glossary-mcp holds no admin token or signing key and only reads, with the person's token; only `glossary-certify` uses an admin token (owners may not set certification, T-5). Tokens stay in memory and out of logs.
- **NFR-4 Optional module**: the agent and glossary-mcp need LibreChat and OpenMetadata; without them nothing else changes.
- **NFR-5 Tests**: unit tests for the rules, score, change sets and uat copy; property-based tests where Partial PBT applies; live checks on tpch.

## Proof of concept acceptance

1. The owner maps the tpch silver tables in prod with the agent and confirms their layers; each reaches at least 90% coverage and is certified by `glossary-certify`.
2. At least one term reaches an upstream table through propagation, at least one column is decided derivative with its evidence, and at least one column with several upstream columns gets a proposal.
3. Changing one term's description refreshes all its columns' descriptions in prod and, after `plan_copy_to_uat`, in uat.
4. No write happens without an approved change set, and OpenMetadata's history names the owner.
5. Asked by another product's owner to change a tpch core term, the agent refuses and proposes reuse (not enforced by OpenMetadata, GR-2).
6. Every skill answer in the acceptance runs has the four parts of FR-16, with the person's missing value access, where it applies, listed under `unknowns`.

## Open points, settled by trials before construction (done 2026-12-21: `../probes/probe-findings.md`; T-1, T-3, T-5, T-7 pass, T-2 pass for sign-in and identity, T-6 partly, T-4 fail, decided in `../probes/probe-decision-questions.md`)

| Trial | Question | If it fails |
|---|---|---|
| T-1 | Does OpenMetadata 2.1.1 ship an MCP server, with which tools (search, entity read, lineage, term create, entity patch) and transport? | Back to the owner: glossary-mcp takes the missing reads and writes too (Q3 option C) |
| T-2 | OAuth: can LibreChat sign a person in to OpenMetadata's MCP server and to glossary-mcp, and does OpenMetadata accept the Keycloak token as that person? (The StarRocks MCP server's Keycloak sign-in link is the precedent.) | Back to the owner (C3) |
| T-3 | Custom properties on glossary terms through the API, shown in the UI | Term tags for the type |
| T-4 | Do term owners restrict editing to them, with `lakehouse-glossary-owner` (`isOwner()`) and terms inheriting the glossary's owners? | Back to the owner (C4) |
| T-5 | Certification on tables in 2.1.1: which classification and levels, set through the API, by whom | Report only (Q8 option B) |
| T-6 | Do Spark column lineage edges keep OpenLineage transformation types in OpenMetadata? | Decide from profiles and code only |
| T-7 | Glossary term on a column and its description through one patch, by an owner and by a developer | As found |

## Extensions

Security Baseline: No. Property-based testing: Partial (PBT-02, 03, 07, 08, 09 enforced). Resiliency Baseline: No.
