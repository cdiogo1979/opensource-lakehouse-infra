# LibreChat: the agent host

Reference: how the LibreChat module hosts the platform's chat agents. It covers what it runs, how an agent is defined (model spec, instructions, MCP servers and tools), how agents act as you, what keeps them safe, and how to start, configure, change and troubleshoot the module. Back to the [README](../../README.md).

LibreChat v0.8.9 is an optional Compose module (`compose.librechat.yml`, profile `librechat`). `start` never starts it. It runs at <http://127.0.0.1:3080>, where you sign in with Keycloak and pick an agent in the model menu. It uses about 1.75 GiB while running.

## The agents it hosts

| | [Lakehouse Data Agent](data-agent.md) | [Glossary Steward](glossary-steward.md) |
|---|---|---|
| For | anyone with access to a product's data | data product owners (others may use it within their own roles) |
| Does | answers questions with SQL written from the products' semantic models and run in StarRocks | onboards tables, builds the domain's glossary in OpenMetadata, maps columns to terms, propagates terms along lineage, scores coverage, changes terms with their impact on the mapped columns |
| Model | Anthropic `claude-sonnet-5-5` | Anthropic `claude-sonnet-5-5` |
| Instructions | eight rules written in `librechat.yaml` | skill files in `infra/librechat/skills/glossary-steward/`, assembled into `librechat.yaml` |
| MCP servers | `semantic-models`, `starrocks` | `openmetadata`, `glossary` |
| Acts as | you in StarRocks (a Keycloak sign-in from the chat) | you in OpenMetadata (an OpenMetadata sign-in per server) |
| Writes | never: one read statement at a time | only the items of a change set you approved with `apply <code>`, then verified |
| Needs | StarRocks | OpenMetadata, which must also be running when `start-librechat` runs |

## Start, use, stop

1. **Once: the Anthropic API key.** Put your key in `.runtime/credentials/anthropic-api-key`, one line, readable only by you:

   ```sh
   umask 077 && printf '%s\n' '<your key>' > .runtime/credentials/anthropic-api-key
   ```

2. **Start it** on a running platform with StarRocks enabled (and OpenMetadata, for the Glossary Steward):

   ```sh
   ./scripts/lakehouse.sh start-librechat    # builds the images the first time
   ./scripts/lakehouse.sh librechat-status
   ```

   - The first start after an upgrade recreates Keycloak and the StarRocks FE once, so that they join the module's networks and the FE gets its OAuth2 settings. StarRocks queries pause for about a minute while this happens.
   - With OpenMetadata running, `start-librechat` also registers the Glossary Steward's sign-in clients, once.

3. **Use it.** Open <http://127.0.0.1:3080>: always `127.0.0.1`, not `localhost`, because the sign-in cookies belong to that host. Sign in with your usual Keycloak user, pick an agent, and use a starter or ask. Each agent's page says how to work with it.

4. **Stop it** when you don't need it:

   ```sh
   ./scripts/lakehouse.sh stop-librechat     # conversations and model copies are kept
   ```

   `./scripts/lakehouse.sh stop` stops it too, before StarRocks and Keycloak.

## How an agent is defined

Each agent is a **model spec** in `infra/librechat/librechat.yaml` (`modelSpecs.list`). LibreChat runs it as an ephemeral agent: there is no agent record in its database.

- `preset.endpoint` and `preset.model`: Anthropic and the model;
- `preset.promptPrefix`: the instructions. The Data Agent's are written there. The Glossary Steward's come from its skill files, joined in file-name order under `## Skill: <name>` headings by `scripts/setup/assemble-agent-instructions.py`;
- `mcpServers`: the MCP servers whose tools the agent gets. Each spec names only its own;
- `conversation_starters`: the buttons on an empty chat.

`modelSpecs.enforce: true` limits people to these specs: no other model, preset, agent builder or parameter change. The Data Agent is the default.

The interface is trimmed to the specs: no model select, parameters, presets, prompts, agent builder, marketplace, MCP management, code, web or file search. MCP *use* stays on for everyone, because LibreChat loads a spec's MCP tools only for roles that may use MCP.

## MCP servers and tools

| Server (in `librechat.yaml`) | Used by | What it is | Tools | Sign-in | Reaches |
|---|---|---|---|---|---|
| `semantic-models` | Data Agent | `semantic-models-mcp`, built here (`infra/semantic-models-mcp/`) | `list_models`, `describe_model` | none: it serves models, not data | the product repositories on GitHub, read only |
| `starrocks` | Data Agent | `starrocks-mcp`, built here (`infra/starrocks-mcp/`) | `oauth2_login`, `oauth2_logout`, `read_query`, `table_overview`, `db_summary`, `set_session_db` | your Keycloak login to StarRocks (OAuth2), started from the chat | StarRocks only |
| `openmetadata` | Glossary Steward | OpenMetadata 2.1.1's own MCP server (`/mcp`) | 17, including `search_metadata`, `get_entity_details`, `get_entity_lineage`, `get_user_context` (reads) and `create_entity`, `patch_entity` (writes) | OpenMetadata OAuth through LibreChat | OpenMetadata |
| `glossary` | Glossary Steward | `glossary-mcp`, built here (`infra/glossary-mcp/`) | `table_overview`, `validate_table`, `validate_product`, `check_entity`, `compare_profiles`, `propagation_candidates`, `term_impact`, `plan_changes`, `plan_refresh_descriptions`, `plan_copy_to_uat`, `verify_changes`, `score`, `work_queue`, `delete_unused_term` | the same OpenMetadata sign-in, with its own client | OpenMetadata's API, with your token |

**Allow-list**: LibreChat refuses MCP servers on private addresses unless `mcpSettings.allowedDomains` lists them. It lists exactly the four servers (`semantic-models-mcp:8000`, `starrocks-mcp:8000`, `glossary-mcp:8000`, `openmetadata:8585`) plus OpenMetadata's sign-in address (`localhost:8585`). A new server must be added there too, or LibreChat refuses it with "Domain ... is not allowed".

## Signing in as you

- **LibreChat**: Keycloak client `librechat` (confidential, PKCE). Every realm user may sign in, and LibreChat's username is your Keycloak username (`preferred_username`).
  - LibreChat reaches Keycloak at its browser address, `keycloak.localhost`, through network `librechat-identity`.
  - The image carries a small patch so LibreChat accepts that plain-HTTP issuer; a LibreChat upgrade that changes the patched code fails the build.
- **StarRocks** (Data Agent): on the first query of a chat session, the agent shows a Keycloak link from `oauth2_login`. After that, StarRocks runs every query with your own roles. Details: [Data Agent — How access works](data-agent.md#how-access-works).
- **OpenMetadata** (Glossary Steward): each of its two servers shows a sign-in button the first time. OpenMetadata then applies your roles to every call; tokens last 10 minutes, and LibreChat refreshes them. Each server has its own OAuth client, because OpenMetadata revokes all of a client's refresh tokens for you on each refresh: with a shared client, one server's refresh would sign the other out. Details: [Glossary Steward — Configuration](glossary-steward.md#configuration).

## What keeps the agents safe

- **Your roles, not the agent's**: no agent has an identity of its own in StarRocks or OpenMetadata. It can't see or change more than you can, and data profiles and sample rows follow your data access.
- **Read only, or approve first**: the Data Agent's server accepts one read statement at a time. The Glossary Steward writes only after `apply <code>` matches its preview's approval code; a blocked change set has no code. The glossary rules are decided in `glossary-mcp`'s code, not by the model.
- **Fixed servers**: the allow-list above, and no MCP management in the interface, so people can't add servers.
- **Tool boundaries are the servers'**: LibreChat 0.8.9's tool filters apply to built-in tools, not MCP tools, so an agent gets every tool of its servers. The StarRocks server keeps only read tools itself. The Steward also gets OpenMetadata tools its skills don't use; its instructions limit writes to change set items, and OpenMetadata's roles limit what any call can do.
- **What leaves the platform**: your messages and what the agents read go to the Anthropic API. For the Data Agent that is the semantic models, the SQL and the rows it reads. For the Steward it is the metadata, plus the profiles and sample rows you may see.

## Configuration

| What | Where |
|---|---|
| Agents (model specs), MCP servers, allow-list, trimmed interface | `infra/librechat/librechat.yaml` (read-only mount; restart `librechat` after a change) |
| Glossary Steward skills | `infra/librechat/skills/glossary-steward/*.md` ([Glossary Steward — Skills and tools](glossary-steward.md#skills-and-tools)) |
| Port, subnet | `.env`: `LIBRECHAT_HOST_PORT` (3080), `STARROCKS_AGENT_SUBNET` (a /8, /16 or /24) |
| Memory limits | `LIBRECHAT_MEMORY_LIMIT` 640m, `LIBRECHAT_MONGODB_MEMORY_LIMIT` 384m, `SEMANTIC_MODELS_MCP_MEMORY_LIMIT` 256m, `STARROCKS_MCP_MEMORY_LIMIT` 256m, `GLOSSARY_MCP_MEMORY_LIMIT` 256m |
| Secrets | `.runtime/container-mounts/librechat.env` (0600), written by `scripts/setup/prepare-librechat.py` from `.runtime/credentials/` (LibreChat keys, the `librechat` client secret, the Anthropic key); never printed |
| Images | `local/lakehouse-librechat:v0.8.9` (upstream, pinned, plus the issuer patch), `local/lakehouse-semantic-models-mcp:1.0.0`, `local/lakehouse-starrocks-mcp:058051b` (the StarRocks MCP server at that commit, with the read-only launcher), `local/lakehouse-glossary-mcp:1.0.0`, `mongo:8.0.20` |
| Networks | `librechat` (internal), `librechat-egress` (LibreChat and the model server: Anthropic, GitHub), `librechat-identity` (Keycloak), `starrocks-agent` (only `starrocks-mcp`), `openmetadata-web` (LibreChat and `glossary-mcp`) |

**Data**: conversations are in volume `librechat-mongodb`. `./scripts/lakehouse.sh reset` deletes the module's volumes and networks with the rest.

## Changing an agent

| Change | Where | Then |
|---|---|---|
| A Glossary Steward skill (a step, a question, a rule), or a new skill | its file in `infra/librechat/skills/glossary-steward/` (a new skill is a new `.md` file; only the first two files are numbered, to come first) | `python3 scripts/setup/assemble-agent-instructions.py`, then restart `librechat`. `--check`, run by `tests/librechat/`, fails when `librechat.yaml` wasn't updated; the tests also check that every skill is assembled once and names only real tools |
| The Data Agent's rules | its `promptPrefix` in `librechat.yaml` | restart `librechat` (it reads the file only at start) |
| A tool | the server's code (`infra/semantic-models-mcp/`, `infra/starrocks-mcp/`, `infra/glossary-mcp/`) | rebuild with `start-librechat`; mention the tool in the rules or skill that should use it |
| A starter | the spec's `conversation_starters` | restart `librechat` |
| A new agent | a new entry in `modelSpecs.list`, with its own `mcpServers` | restart `librechat`; add a page for it next to the two agent pages |
| A new MCP server | `mcpServers`, `mcpSettings.allowedDomains`, the spec's `mcpServers`, and a service in `compose.librechat.yml` | `start-librechat` |

Tests: `tests/librechat/` (the config against LibreChat's schema, specs, starters, skill assembly and tool names). Each server has its own tests: `scripts/verify/semantic-models-mcp-tests.sh`, `scripts/verify/starrocks-mcp-tests.sh` and `scripts/verify/glossary-mcp-tests.sh` run them in the servers' images. Design records: `aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/librechat-data-agent.md` and `glossary-stewardship.md`.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `start-librechat` says the Anthropic key is missing | Create `.runtime/credentials/anthropic-api-key` (step 1). |
| `start-librechat` says `keycloak` or `starrocks-fe` is not healthy | Start the platform first: `./scripts/lakehouse.sh start`. |
| Sign-in loops back to the LibreChat login | You opened `localhost:3080`; use `http://127.0.0.1:3080`. |
| An agent never answers | No Anthropic API credit, or LibreChat can't reach the API; `docker logs lakehouse-local-librechat-1` shows the error. The MCP servers keep working. |
| An agent has no tools ("none are available") | The server is missing from `mcpSettings.allowedDomains`, or the person's role has lost MCP use. |
| An agent's own problems | [Data Agent — Troubleshooting](data-agent.md#troubleshooting), [Glossary Steward](glossary-steward.md). |
