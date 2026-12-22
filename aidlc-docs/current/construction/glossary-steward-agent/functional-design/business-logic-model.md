# Business Logic Model: `glossary-steward-agent`

## Shape
One LibreChat model spec (`glossary-steward`) whose instructions are the five skills plus the shared contract (C1 A: no subagent). Two MCP servers: `openmetadata` (OpenMetadata's own, reads and the only writes) and `glossary` (glossary-mcp, rules and change sets). Both sign in with OpenMetadata's OAuth: the person signs in once per server; the second is quick while the Keycloak session lasts.

## Skills
| Skill | Starts when | Flow (tools) | Ends with |
|---|---|---|---|
| `table-onboarding` (change request 2026-12-22) | the first step on any table: the owner names a table that is not onboarded, picks an `onboard` item from the queue, or asks to onboard (a table or, on request, a batch) | `table_overview` (onboarding block); ask layer (proposal, reason) → lifecycle → content and purpose, one at a time (AR-16); recommend the description's wording; `plan_changes` with `set_table_layer`, `set_table_lifecycle`, `set_table_description`; later, enhance the description on request (AR-19) | a preview; after apply, `verify_changes`, then offer the column mapping (Active) or the next table to onboard |
| `glossary-terms` | the owner asks to create, change, deprecate, split or merge a term, or for a description | search existing terms (`search_metadata`, `get_entity_details`), find duplicates and core terms; draft (description from the columns that would use it, sample rows when visible, the glossary); `plan_changes` with `create_term`/`update_term`/`relate_terms`/`deprecate_term` | a preview with an approval code |
| `column-mapping` | the owner names an onboarded table, or picks an `improve` item from the queue | `table_overview` (not onboarded → `table-onboarding` first, AR-15); the table's description as context; for each unmapped counted column: candidate terms (search, existing terms, names, types, profile, Spark code where relevant) with evidence and confidence; NotRelevant (with reason) or Obsolete proposals; entity term (`check_entity`); `plan_changes` | a preview; after apply, `verify_changes`, then offer propagation and the uat copy |
| `lineage-propagation` | after a mapping is applied, or on request | `propagation_candidates` (both, depth 1, then 2 on request); `compare_profiles` for undecided edges; multi-source columns get the real upstream column or a new derived term; `plan_changes` for the accepted ones | a preview |
| `glossary-health` | the owner asks how a product stands, or the conversation names nothing (AR-7) | `score`, `work_queue` (`onboard` items first; retired tables left out unless asked, AR-18); explain gaps; eligibility (onboarded and `Active` needed); certification by an admin (AR-12) | the queue and the next step |

## Apply protocol
1. A planning tool returns a change set → the agent shows the preview (items: target, before → after; findings) and `Approval code: <digest[:8]>`.
2. The person replies `apply <code>` → the agent calls, in order, `openmetadata.<item.tool>(item.arguments)` for each item. On an error it stops and reports which items ran.
3. The agent calls `glossary.verify_changes(change_set)` and reports per item; offers the next step (propagation, uat copy, the queue).

## Deploy (C2, C7)
- `scripts/setup/assemble-agent-instructions.py` writes the assembled text into the model spec's `promptPrefix` in `librechat.yaml` (a marked block, edited in place so the file's inode stays: single-file bind mount); `--check` for the test and CI.
- `start-librechat`: before starting, if OpenMetadata answers, register the missing client of each server (`POST /mcp/register`, that server's redirect URI) and save the ids (AR-14); `prepare-librechat.py` writes `OPENMETADATA_MCP_CLIENT_ID` and `GLOSSARY_MCP_CLIENT_ID` into `librechat.env`; each server in `librechat.yaml` refers to its own (change request 2026-12-22).
- Compose: LibreChat joins `openmetadata-web`; `mcpSettings.allowedDomains` adds `http://openmetadata:8585`, `http://localhost:8585`, `http://glossary-mcp:8000`.
- Docs: a reference page `docs/reference/glossary-steward.md` (journey, tools, approval, certification), the data product owner journey, the components page, README index, change log.

## Error handling
| Case | Behaviour |
|---|---|
| OpenMetadata down | glossary tools answer "not reachable"; the agent says so; the data agent is unaffected |
| Sign-in expired (600 s tokens) | LibreChat refreshes with the refresh token; each server has its own client, so one server's refresh does not revoke the other's (FR-20, change request 2026-12-22); if a refresh fails, the person signs in again (AR-9) |
| A write fails midway | stop, report the items that ran, `verify_changes`, offer to plan again |
| A blocked change set | show the findings, propose fixes; nothing to approve |
