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
- **BR-8 Core terms (GR-2)**: changing (`update_term`, `relate_terms`, `deprecate_term`) a term whose `coreOf` is a product the caller is not owner of (`<product>-owner` team) → finding `block` with a reuse note. A label only: OpenMetadata would accept the write.

## Same or derivative (GR-7, unit 2 Q2)
- **BR-9 Edge first**: Spark `DIRECT IDENTITY` → `same`; Spark `DIRECT TRANSFORMATION` or `DIRECT AGGREGATION` → `derivative`; Spark `INDIRECT *` (filters, joins) are not value edges and are skipped. A view column that is a plain column reference or alias in the SQL → `same`; a function, cast, arithmetic or aggregate on it → `derivative`.
- **BR-10 Profiles when the edge does not decide**: type families integer, decimal, string, temporal, boolean, other.
  - `same` when the families match, null proportions differ by at most 0.05, the downstream min and max lie within the upstream range, and the downstream distinct count is at most 1.10 × the upstream's (filters keep a subset);
  - `derivative` when the families differ, the range lies outside the upstream range, or the distinct count grows by more than 10%;
  - `undecided` when either profile or a needed statistic is missing; the reason goes to `unknowns`.
- **BR-11 Propagation (GR-7)**: from a mapped column, follow value edges up and down to `depth` (1 to 3). `same` → propose the same term; `derivative` → propose a new term derived from the source (`calculatedFrom`), named from the target column, with the type of the source (a measure stays a measure); `undecided` → no proposal, evidence only. Targets in another product are listed in `notes` only. A target already mapped to another term → conflict, no proposal. A proposal that would break BR-5 in the target table → conflict.
- **BR-12 Multi-source columns**: a column with two or more upstream value edges: if exactly one edge is `same`, propose that one as the real upstream column; otherwise propose a new derived term `calculatedFrom` all upstream terms.

## Change sets (FR-3, FR-7, NFR-2)
- **BR-13 Complete changes**: `create_term` needs a name, a description and `termType`; `identifier` needs an `identifies` entity term; `measure` needs `measureOf` and `defaultAggregation`; `metric` needs `formula` and `calculatedFrom`; `code` needs `allowedValues`. Missing → finding `block`.
- **BR-14 Calls**: one OpenMetadata MCP call per term change (`create_entity`, then `patch_entity` for typed relations, T-3); one `patch_entity` per table, with all its column and table changes in that set, in the order given. Mapping a column replaces its glossary label and sets its description to the term's (GR-4); `set_column_status` removes the term, sets the tag and, for `NotRelevant`, the description `Not relevant: <reason>`; `unmap_column` removes the label and the description.
- **BR-15 Description refresh**: a change of a term's description adds, in the same set, one table patch per table whose mapped columns differ (`plan_refresh_descriptions`).
- **BR-16 Block before offer**: a change set with any `block` finding (BR-2, BR-5, BR-8, BR-13, a term or table not found) is returned with its findings and no items to run.
- **BR-17 Version and digest**: each item records the target's version at planning; the digest covers the items. `verify_changes` recomputes the digest (mismatch → the set was edited: reject), then per item: `after` holds → `applied`; `before` holds → `missing` (run again: re-runnable); neither → `changed since preview` (plan again).
- **BR-18 Copy to uat (FR-10)**: the prod table's uat counterpart by the platform's environment naming (service `starrocks_uat`, uat catalog and schema); per column of the same name: term, status, description; the table's entity term and layer; columns missing in uat → `unknowns`. Prod terms are shared (one glossary per domain).

## Score and certification (GR-8, unit 2 Q3 and C1)
- **BR-19 Coverage** = (mapped + not relevant + obsolete) ÷ counted; **meaningful** = mapped ÷ (counted − not relevant − obsolete), "n/a" when the denominator is 0.
- **BR-20 Eligible** when coverage ≥ 0.90, no BR-2 or BR-5 finding, and, with an entity term, `check_entity` is `holds` or `likely`. One level: certified or not.
- **BR-21 Queue**: tables not eligible, coverage closest below 0.90 first; then by the number of columns one `same` propagation away; limit given.
- **BR-22 glossary-certify** (as a platform admin, by hand): eligible and not certified → set `Certification.Certified`; certified and not eligible → remove at once; certified and eligible with expiry within 7 days → set again (renew). `--dry-run` prints the same plan. Bronze, Silver and Gold are never set (layers only).

## Access (FR-2, FR-9, NFR-3)
- **BR-23 As the caller**: every read uses the caller's token; a 403 on profile or sample → `unknowns` ("no value access to <table> in <env>"), the tool goes on from metadata and lineage; a 403 elsewhere → error result.
- **BR-24 No writes**: glossary-mcp never sends a write to OpenMetadata; only `glossary-certify` writes, and only certification.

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
