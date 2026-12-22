# Business Logic Model: `glossary-mcp` and `glossary-certify`

## Shape
- Stateless (Application Design Q3 A): each tool call reads OpenMetadata as the caller, computes with the pure modules and returns an envelope `{"result", "unknowns", "notes"}`. Nothing is kept between calls; change sets travel through the agent.
- Modules: `server` (MCP tools, OAuth protected-resource document, Host guard, token from the request), `om_client` (REST as the caller), `catalog`, `rules`, `evidence`, `scoring`, `changes` (pure), `envelope`.
- Code generation step 1 is the token trial: an OpenMetadata MCP OAuth token used on `/api/v1` as the person. If OpenMetadata refuses it, construction stops for a decision (gate).

## Tools
| Tool | Reads | Logic | Result and unknowns |
|---|---|---|---|
| `table_overview(table)` | table, its terms, profile, lineage presence | catalog; BR-1, BR-2, BR-7; coverage BR-19 | columns with state and term, entity term, onboarding (layer and proposal, lifecycle, description, `onboarded`, `missing`; BR-7a), coverage; a retired table → note (BR-7b); no value access → unknown |
| `validate_table(table)` | table, terms | BR-2 to BR-5, BR-8 on current terms; BR-6 when an entity term is set | findings, pass/fail per rule |
| `validate_product(product, environment, include_retired=false)` | product tables (tags) | `validate_table` per table | per table and totals |
| `check_entity(table, entity_term)` | table, terms, profile, sample, upstream lineage, view SQL | BR-6 | verdict, identifier columns, evidence; sample-based uniqueness → note |
| `compare_profiles(column_a, column_b)` | both profiles | BR-10 | verdict and evidence |
| `propagation_candidates(table, direction, depth, include_retired=false)` | column lineage to depth, the tables reached, their terms, profiles where needed | BR-9 to BR-12 | candidates, multi-source columns, conflicts; other products in notes |
| `term_impact(term)` (GR-11) | the term (children, relations, extension), its assets, the tables named (owners, tags) | BR-25 | columns by table with environment, product, owners and `own`; children; relations; coreOf; `can_delete` and reasons; unreadable assets as unknowns |
| `plan_changes(changes)` | targets (versions), the terms named, the caller | BR-8, BR-13 to BR-16, BR-17; for `move_term`, `replace_term`, `split_term`, `delete_term` the impact (BR-25) and BR-26 to BR-31 | change set or blocking findings; conflicts (`other_owner`, `one_live_term`, `core`, `dangling_relation`, `unassigned`) |
| `plan_refresh_descriptions(term, environment)` | the term, tables with columns mapped to it (search by tag) | BR-15 | change set |
| `plan_copy_to_uat(table or product, include_retired=false)` | prod and uat tables | BR-18 | change set; unmatched columns as unknowns |
| `delete_unused_term(term, version)` (the one write, BR-24) | the term's impact, as the caller | BR-32 | deleted, or refused with the reasons |
| `verify_changes(change_set)` | targets | BR-17 | per item status; digest check |
| `score(product, environment, include_retired=false)` | product tables, terms, profiles for entity tables | BR-19, BR-20, BR-6 | per table and totals, certification and expiry |
| `work_queue(product, environment, limit, include_retired=false)` | as `score`, plus lineage for one-step propagation counts | BR-21 | ordered items |

## glossary-certify
`./scripts/lakehouse.sh glossary-certify <product> [--env prod|uat] [--include-retired] [--dry-run]`: admin token (as `openmetadata-status`), the same `catalog`, `rules`, `scoring` code (imported from `infra/glossary-mcp/`), plan BR-22, print per table (certified now, eligible, action, reason), apply with `PATCH /v1/tables/{id}` (`add`/`replace` or `remove /certification`), list expiries within 7 days.

## Flows
0. **Onboard a table** (skill `table-onboarding`, change request 2026-12-22): `table_overview` → the agent asks the owner for layer (with the proposal), lifecycle and a short description, then recommends wording → `plan_changes` (`set_table_layer`, `set_table_lifecycle`, `set_table_description`) → owner approves → apply → `verify_changes`. The skills run it before any column work on the table.
1. **Map a table** (skill `column-mapping`, onboarded tables; the table's description is context for the proposals): `table_overview` → the agent proposes terms (OpenMetadata MCP search) → `plan_changes` → owner approves the preview → the agent runs the items through OpenMetadata's MCP server → `verify_changes`.
2. **Propagate** (skill `lineage-propagation`): `propagation_candidates` → owner accepts some → `plan_changes` → apply → verify.
3. **Term work** (skill `glossary-terms`): `plan_changes` with `create_term`/`update_term`/...; a description change brings its refresh items.
3a. **Change the glossary** (skill `glossary-management`, GR-11): `term_impact` → the agent shows the impact and asks the owner's decisions one at a time (the term that stays, each split column's new term or not relevant, how to resolve each `one_live_term` conflict) → `plan_changes` (`update_term`, `move_term`, `replace_term`, `split_term`, `delete_term`) → owner approves → the agent runs the items (OpenMetadata MCP; `delete_unused_term` for a delete) → `verify_changes` → `plan_copy_to_uat` for the own tables touched; `other_owner` conflicts are listed with the owners to contact.
4. **Health** (skill `glossary-health`): `score` → `work_queue`; certification by an admin with `glossary-certify`.

## Error handling
| Case | Behaviour |
|---|---|
| No token or a token OpenMetadata refuses (401) | MCP error 401 with the protected-resource metadata, so LibreChat signs in again |
| 403 on profile or sample | unknown, the tool continues (BR-23) |
| 403 on other reads | error result naming the object |
| Object not found (404) | blocking finding in a plan; error result elsewhere |
| OpenMetadata down or search backend down | error result "OpenMetadata not reachable" / "search unavailable" (OpenSearch OOM risk) |
| A target changed after preview | `verify_changes` says `changed since preview`; the agent plans again |
| `delete_unused_term` finds the term in use or changed | refuses, deletes nothing; the agent plans again (BR-32) |
| Lineage deeper than `depth` or cycles | stop at `depth`; each column visited once |
