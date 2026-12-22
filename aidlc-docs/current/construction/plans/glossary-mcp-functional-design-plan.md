# Functional Design Plan: unit 2 `glossary-mcp`

Unit: `../../inception/application-design/unit-of-work.md` (C4, C5, the compose service). Requirements: GR-3 to GR-9, FR-2 to FR-13, FR-16, NFR-1 to NFR-3, NFR-5. Canonical baseline: `aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/openmetadata-catalog.md` gets the certification part; the new canonical file `functional-design/glossary-stewardship.md` (execution-plan inventory, CREATE) gets the rest at closure.

## Context read
- Tools and results: `../../inception/application-design/component-methods.md`; the probes: profiles on a 10% sample (distinct and unique counts approximate), Spark column edges `DIRECT IDENTITY`, view and MV edges without a function (SQL needed), Iceberg `_file` and `_pos` listed as columns, column term and description in one table patch (T-7), certification only as a bot (T-5), typed relations by create then patch (T-3).
- Unit 1 objects by name: relation types, `termType`, `coreOf`, `defaultAggregation`, `formula`, `allowedValues`, `LakehouseColumnStatus`, `LakehouseLayer`.

## Steps
- [x] Domain entities: table, column, term, edge, profile, finding, change set item, score
- [x] Business logic per tool (inputs, reads, decisions, result, `unknowns`)
- [x] Business rules: GR-3 to GR-9 as checks, same-or-derivative decision, entity check, scoring and eligibility, change set build, verification, uat copy, certification
- [x] Error handling: a read the person may not do, missing profiles, stale previews, OpenMetadata down
- [x] Testable properties (PBT-01 advisory; PBT-02/03/07/08/09 enforced in code)

## Questions

### Q1 Iceberg metadata columns (`_file`, `_pos`)
OpenMetadata lists them as columns of every silver table (13 columns on `tpch_orders`, 2 of them metadata). How do they count for coverage (GR-8)?
A) Left out of coverage altogether, by name, and listed in `notes`
B) Counted like any column: the owner marks them NotRelevant once
[Answer]: A (left out of coverage by name, listed in `notes`)

### Q2 Same or derivative from profiles (GR-7, NFR-1)
When the edge itself does not decide (no Spark identity, no plain rename in the view SQL), how does `compare_profiles` decide?
A) Fixed rules: `same` when the type family matches, null ratio within 5 points, distinct ratio within 10%, and min and max equal (within the sample); `derivative` when the type family differs or the value range shifts; `undecided` otherwise or without profiles. Tolerances are constants in code
B) No verdict: the tool returns the evidence only and the agent decides
[Answer]: A (fixed rules, tolerances as constants)

### Q3 Certification that no longer holds (C5)
When `glossary-certify` finds a certified table no longer eligible (for example coverage fell below 90%):
A) Lower or remove it at once (Gold → Silver, Silver → none)
B) Leave it until it expires (up to 30 days), and report it
[Answer]: Other: "there is no downgrading from gold to silver. These a fixed "layer" classifications. For now we can assume that either a table is certified or not . so if it fails the certification rules it will not be certified until the underlying chnages make the tests pass. In the future other rules will be added for the certification process, but for now lets keep it simple"

### Q4 Rollup test for an entity table (GR-6)
How does `check_entity` decide "not a rollup of another table"?
A) A rollup when an upstream column edge is an aggregation (the view SQL has `GROUP BY` or an aggregate on a mapped column) or when the table's row count is below the upstream's while the identifier is not unique upstream; otherwise not a rollup
B) Only from the SQL: `GROUP BY` in the defining SQL; tables without SQL (Spark) are not rollups
[Answer]: A (SQL and row counts)

### Clarification C1 (from Q3): which tag means certified
Certification is on or off; Bronze, Silver and Gold are layers (`LakehouseLayer`), not levels. A table failing the rules is not certified until it passes again (`glossary-certify` removes it at the next run).
A) New tag `Certification.Certified` in OpenMetadata's classification, added by unit 1; the setting and 30-day validity stay; if OpenMetadata refuses a tag in its system classification, fall back to B
B) Own classification `LakehouseCertification.Certified` and `assetCertificationSettings` pointed to it
C) Reuse `Certification.Gold`
[Answer]: A (asked through the wizard 2026-12-21)

Consequence: GR-8 and FR-12 updated in `../../inception/requirements/requirements.md`; unit 1 adds the tag (a change to unit 1, separate commit).

## Amendment: change request 2026-12-22 (table onboarding, active focus)

### CR-Q1 Should glossary-mcp refuse column work on a table that is not onboarded?
A) Tool refuses: `plan_changes` blocks column work on a table not onboarded (recommended)
B) Skill only: the order lives in the skill files; `plan_changes` accepts column work on any table

[Answer]: B

### CR-Q2 How are EOL and Obsolete tables brought into product-wide tools?
A) `include_retired` flag: product-wide tools leave them out (listed in notes) unless `include_retired=true`; single-table tools always work, with a lifecycle note (recommended)
B) Named tables only, no flag

[Answer]: A

### CR-Q3 Must a table be onboarded and Active to be eligible for certification?
A) Yes (recommended)
B) No, coverage rules only

[Answer]: A

### CR-Q4 Checks on the table description
A) Non-empty (blank blocks), warn when longer than 600 characters (recommended)
B) Non-empty only

[Answer]: A

### Steps
- [x] Domain entities: table lifecycle, description, onboarded, retired; change kinds `set_table_lifecycle`, `set_table_description`; queue item kind `onboard`.
- [x] Business rules: BR-7a onboarding state, BR-7b retired tables, BR-11, BR-13, BR-14, BR-18, BR-20 to BR-22 amended; testable properties added.
- [x] Business logic model: `table_overview` onboarding block, `include_retired` parameters, onboarding flow, `glossary-certify --include-retired`.
- [x] Infrastructure design: unchanged (no new service, dependency or network).

## Amendment: change request 2026-12-22 (glossary management with mapping impact, GR-11, FR-22, FR-23)

Trial T-8 (`../../inception/probes/probe-findings.md`): a move is one `patch_entity` on the term's `/parent` (columns follow); `GET /v1/glossaryTerms/{id}/assets` lists a term's columns; OpenMetadata's MCP server has no delete, and OpenMetadata's own delete of a term in use silently drops its column tags.

### GM-Q1 How is an unused term deleted (OpenMetadata's MCP server cannot)?
A) glossary-mcp gets one guarded write tool, `delete_unused_term`, run as the person after an approved change set: it re-checks the impact at that moment and hard-deletes only a term with no columns, no child terms and no term relating to it; BR-24 gains this one exception (recommended)
B) glossary-mcp stays read-only: `term_impact` confirms the term can be deleted, and the Steward tells the owner to delete it in OpenMetadata's UI (OpenMetadata itself does not check)
C) No delete: removing a term means deprecating it

[Answer]: A (asked through the wizard 2026-12-22)

### GM-Q2 Where does `term_impact` read the term's columns from?
A) OpenMetadata's term assets (`/assets`), which cover every product and environment, plus each table's owner from the table (recommended)
B) Only the caller's product tables (prod and uat)

[Answer]: A (asked through the wizard 2026-12-22)

### GM-Q3 A split where the owner has not assigned every column to a new term
A) Block: every column of the owner's tables must be assigned (recommended)
B) Warn: unassigned columns stay on the deprecated term

[Answer]: Other: "every column should either be assigned to a term or set to non relevant by the owner". Read as A, widened: block until each of the owner's columns is assigned to one of the new terms or marked not relevant (with a reason) by the owner

### GM-Q4 A replace or combine that would put two live columns of one table on the same term (GR-5)
A) Block that table's moves with a finding naming both columns; the owner decides (mark one obsolete or not relevant, or keep the terms apart) and the agent replans (recommended)
B) Warn only

[Answer]: A (asked through the wizard 2026-12-22)

### Steps
- [x] Domain entities: Term impact, Conflict, change kinds `move_term`, `replace_term`, `split_term`, `delete_term`; name paths follow a move (T-8).
- [x] Business rules: BR-25 to BR-32 (impact, own tables only, move, replace and combine, one live term, split, delete, guarded delete); BR-24 amended (one write); testable properties added.
- [x] Business logic model: `term_impact`, `delete_unused_term`, `plan_changes` with the new kinds and conflicts, flow 3a, error case.
- [x] Infrastructure design: unchanged (same service; the delete runs with the caller's token like every read).
