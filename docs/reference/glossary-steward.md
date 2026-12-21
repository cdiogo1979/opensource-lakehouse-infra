# Glossary Steward

Reference: a chat agent for data product owners. It keeps your product's glossary in OpenMetadata and maps every column of your tables to a glossary term, working as you, and writes only what you approve. Back to the [README](../../README.md).

The Glossary Steward is a second model spec in the [LibreChat module](librechat-agent.md) (Anthropic `claude-sonnet-5-5`), next to the Lakehouse Data Agent. It uses two MCP servers:

| Server | What it does | Writes |
|---|---|---|
| `openmetadata` ("OpenMetadata as you") | OpenMetadata's own MCP server: search, entity details, lineage, your user and teams; creating and patching terms and tables | Yes, and only the items of a change set you approved |
| `glossary` ("Glossary rules") | `glossary-mcp`: checks the glossary rules, scores coverage, proposes propagation along lineage and turns proposed changes into change sets. Tools `table_overview`, `validate_table`, `validate_product`, `check_entity`, `compare_profiles`, `propagation_candidates`, `plan_changes`, `plan_refresh_descriptions`, `plan_copy_to_uat`, `verify_changes`, `score`, `work_queue` | Never |

The rules themselves (term types, one term per column, coverage, certification) are in [OpenMetadata catalog: Glossary model](openmetadata.md).

## Before you start

- The platform runs the [OpenMetadata catalog](openmetadata.md) and the LibreChat module. Start OpenMetadata first: `start-librechat` then registers the Steward's sign-in client with OpenMetadata, once. If OpenMetadata wasn't running, start it and run `./scripts/lakehouse.sh start-librechat` again. `librechat-status` shows a `glossary-steward sign-in` line.
- You are an owner of the product (team `<product>-owner` in OpenMetadata). Others can use the Steward too, but OpenMetadata lets them change only what their own roles allow.

## Use it

1. Open <http://127.0.0.1:3080>, sign in with Keycloak, and pick **Glossary Steward** in the model menu.
2. **Sign in to OpenMetadata** for each of the two servers when LibreChat asks (the server's sign-in button in the chat). OpenMetadata's sign-in page opens; with a Keycloak session already open, it returns at once. Tokens last 10 minutes and LibreChat refreshes them; if a refresh fails, sign in again.
3. Say hello or "Show my work queue". The Steward finds your products from your owner teams and shows, per product, the tables to work on first (tables just under 90% coverage, then columns one accepted propagation away). It offers to map the first table.
4. Work through the skills:

| Skill | Ask for | What happens |
|---|---|---|
| Glossary terms | "Create a term Order Amount", "Deprecate Customer Key, replaced by Customer ID", "Draft a description for Order Status" | Looks for existing and duplicate terms first, gives each term its type (entity, identifier, attribute, code, measure, metric, technical) and what the type needs, drafts descriptions on request |
| Column mapping | "Map the columns of `<table>`" | Proposes a term (existing first, new ones flagged), or `NotRelevant` with a reason, or `Obsolete`, for each column, with evidence and a confidence; proposes the table's entity term and confirms its layer |
| Lineage propagation | "Propagate the terms of `<table>`" | Follows column lineage up and down; an identity or rename keeps the term, a cast, rescale or aggregation gets a derived term; only within your product |
| Glossary health | "How is tpch doing?" | Coverage, meaningful coverage and certification eligibility per table, the gaps, the queue |

5. **Approve a change.** Nothing is written until you approve. A proposal ends in a preview (what changes, before and after) and the line `Approval code: 1a2b3c4d`. Reply `apply 1a2b3c4d` to apply it. Any other answer is not an approval. If a rule blocks the change (for example two columns with the same term), the preview has no code and explains the fix.
6. The Steward then writes the items as you, checks each one (`verify_changes`) and reports it as applied, missing or changed since the preview. Then it offers the next step: propagation, or copying the prod mapping to uat (`plan_copy_to_uat`).

Every answer has the same four parts, **Result**, **Analysis plan** (what it read and checked), **Unknowns** (what it couldn't decide or see) and **Recommendations**, followed by the same content as a JSON block.

## Certification

The Steward shows which tables meet the certification rules but does not certify them: owners may not set certification in OpenMetadata. Ask the platform admin to run `./scripts/lakehouse.sh glossary-certify <product>` ([Certifying tables](openmetadata.md)).

## What it sees and sends

- It reads and writes as you: OpenMetadata applies your roles to every call. Data profiles and sample rows are used only when your product file's access levels let you see them. Otherwise the Steward says its proposals rest on names, types, metadata and lineage.
- Your messages, the metadata it reads, and the profiles and sample rows you may see go to the Anthropic API.

## Configuration

| What | Where |
|---|---|
| Instructions | `infra/librechat/skills/glossary-steward/*.md`: the shared contract (`00-contract.md`) and one file per skill. After editing, run `python3 scripts/setup/assemble-agent-instructions.py` (it writes the spec's `promptPrefix` in `infra/librechat/librechat.yaml`) and restart `librechat`. `--check` fails when the two differ; `tests/librechat/` runs it. |
| Servers and sign-in | `infra/librechat/librechat.yaml`: `mcpServers.openmetadata` and `mcpServers.glossary` (OAuth with `http://localhost:8585/mcp/authorize` and `http://openmetadata:8585/mcp/token`), and their entries in `mcpSettings.allowedDomains` |
| Sign-in client | `.runtime/credentials/openmetadata-librechat-oauth-client.json`: a public client (no secret) registered by `scripts/setup/register-openmetadata-mcp-client.py`; its id reaches LibreChat as `OPENMETADATA_MCP_CLIENT_ID` (`not-registered` until it is registered) |
| Network | LibreChat and `glossary-mcp` join `openmetadata-web` |

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| The sign-in for `openmetadata` or `glossary` fails at once, or OpenMetadata says the client is unknown | No client, or it was registered with an OpenMetadata that has since been reset. Delete `.runtime/credentials/openmetadata-librechat-oauth-client.json`, make sure OpenMetadata runs, and run `./scripts/lakehouse.sh start-librechat`. |
| "OpenMetadata not reachable" | Start it: `./scripts/lakehouse.sh start-openmetadata`. |
| The Steward asks to sign in again in the middle of a chat | The token refresh failed. Use the sign-in button again. |
| An item is reported `changed since preview` | Someone changed the term or table after the preview. Ask the Steward to plan again. |
| A change of another product's core term is blocked | Reuse the term as it is, or create a new term related to it. Only that product's owner changes it. |
