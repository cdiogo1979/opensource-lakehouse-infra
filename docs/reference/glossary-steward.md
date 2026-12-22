# Glossary Steward

Reference: a chat agent for data product owners. It keeps your product's glossary in OpenMetadata and maps every column of your tables to a glossary term, working as you, and writes only what you approve. Back to the [README](../../README.md).

The Glossary Steward is a second model spec in the [LibreChat module](librechat-agent.md) (Anthropic `claude-sonnet-5-5`), next to the Lakehouse Data Agent. It uses two MCP servers:

| Server | What it does | Writes |
|---|---|---|
| `openmetadata` ("OpenMetadata as you") | OpenMetadata's own MCP server: search, entity details, lineage, your user and teams; creating and patching terms and tables | Yes, and only the items of a change set you approved |
| `glossary` ("Glossary rules") | `glossary-mcp`: checks the glossary rules, scores coverage, proposes propagation along lineage and turns proposed changes into change sets. Tools `table_overview`, `validate_table`, `validate_product`, `check_entity`, `compare_profiles`, `propagation_candidates`, `plan_changes`, `plan_refresh_descriptions`, `plan_copy_to_uat`, `verify_changes`, `score`, `work_queue` | Never |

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
| Glossary terms | "Create a term Order Amount", "Deprecate Customer Key, replaced by Customer ID", "Draft a description for Order Status" | Looks for existing and duplicate terms first, gives each term its type (entity, identifier, attribute, code, measure, metric, technical) and what the type needs, drafts descriptions on request |
| Column mapping | "Map the columns of `<table>`" | Proposes a term (existing first, new ones flagged), or `NotRelevant` with a reason, or `Obsolete`, for each column, with evidence and a confidence; proposes the table's entity term; only for onboarded tables, with the table's description as context |
| Lineage propagation | "Propagate the terms of `<table>`" | Follows column lineage up and down; an identity or rename keeps the term, a cast, rescale or aggregation gets a derived term; only within your product |
| Glossary health | "How is tpch doing?" | Coverage, meaningful coverage and certification eligibility per table (onboarded and `Active` tables only), the gaps, the queue |

8. **Approve a change.** Nothing is written until you approve. A proposal ends in a preview (what changes, before and after) and the line `Approval code: 1a2b3c4d`. Reply `apply 1a2b3c4d` to apply it. Any other answer is not an approval. If a rule blocks the change (for example two columns with the same term), the preview has no code and explains the fix.
9. The Steward then writes the items as you, checks each one (`verify_changes`) and reports it as applied, missing or changed since the preview. Then it offers the next step: propagation, or copying the prod mapping to uat (`plan_copy_to_uat`).

Every answer has the same four parts, **Result**, **Analysis plan** (what it read and checked), **Unknowns** (what it couldn't decide or see) and **Recommendations**, followed by the same content as a JSON block.

## Certification

The Steward shows which tables meet the certification rules but does not certify them: owners may not set certification in OpenMetadata. Ask the platform admin to run `./scripts/lakehouse.sh glossary-certify <product>` ([Certifying tables](openmetadata.md)). Only onboarded, `Active` tables are certified; `EOL` and `Obsolete` tables keep what they have unless the admin adds `--include-retired`.

## What it sees and sends

- It reads and writes as you: OpenMetadata applies your roles to every call. Data profiles and sample rows are used only when your product file's access levels let you see them. Otherwise the Steward says its proposals rest on names, types, metadata and lineage.
- Your messages, the metadata it reads, and the profiles and sample rows you may see go to the Anthropic API.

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
