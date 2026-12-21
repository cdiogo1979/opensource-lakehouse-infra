# Component Methods

Signatures and inputs and outputs only; the rules behind them are designed in Functional Design. Names are fully qualified names (FQNs) as OpenMetadata gives them. Environments are `prod` and `uat`.

## Common result shape (C4)

Every glossary-mcp tool returns JSON:

```json
{"result": {}, "unknowns": ["..."], "notes": ["..."]}
```

`unknowns` lists what could not be read or decided and why (FR-16); `notes` lists facts the agent should pass on (for example "profile computed on a 10% sample"). The agent builds its own four-part answer (`result`, `analysis_plan`, `unknowns`, `recommendations`) and carries the tools' `unknowns` into it.

## C4 glossary-mcp tools

| Tool | Inputs | Result |
|---|---|---|
| `table_overview` | `table` | columns (name, type, description, term, status, profile summary, has lineage), table entity term, layer, coverage |
| `validate_table` | `table` | findings: rule (GR-3 to GR-9), columns, message; pass or fail per rule |
| `validate_product` | `product`, `environment` | findings per table, totals |
| `check_entity` | `table`, `entity_term` | verdict `holds`, `likely`, `fails`; identifier columns found; key uniqueness evidence (sample-based) |
| `compare_profiles` | `column_a`, `column_b` | verdict `same`, `derivative`, `undecided`; evidence (type, null ratio, distinct and unique counts, min, max, mean, sample overlap when visible) |
| `propagation_candidates` | `table`, `direction` (`up`, `down`, `both`), `depth` (1 to 3) | candidates: from column, to column, edge source (Spark, view), function, current terms, proposed term, verdict, conflicts; columns with several upstream columns |
| `plan_changes` | `changes`: list of `create_term`, `update_term`, `relate_terms`, `deprecate_term`, `map_column`, `unmap_column`, `set_column_status`, `set_table_entity`, `set_table_layer` | change set: items (kind, target, target version, before, after, the C3 call as `tool` and `arguments`, in order), findings that block it, `digest` |
| `plan_refresh_descriptions` | `term`, `environment` (`prod`, `uat`, `both`) | change set: one column description patch per column of the term that differs from the term's description |
| `plan_copy_to_uat` | `table` or `product` | change set: uat column terms, statuses, descriptions, table entity term and layer, where the same table and column exist in uat; unmatched columns in `unknowns` |
| `verify_changes` | `change_set` | per item: `applied`, `missing`, `changed since preview`; digest check |
| `score` | `product`, `environment` | per table: columns, mapped, not relevant, obsolete, unmapped, coverage, meaningful coverage, certification eligibility (`Gold`, `Silver`, none) with reasons, current certification and its expiry; product totals |
| `work_queue` | `product`, `environment`, `limit` | ordered items: table, what is missing, one-step actions (for example "3 columns one accepted propagation away") |

## C3 OpenMetadata MCP calls produced by `plan_changes`

| Change | Calls (in order) |
|---|---|
| `create_term` | `create_entity` (`glossaryTerm`: glossary, name, description, synonyms, parent, `extension` with `termType` and the rest); for typed relations a following `patch_entity` on `/relatedTerms` (T-3: create, then patch) |
| `update_term`, `relate_terms`, `deprecate_term` | `patch_entity` (`glossaryTerm`) |
| `map_column`, `unmap_column`, `set_column_status` | `patch_entity` (`table`): the column's tags (glossary label or `LakehouseColumnStatus` tag) and its description (GR-4), in one patch per table (T-7) |
| `set_table_entity`, `set_table_layer` | `patch_entity` (`table`): table-level glossary label, `LakehouseLayer` tag |

## C5 certify command

`glossary-certify(product, environment, dry_run) -> report`: per table the current and new certification and the reason; applies with `PATCH /v1/tables/{id}` `add` or `remove /certification` as admin.

## C2 assembler

`assemble(skill_dir) -> text` and `check(librechat_yaml, text) -> bool`; `--check` exits non-zero when out of step.

## C6 setup

`ensure_relation_types(settings) -> settings` (adds missing platform types, keeps others), `ensure_term_properties(type) -> patches`, `ensure_classifications() -> puts`: idempotent, run by the bootstrap and each access run.
