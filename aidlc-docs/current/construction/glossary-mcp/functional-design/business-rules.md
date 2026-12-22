# Business Rules: `glossary-mcp` and `glossary-certify`

Constants live in code (`rules.py`, `evidence.py`, `scoring.py`); the same OpenMetadata state gives the same results (NFR-1).

## Columns and tables
- **BR-1 Counted columns**: every column except Iceberg's metadata columns `_file` and `_pos` (by name, unit 2 Q1); those are listed in `notes`.
- **BR-2 Column state (GR-3)**: one `Glossary` label → `mapped`; tag `NotRelevant` → `not_relevant`; tag `Obsolete` → `obsolete`; none → `unmapped`. A term and a status together, or two terms → `invalid`, finding `block`. An `Obsolete` column may also keep its term (GR-5 exception): state `obsolete`.
- **BR-3 Not-relevant reason**: a `not_relevant` column's description starts with `Not relevant:`; otherwise finding `warn`.
- **BR-4 Descriptions follow terms (GR-4)**: a `mapped` column whose description differs from its term's → finding `warn` and a refresh item.
- **BR-5 One live term per table (GR-5)**: two or more counted columns, none `obsolete`, with the same term → finding `block`.
- **BR-6 Entity table (GR-6)**: `check_entity(table, entity_term)`:
  1. identifier columns: columns mapped to terms that `identifies` the entity term; none → `fails`;
  2. unique: with a profile, every identifier column's `uniqueCount` equals the profiled row count, or the combined key's sample rows are distinct → `likely` (profiles are a 10% sample, so never more than likely); not unique in the sample → `fails`; no profile or no value access → `likely` with an unknown;
  3. not a rollup (unit 2 Q4): a rollup when an upstream edge aggregates (Spark `DIRECT AGGREGATION`, or the view SQL has `GROUP BY` or an aggregate on a mapped column) or the row count is below the upstream table's while the identifier is not unique upstream → `fails`;
  4. verdict `holds` when 1 to 3 pass with SQL or Spark evidence for 3, `likely` when 2 or 3 rest on missing data, else `fails`.
- **BR-7 Layer proposal (GR-9)**: name contains `_brz` or `bronze` → Bronze; view, materialized view or name starting `mv_` → Gold; otherwise Silver. A proposal only; the owner confirms (`set_table_layer`). A table with two layer tags is impossible (mutually exclusive, unit 1).
- **BR-7a Onboarding state (GR-9, change request 2026-12-22)**: `onboarded` when the table has a layer, a lifecycle and a description that is not blank; `missing` lists the others. The lifecycle is never proposed (the owner states it); the existing description is shown as it is. glossary-mcp only reports the state: the order (onboard first, then column work) is kept by the skills (CR-Q1 B), and `plan_changes` accepts column work on any table.
- **BR-7b Retired tables (GR-10, change request 2026-12-22)**: `retired` = lifecycle `EOL` or `Obsolete`; no lifecycle counts as `Active`. Product-wide tools (`validate_product`, `propagation_candidates` targets, `plan_copy_to_uat` for a product, `score`, `work_queue`, `glossary-certify`) leave retired tables out and list them in `notes` ("left out, retired: <tables>"), unless `include_retired=true` (CR-Q2 A; the agent sets it only when the owner asks); included, each carries its lifecycle. Single-table tools (`table_overview`, `validate_table`, `check_entity`, `plan_changes`, `plan_copy_to_uat` for a table) always work; for a retired table the result has the note "lifecycle <EOL|Obsolete>: not in focus".
- **BR-8 Core terms (GR-2)**: changing (`update_term`, `relate_terms`, `deprecate_term`) a term whose `coreOf` is a product the caller is not owner of (`<product>-owner` team) → finding `block` with a reuse note. A label only: OpenMetadata would accept the write.

## Same or derivative (GR-7, unit 2 Q2)
- **BR-9 Edge first**: Spark `DIRECT IDENTITY` → `same`; Spark `DIRECT TRANSFORMATION` or `DIRECT AGGREGATION` → `derivative`; Spark `INDIRECT *` (filters, joins) are not value edges and are skipped. A view column that is a plain column reference or alias in the SQL → `same`; a function, cast, arithmetic or aggregate on it → `derivative`.
- **BR-10 Profiles when the edge does not decide**: type families integer, decimal, string, temporal, boolean, other.
  - `same` when the families match, null proportions differ by at most 0.05, the downstream min and max lie within the upstream range, and the downstream distinct count is at most 1.10 × the upstream's (filters keep a subset);
  - `derivative` when the families differ, the range lies outside the upstream range, or the distinct count grows by more than 10%;
  - `undecided` when either profile or a needed statistic is missing; the reason goes to `unknowns`.
- **BR-11 Propagation (GR-7)**: from a mapped column, follow value edges up and down to `depth` (1 to 3). `same` → propose the same term; `derivative` → propose a new term derived from the source (`calculatedFrom`), named from the target column, with the type of the source (a measure stays a measure); `undecided` → no proposal, evidence only. Targets in another product, or in a retired table without `include_retired` (BR-7b), are listed in `notes` only. A target already mapped to another term → conflict, no proposal. A proposal that would break BR-5 in the target table → conflict.
- **BR-12 Multi-source columns**: a column with two or more upstream value edges: if exactly one edge is `same`, propose that one as the real upstream column; otherwise propose a new derived term `calculatedFrom` all upstream terms.

## Change sets (FR-3, FR-7, NFR-2)
- **BR-13 Complete changes**: `create_term` needs a name, a description and `termType`; `identifier` needs an `identifies` entity term; `measure` needs `measureOf` and `defaultAggregation`; `metric` needs `formula` and `calculatedFrom`; `code` needs `allowedValues`. `set_table_lifecycle` needs `Active`, `EOL` or `Obsolete`; `set_table_layer` needs `Bronze`, `Silver` or `Gold`; `set_table_description` needs a text that is not blank, and a text longer than 600 characters gives a `warn` finding ("meant to be short; enhance later", CR-Q4 A). Missing or invalid → finding `block`.
- **BR-14 Calls**: one OpenMetadata MCP call per term change (`create_entity`, then `patch_entity` for typed relations, T-3); one `patch_entity` per table, with all its column and table changes in that set, in the order given; `set_table_layer` and `set_table_lifecycle` replace the table's tag of that classification, `set_table_description` sets the table's description. Mapping a column replaces its glossary label and sets its description to the term's (GR-4); `set_column_status` removes the term, sets the tag and, for `NotRelevant`, the description `Not relevant: <reason>`; `unmap_column` removes the label and the description.
- **BR-15 Description refresh**: a change of a term's description adds, in the same set, one table patch per table whose mapped columns differ (`plan_refresh_descriptions`).
- **BR-16 Block before offer**: a change set with any `block` finding (BR-2, BR-5, BR-8, BR-13, a term or table not found) is returned with its findings and no items to run.
- **BR-17 Version and digest**: each item records the target's version at planning; the digest covers the items. `verify_changes` recomputes the digest (mismatch → the set was edited: reject), then per item: `after` holds → `applied`; `before` holds → `missing` (run again: re-runnable); neither → `changed since preview` (plan again).
- **BR-18 Copy to uat (FR-10)**: the prod table's uat counterpart by the platform's environment naming (service `starrocks_uat`, uat catalog and schema); per column of the same name: term, status, description; the table's entity term, layer, lifecycle and description; columns missing in uat → `unknowns`. Prod terms are shared (one glossary per domain).

## Glossary management (GR-11, FR-22, FR-23, change request 2026-12-22)
- **BR-25 Impact (GM-Q2 A)**: `term_impact(term)` reads the term's assets (every product and environment) and each table's owners; a column is `own` when the caller is an owner of its table (directly or through a team). Assets the caller cannot read are `unknowns` and make `can_delete` false. `can_delete` is true only with no columns in any environment, no child terms and no relations.
- **BR-26 Own tables only (Q3 A)**: the column moves of a glossary management change are planned only for the caller's own prod tables (uat follows through `plan_copy_to_uat`, BR-18). Columns of other owners' tables give a `warn` conflict `other_owner` (table, columns, owners) and are not written; the old term is then deprecated, never deleted. A description change (BR-15) refreshes only the caller's own tables, the others are `other_owner` conflicts.
- **BR-27 Move (Q4 B)**: `move_term(term, parent)`: `parent` is a term of the same glossary, or the glossary itself for the top level. Block when the parent is in another glossary, is the term or one of its children, already has a child of that name, or BR-8 applies. One `patch_entity` on the term (`/parent`, T-8); `before` and `after` are the name paths; the columns keep the term (no table patch). A set with a `move_term` has no other change on the moved term or its children (block: "plan the move on its own").
- **BR-28 Replace and combine (Q2 A)**: `replace_term(terms, by)`: each term in `terms` is deprecated with `replacedBy` `by` (`by` exists: a new term is created in an earlier change set, since a relation needs its id); in one table patch per own table, every column on a replaced term is mapped to `by` and gets `by`'s description (GR-4). Combine is `replace_term` with two or more terms. Block when `by` is in `terms`, or BR-8 applies to a replaced term.
- **BR-29 One live term after the moves (GM-Q4 A)**: when the moves put two live columns of one table on `by`, that table's moves are blocked with a `one_live_term` conflict naming both columns; the owner decides (one column obsolete or not relevant, or not combining) and the agent plans again.
- **BR-30 Split (GM-Q3, widened)**: `split_term(term, into, assignments)`: the term is deprecated with `replacedBy` every term in `into` (existing terms, created in an earlier change set if new); `assignments` gives, for each column of the caller's own tables on the term, one term of `into` or `not_relevant` with a reason (BR-3). A column without an assignment blocks (`unassigned`); an assignment to a term outside `into` blocks.
- **BR-31 Delete (GM-Q1 A)**: `delete_term(term)` plans one item whose tool is glossary-mcp's `delete_unused_term`, not OpenMetadata's MCP server (it has no delete, T-8). Block unless `can_delete` (BR-25) holds, listing what depends on it (`dangling_relation` for each relation, the columns, the children); then the agent proposes `replace_term` or deprecation instead, or clearing a relation first with `unrelate_terms` (term, type, other; OpenMetadata removes the inverse on the other term too). BR-8 applies.
- **BR-32 Guarded delete**: `delete_unused_term(term, version)` reads the term's impact again as the caller at the moment of the call and hard-deletes (`hardDelete=true`, `recursive=false`) only when `can_delete` holds and the term's version is the planned one; otherwise it refuses with the reasons and deletes nothing (OpenMetadata itself would drop the column tags, T-8). `verify_changes`: term absent → `applied`; present at the planned version → `missing`.

## Score and certification (GR-8, unit 2 Q3 and C1)
- **BR-19 Coverage** = (mapped + not relevant + obsolete) ÷ counted; **meaningful** = mapped ÷ (counted − not relevant − obsolete), "n/a" when the denominator is 0.
- **BR-20 Eligible** when the table is onboarded and its lifecycle is `Active` (CR-Q3 A), coverage ≥ 0.90, no BR-2 or BR-5 finding, and, with an entity term, `check_entity` is `holds` or `likely`. One level: certified or not.
- **BR-21 Queue**: first `onboard` items, tables not onboarded, by fully qualified name; then `improve` items, tables not eligible, coverage closest below 0.90 first; then by the number of columns one `same` propagation away; limit given.
- **BR-22 glossary-certify** (as a platform admin, by hand): eligible and not certified → set `Certification.Certified`; certified and not eligible → remove at once; certified and eligible with expiry within 7 days → set again (renew). Retired tables are left as they are and reported, unless `--include-retired`: then a certified retired table is not eligible (BR-20) and its certification is removed. `--dry-run` prints the same plan. Bronze, Silver and Gold are never set (layers only).

## Access (FR-2, FR-9, NFR-3)
- **BR-23 As the caller**: every read uses the caller's token; a 403 on profile or sample → `unknowns` ("no value access to <table> in <env>"), the tool goes on from metadata and lineage; a 403 elsewhere → error result.
- **BR-24 No writes**: glossary-mcp never sends a write to OpenMetadata, with one exception: `delete_unused_term` (BR-32, GM-Q1 A), as the caller, after the owner approved its change set. `glossary-certify` writes only certification.

## Testable properties (PBT-01 advisory; PBT-02/03/07/08/09 enforced in code)
| Module | Property | Category |
|---|---|---|
| `catalog` | table JSON → Table → the column patch it implies → applied to the JSON → Table: same column states | Round-trip (PBT-02) |
| `scoring` | 0 ≤ meaningful, coverage ≤ 1; coverage counts each counted column once; adding a status to an unmapped column never lowers coverage | Invariant (PBT-03) |
| `scoring` | eligibility depends only on counted columns: adding `_file`/`_pos` changes nothing | Invariant |
| `rules` | BR-5 finding ⇔ a brute-force pairwise check finds two live columns with one term | Oracle |
| `changes` | verifying a change set against the state after applying its items gives `applied` for all; against the state before, `missing` for all | Round-trip |
| `changes` | applying a set's items twice gives the same state as once | Idempotence (NFR-2) |
| `changes` | digest is stable under JSON key order and changes when any item changes | Invariant |
| `evidence` | `compare_profiles(a, a)` is `same` for any complete profile; swapping families gives `derivative` | Invariant |
| `changes` | a set with a `block` finding has no items | Invariant |
| `catalog` | `onboarded` ⇔ layer, lifecycle and non-blank description are all set | Oracle (change request 2026-12-22) |
| `scoring` | without `include_retired`, no retired table is in the score totals or the queue; marking a table retired never adds a queue item | Invariant (change request 2026-12-22) |
| `scoring` | in the queue every `onboard` item comes before every `improve` item | Invariant (change request 2026-12-22) |
| `scoring` | a table not onboarded or not `Active` is never eligible | Invariant (change request 2026-12-22) |
| `changes` | after the items of a `replace_term` set are applied, no own column is on a replaced term, and every replaced term is deprecated with `replacedBy` `by` | Invariant (GR-11) |
| `changes` | a `split_term` set has items only when every own column on the term has an assignment in `into` or `not_relevant` | Invariant (GR-11) |
| `changes` | `delete_term` has an item ⇔ the impact has no columns, children or relations (brute-force check over the generated state) | Oracle (GR-11) |
| `changes` | `move_term` within one glossary: the planned name paths of the term and its children are the new parent's path plus their names; moving back gives the original paths | Round-trip (GR-11) |
| `changes` | no glossary management set writes a table that is not the caller's own | Invariant (GR-11) |
| `changes` | `set_table_description` with a blank text always blocks; applying a lifecycle change then planning it again gives a set whose item is already `applied` | Invariant, round-trip (change request 2026-12-22) |
