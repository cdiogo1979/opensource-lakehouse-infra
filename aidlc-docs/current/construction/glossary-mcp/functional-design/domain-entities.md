# Domain Entities: `glossary-mcp` (and `glossary-certify`)

Pure objects built by `catalog` from OpenMetadata JSON; every rule works on them (NFR-1). Names are OpenMetadata FQNs.

| Entity | Fields | From |
|---|---|---|
| **Table** | fqn, id, version, kind (table, view, materialized view), environment and product (tags `LakehouseEnvironment.*`, `LakehouseProduct.*`), columns, entity term (a table-level `Glossary` label), layer (`LakehouseLayer.*`, 0 or 1), lifecycle (`LakehouseLifecycle.*`: `Active`, `EOL`, `Obsolete`, 0 or 1), description, certification (tag, applied and expiry dates), view SQL when present | `/v1/tables/name/{fqn}?fields=columns,tags,certification,extension` |
| **Column** | name, index, data type, type family, description, terms (column `Glossary` labels), status (`NotRelevant`, `Obsolete`, none), counted (false for Iceberg `_file`, `_pos`) | table columns |
| **Onboarding** (change request 2026-12-22) | layer, layer proposal (BR-7), lifecycle, description, `onboarded` (layer, lifecycle and a non-blank description all set), `missing` (the ones not set), `retired` (lifecycle `EOL` or `Obsolete`) | derived from Table |
| **Column state** | `mapped`, `not_relevant`, `obsolete`, `unmapped`; `invalid` when a column has a term and a status, or two terms | derived |
| **Term** | fqn, id, version, glossary, name, description, termType, coreOf, defaultAggregation, formula, allowedValues, relations (type, other term), entityStatus (`Deprecated` = deprecated) | `/v1/glossaryTerms/name/{fqn}?fields=relatedTerms,extension` |
| **Edge** | from column, to column, source (`SparkLineage`, `ViewLineage`), OpenLineage type when Spark (`DIRECT IDENTITY`, `DIRECT TRANSFORMATION`, `DIRECT AGGREGATION`, `INDIRECT *`), SQL when a view | `/v1/lineage/table/name/{fqn}` (column lineage) |
| **Profile** | row count, per column: null proportion, distinct count, unique count, min, max, mean; `sampled` (OpenMetadata's 10% sample) | `/v1/tables/{fqn}/tableProfile/latest?includeColumnProfile=true` |
| **Sample** | column values (first rows) | `/v1/tables/{id}/sampleData` |
| **Caller** | user name, teams (product owner teams `<product>-owner`) | `/v1/users/loggedInUser?fields=teams` |
| **Finding** | rule (GR-3 to GR-9, GR-2), severity (`block`, `warn`), table, columns, message | `rules` |
| **Edge verdict** | `same`, `derivative`, `undecided`, with the basis (`spark`, `sql`, `profile`) and evidence | `evidence` |
| **Candidate** | from column, to column, edge, verdict, current term of the target, proposed term (existing or new derived), conflicts, other upstream columns | `evidence` |
| **Change** (input) | kind (`create_term`, `update_term`, `relate_terms`, `deprecate_term`, `map_column`, `unmap_column`, `set_column_status`, `set_table_entity`, `set_table_layer`, `set_table_lifecycle`, `set_table_description` (change request 2026-12-22); `move_term`, `replace_term`, `split_term`, `delete_term` (glossary management, GR-11)) and its fields | the agent |
| **Term impact** (GR-11) | term, glossary, coreOf, deprecated; columns mapped to it (table, column, environment, product, table owners, `own` = the caller is an owner of the table), from the term's assets; child terms; relations (type, other term; OpenMetadata keeps them on both terms with the inverse type); `can_delete` with the reasons when not; `unknowns` for assets the caller cannot read | `/v1/glossaryTerms/{id}/assets`, `/v1/glossaryTerms/name/{fqn}?fields=children,relatedTerms,extension`, the tables named |
| **Conflict** (GR-11, FR-23) | a finding of a glossary management change: `other_owner` (a column of a table the caller does not own: not written, owner to contact), `one_live_term` (BR-5 after the moves), `core` (BR-8), `dangling_relation` (a term relating to a term being deleted), `unassigned` (a split column without a new term or not relevant) | `changes` |
| **Change set** | items (kind, target fqn, target version, before, after, `tool`, `arguments`), blocking findings, digest (SHA-256 of the canonical JSON of the items) | `changes` |
| **Item verification** | `applied`, `missing`, `changed since preview` | `changes` |
| **Table score** | lifecycle, onboarded, counted, mapped, not relevant, obsolete, unmapped, coverage, meaningful coverage, eligible (bool) with reasons, certified (bool), expiry | `scoring` |
| **Queue item** | kind (`onboard` or `improve`, change request 2026-12-22), table, gap, next actions, order key | `scoring` |
| **Envelope** | `result`, `unknowns`, `notes` | `envelope` |

## Relationships
- A table has columns; a column has 0..1 terms (more is `invalid`); a table has 0..1 entity terms, 0..1 layers and 0..1 lifecycles; a table without a lifecycle counts as `Active` (GR-10).
- Terms relate by typed relations (unit 1): identifier `identifies` entity, measure `measureOf` entity, deprecated `replacedBy` term(s), derived `calculatedFrom` source term(s).
- Edges link columns across tables; a column with two or more upstream edges is **multi-source**.
- A change set targets terms and tables; each item carries the version it was planned against.
- A term's name path is its glossary, its parents and its name: moving a term changes the name path of the term and of its children, and OpenMetadata moves their column tags with them (T-8).
