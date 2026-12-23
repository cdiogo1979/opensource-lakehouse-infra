# Glossary Steward

Reference: a chat agent for data product owners. It keeps your product's glossary in OpenMetadata and maps every column of your tables to a glossary term, working as you, and writes only what you approve. It runs in the [LibreChat module](librechat.md), which covers starting it, sign-in, configuration and its other agent. Back to the [README](../../README.md).

The Glossary Steward is a model spec of the [LibreChat module](librechat.md) (Anthropic `claude-sonnet-5-5`), next to the [Lakehouse Data Agent](data-agent.md). It uses two MCP servers:

| Server | What it does | Writes |
|---|---|---|
| `openmetadata` ("OpenMetadata as you") | OpenMetadata's own MCP server: search, entity details, lineage, your user and teams; creating and patching terms and tables | Yes, and only the items of a change set you approved |
| `glossary` ("Glossary rules") | `glossary-mcp`: checks the glossary rules, scores coverage, proposes propagation along lineage and turns proposed changes into change sets. It also shows what depends on a term before you change it. Tools `table_overview`, `validate_table`, `validate_product`, `check_entity`, `compare_profiles`, `propagation_candidates`, `term_impact`, `plan_changes`, `plan_refresh_descriptions`, `plan_copy_to_uat`, `verify_changes`, `score`, `work_queue`, `delete_unused_term` | Only `delete_unused_term`: it deletes a term nothing depends on, as you, after you approved |

The rules themselves (term types, one term per column, coverage, certification) are in [OpenMetadata catalog: Glossary model](openmetadata.md).

## Before you start

- The platform runs the [OpenMetadata catalog](openmetadata.md) and the LibreChat module. Start OpenMetadata first: `start-librechat` then registers the Steward's two sign-in clients (one per server) with OpenMetadata, once. If OpenMetadata wasn't running, start it and run `./scripts/lakehouse.sh start-librechat` again. `librechat-status` shows one `glossary-steward sign-in` line per server.
- You are an owner of the product (team `<product>-owner` in OpenMetadata). Others can use the Steward too, but OpenMetadata lets them change only what their own roles allow.

## Use it

1. Open <http://127.0.0.1:3080>, sign in with Keycloak, and pick **Glossary Steward** in the model menu.
2. **Sign in to OpenMetadata** for each of the two servers when LibreChat asks (the server's sign-in button in the chat). OpenMetadata's sign-in page opens; with a Keycloak session already open, it returns at once. Tokens last 10 minutes and LibreChat refreshes them; each server has its own sign-in client, so one server's refresh doesn't sign the other out. If a refresh fails, sign in again.
3. Say hello or "Show my work queue". The Steward finds your products from your owner teams and shows, per product, the tables to work on first: tables to onboard, then tables just under 90% coverage, then columns one accepted propagation away. It offers to onboard (or map) the first table.
4. **Onboard each table first.** Before any column work, the Steward asks you, one question at a time, for the table's **layer** (Bronze, Silver or Gold; it proposes one from the name), its **lifecycle** (`Active`: in use; `EOL`: being retired, still served; `Obsolete`: no longer used; it never guesses this) and, in your own words, what the table holds and what it's for. It suggests a short wording for that description, and you confirm or edit it. All three go into one change set. The description gives the column proposals context, and you can ask later to enhance it. Tables are onboarded one at a time by default; say "onboard all tpch tables" for a batch.
5. **Active tables are the focus.** `EOL` and `Obsolete` tables are left out of the work queue, mapping, propagation, the scores and certification; the Steward names them in its analysis plan. Name such a table, or ask about retired tables, and it works on them.
6. **Confirm the glossary.** Before creating or changing terms, the Steward lists the glossaries you (or one of your teams) own or review, proposes the one of your product's domain, and asks you to confirm. New terms go there until you choose another.
7. Work through the skills:

| Skill | Ask for | What happens |
|---|---|---|
| Table onboarding | "Onboard `<table>`", "Onboard all tpch tables", "Enhance the description of `<table>`" | Asks for the layer, then the lifecycle, then the table's content and purpose; suggests the description's wording; one change set |
| Glossary terms | "Create a term Order Amount", "Draft a description for Order Status" | Looks for existing and duplicate terms first, gives each term its type (entity, identifier, attribute, code, measure, metric, technical) and what the type needs, drafts descriptions on request |
| Glossary management | "Improve the description of Customer Key", "Move Nation Key under Nation", "Replace Client ID by Customer Key", "Combine Buyer and Customer", "Split Address into Street and City", "Remove Old Code" | Shows the term's impact first, then asks your decisions one at a time and changes the glossary and your own columns in one change set ([Changing the glossary](#changing-the-glossary)) |
| Column mapping | "Map the columns of `<table>`" | Proposes a term (existing first, new ones flagged), or `NotRelevant` with a reason, or `Obsolete`, for each column, with evidence and a confidence; proposes the table's entity term; only for onboarded tables, with the table's description as context |
| Lineage propagation | "Propagate the terms of `<table>`" | Follows column lineage up and down; an identity or rename keeps the term, a cast, rescale or aggregation gets a derived term; only within your product |
| Glossary health | "How is tpch doing?" | Coverage, meaningful coverage and certification eligibility per table (onboarded and `Active` tables only), the gaps, the queue |

8. **Approve a change.** Nothing is written until you approve. A proposal ends in a preview (what changes, before and after) and the line `Approval code: 1a2b3c4d`. Reply `apply 1a2b3c4d` to apply it. Any other answer is not an approval. If a rule blocks the change (for example two columns with the same term), the preview has no code and explains the fix.
9. The Steward then writes the items as you, checks each one (`verify_changes`) and reports it as applied, missing or changed since the preview. Then it offers the next step: propagation, or copying the prod mapping to uat (`plan_copy_to_uat`).

Every answer has the same four parts, **Result**, **Analysis plan** (what it read and checked), **Unknowns** (what it couldn't decide or see) and **Recommendations**, followed by the same content as a JSON block.

## Changing the glossary

Every change to an existing term starts with its **impact** (`term_impact`): the columns mapped to it in prod and uat, per table, with the table's owners and whether it's yours; the tables using it as their entity term; its child terms, its relations and whether it's a core term; and what blocks the change. Then the Steward asks your decisions one at a time:

| Action | You decide | The change set |
|---|---|---|
| Improve a description | the new wording | the term's description and the description of your own columns mapped to it |
| Move | the new parent, in the same glossary (or the top level) | one change to the term; its columns keep it, and its child terms move with it |
| Replace (deprecate) | the term that stays | the old term deprecated with `replacedBy` the one that stays; your prod columns moved to it, with its description |
| Combine | the term that stays | the same, for each of the other terms |
| Split | the new terms, then for each of your columns its new term, or not relevant with a reason | the old term deprecated with `replacedBy` the new terms; each column moved as you chose |
| Remove | nothing, if nothing depends on the term | the term deleted; otherwise the Steward shows what depends on it and proposes a replace instead, or clearing what blocks first (a relation, child terms, mapped columns) |

- **New terms first.** A term that stays, or the terms of a split, must exist before the change that uses them: the Steward creates them in their own change set first.
- **Conflicts** block a change until you choose: two live columns of one table would end up on the same term (mark one `Obsolete` or not relevant, or don't combine), a split column without a new term, another product's core term.
- **Deprecated is set by OpenMetadata.** A replaced or split term gets the `replacedBy` relation; OpenMetadata's approval workflow then sets its status to Deprecated a few seconds later (only the workflow may change a term's status). To deprecate a term without moving columns, ask the Steward to deprecate it; do not add a `replacedBy` relation by hand.
- **Other owners' tables are never written.** Their columns stay on the old term, which stays deprecated, not deleted, until they remap. The Steward lists each owner with their tables and columns and offers a short message for you to send them.
- **uat follows** with `plan_copy_to_uat` for your tables after the prod change.
- **Removing a term goes through the Steward, never OpenMetadata's own screens.** OpenMetadata deletes a term in use without a warning and drops it from every column, and restoring the term doesn't bring the column tags back. The Steward's delete (`delete_unused_term`) checks the term again at that moment and deletes it only when nothing depends on it.

## Certification

The Steward shows which tables meet the certification rules but does not certify them: owners may not set certification in OpenMetadata. Ask the platform admin to run `./scripts/lakehouse.sh glossary-certify <product>` ([Certifying tables](openmetadata.md)). Only onboarded, `Active` tables are certified; `EOL` and `Obsolete` tables keep what they have unless the admin adds `--include-retired`.

## What it sees and sends

- It reads and writes as you: OpenMetadata applies your roles to every call. Data profiles and sample rows are used only when your product file's access levels let you see them. Otherwise the Steward says its proposals rest on names, types, metadata and lineage.
- Your messages, the metadata it reads, and the profiles and sample rows you may see go to the Anthropic API.

## Skills and tools

The Steward's instructions are skills, one Markdown file each in `infra/librechat/skills/glossary-steward/`, with every step of a process written in its file. They are joined in file-name order (numbers only put the contract and onboarding first) into the spec's `promptPrefix` ([LibreChat: How an agent is defined](librechat.md#how-an-agent-is-defined)).

| Skill file | Used when | Main tools |
|---|---|---|
| `00-contract.md` | always: who the Steward is, its two servers and their tools, the rules, the answer format (Result, Analysis plan, Unknowns, Recommendations, then the same as JSON), change sets and approval | all |
| `01-table-onboarding.md` | first on any table: layer, lifecycle and description, one question at a time; batch onboarding on request | `table_overview`, `plan_changes` |
| `column-mapping.md` | mapping a table's columns: a term, `NotRelevant` with a reason, or `Obsolete` per column, with evidence | `table_overview`, `validate_table`, `check_entity`, `plan_changes` |
| `glossary-health.md` | how a product stands, what to do next | `score`, `work_queue`, `validate_product` |
| `glossary-management.md` | changing existing terms: improve, move, replace, combine, split, remove | `term_impact`, `plan_changes`, `delete_unused_term` |
| `glossary-terms.md` | creating terms, synonyms, relations, a new term's description | `search_metadata`, `plan_changes` |
| `lineage-propagation.md` | carrying terms along column lineage | `propagation_candidates`, `compare_profiles`, `plan_changes` |

- **Rules in tools, words in the model**: `glossary-mcp` decides the glossary rules in code (one term per column, coverage, certification eligibility, conflicts) and turns proposed changes into change sets with versions and a digest. The Steward proposes terms, names and descriptions, and reports the tools' verdicts.
- **Writes**: change set items run through OpenMetadata's own `create_entity` and `patch_entity`, as you, one at a time. `verify_changes` then checks them. `glossary-mcp`'s only write, `delete_unused_term`, checks again that nothing depends on the term before deleting it.
- To change a skill or add one: [LibreChat: Changing an agent](librechat.md#changing-an-agent).

## Configuration

| What | Where |
|---|---|
| Instructions | `infra/librechat/skills/glossary-steward/*.md`: the shared contract (`00-contract.md`), then `01-table-onboarding.md` (the first step on any table), and one file per other skill. Every step of a skill is written in its file, so the process changes by editing the file. After editing, run `python3 scripts/setup/assemble-agent-instructions.py` (it writes the spec's `promptPrefix` in `infra/librechat/librechat.yaml`) and restart `librechat`. `--check` fails when the two differ; `tests/librechat/` runs it. |
| Servers and sign-in | `infra/librechat/librechat.yaml`: `mcpServers.openmetadata` and `mcpServers.glossary` (OAuth with `http://localhost:8585/mcp/authorize` and `http://openmetadata:8585/mcp/token`), and their entries in `mcpSettings.allowedDomains` |
| Sign-in clients | `.runtime/credentials/openmetadata-librechat-oauth-client.json`: one public client (no secret) per server, registered by `scripts/setup/register-openmetadata-mcp-client.py`; the ids reach LibreChat as `OPENMETADATA_MCP_CLIENT_ID` and `GLOSSARY_MCP_CLIENT_ID` (`not-registered` until registered). One client per server, because OpenMetadata revokes all of a client's refresh tokens for you on each refresh |
| Network | LibreChat and `glossary-mcp` join `openmetadata-web` |

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| The sign-in for `openmetadata` or `glossary` fails at once, or OpenMetadata says the client is unknown | No client, or it was registered with an OpenMetadata that has since been reset. Delete `.runtime/credentials/openmetadata-librechat-oauth-client.json`, make sure OpenMetadata runs, and run `./scripts/lakehouse.sh start-librechat`. |
| "OpenMetadata not reachable" | Start it: `./scripts/lakehouse.sh start-openmetadata`. |
| The Steward asks to sign in again in the middle of a chat | The token refresh failed. Use the sign-in button again. If it happens to one server every 10 minutes, both servers share one client: run `./scripts/lakehouse.sh start-librechat` so each gets its own. |
| A table you expect is missing from the queue or the score | Its lifecycle is `EOL` or `Obsolete` (see the notes in the analysis plan). Ask about retired tables, or change its lifecycle through onboarding. |
| The Steward won't map a table's columns yet | The table isn't onboarded: it asks for the layer, lifecycle and description first. |
| An item is reported `changed since preview` | Someone changed the term or table after the preview. Ask the Steward to plan again. |
| A change of another product's core term is blocked | Reuse the term as it is, or create a new term related to it. Only that product's owner changes it. |
