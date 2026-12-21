# LibreChat data agent

Reference: a chat agent that answers questions about the data products with SQL it writes from their semantic models and runs in StarRocks as you. Back to the [README](../../README.md).

The agent is LibreChat with one model spec, **Lakehouse Data Agent** (Anthropic `claude-sonnet-5-5`), and two MCP servers:

| Server | What it does | Reaches |
|---|---|---|
| `semantic-models` | Serves each data product's semantic models (`semantic_models/**/*.yml` in the product repository, Apache Ossie format): datasets, fields, joins, metrics, instructions and known-good SQL, with table names rewritten to the chosen environment. Tools `list_models` and `describe_model`. | The product repositories on GitHub (read only); no database |
| `starrocks` | Runs one read statement at a time in StarRocks as the person in the chat, with their own roles. Tools `oauth2_login`, `oauth2_logout`, `read_query`, `table_overview`, `db_summary`, `set_session_db`. | StarRocks only, from the agent subnet |

It is a separate module: `start` never starts it, and it uses about 1.5 GiB while running.

## Start, use, stop

1. **Once: the Anthropic API key.** Put your key in `.runtime/credentials/anthropic-api-key`, one line, readable only by you:

   ```sh
   umask 077 && printf '%s\n' '<your key>' > .runtime/credentials/anthropic-api-key
   ```

2. **Start it** on a running platform with StarRocks enabled:

   ```sh
   ./scripts/lakehouse.sh start-librechat    # builds the images the first time
   ./scripts/lakehouse.sh librechat-status
   ```

   The first start after an upgrade recreates Keycloak and the StarRocks FE once, so that they join the module's networks and the FE gets its OAuth2 settings. StarRocks queries pause for about a minute while this happens.

3. **Use it.** Open <http://127.0.0.1:3080> (always `127.0.0.1`, not `localhost`: the sign-in cookies belong to that host). You are sent to Keycloak; sign in with your usual user. Then ask, for example, "Revenue per customer region and order year in uat".
   - The agent reads the models first, then writes and runs the SQL, and answers with the result and the SQL it ran.
   - It uses **uat** unless you ask for **prod**. Analysts have no uat access by default ([access levels](data-products.md#access-levels)), so they should ask for prod.
   - **First query of a chat session**: StarRocks asks you to sign in. The agent shows a Keycloak link; open it, sign in (usually no password prompt, since you are already signed in), close the tab, and tell the agent to go on. The sign-in lasts while you keep using it, and ends after an hour idle.
   - "Access denied" means your roles don't allow that table or environment: the agent says so and doesn't work around it.

4. **Stop it** when you don't need it:

   ```sh
   ./scripts/lakehouse.sh stop-librechat     # conversations and model copies are kept
   ```

   `./scripts/lakehouse.sh stop` stops it too, before StarRocks and Keycloak.

## How access works

- **Sign-in to LibreChat**: Keycloak client `librechat`. Every realm user may sign in. LibreChat's username is your Keycloak username (`preferred_username`).
- **Queries run as you**: each person has an **agent login** in StarRocks, `'<name>'@'10.250.250.%'` `IDENTIFIED WITH authentication_oauth2`, with the same roles as their own user. The StarRocks MCP server is the only container on network `starrocks-agent` (subnet `STARROCKS_AGENT_SUBNET`, default `10.250.250.0/24`), so only it uses these logins. Your password logins from other hosts are unchanged.
  - LibreChat sends your username in header `X-Lakehouse-User`, and the server signs in only that user. StarRocks then checks that the Keycloak sign-in (client `starrocks-oauth2`, audience checked) is yours: another person can't complete your link.
  - The user sync creates, updates and drops agent logins together with the people's users ([StarRocks — Users](starrocks.md#users)); product writers get none.
- **Read only, twice over**: StarRocks privileges are the boundary. In addition, the server keeps only the read tools, and `read_query` refuses anything but one `SELECT`, `WITH`, `SHOW`, `DESCRIBE` or `EXPLAIN` statement, including `INTO OUTFILE`. It returns at most 500 rows (`STARROCKS_MCP_MAX_ROWS`).
- **What the model provider sees**: your questions, the semantic models, the SQL and the rows the agent reads go to the Anthropic API.
- **In the catalog**: when OpenMetadata runs, its daily `agents` task shows the agent, its two MCP servers with their tools, and its models ([OpenMetadata — AI agents and MCP servers](openmetadata.md#ai-agents-and-mcp-servers)). It reads `librechat.yaml` and lists the servers' tools without signing anyone in. Your questions, the SQL, the results and the agent's instructions never go to the catalog.

## The semantic models

- **Where they come from**: for each product with a `repo` in its product file, the model server keeps a shallow copy of `semantic_models/` from the uat and prod branches. It refreshes them every 15 minutes (`SEMANTIC_MODELS_REFRESH_SECONDS`) in volume `semantic-models-cache`. A failed refresh keeps the last good copy, and `list_models` shows the error. Merging a model change to a branch reaches the agent within a refresh.
- **Environment names**: models name production objects (`lakehouse.default_lh.tpch_orders`, `default_catalog.default_lh.<mv>`). For uat the server rewrites them to the product's uat names (`lakehouse_uat.default_lhuat...`), from the product file.
- **Invalid files** are listed by `list_models` with the reason and left out. A model name defined in two files is refused in both.

## Configuration

| What | Where |
|---|---|
| Agent instructions, MCP servers and their allow-list (`mcpSettings.allowedDomains`), trimmed interface | `infra/librechat/librechat.yaml` (read-only mount; restart `librechat` after a change). A new MCP server must also be added to the allow-list, or LibreChat refuses it with "Domain ... is not allowed" |
| Port, subnet | `.env`: `LIBRECHAT_HOST_PORT` (3080), `STARROCKS_AGENT_SUBNET` (a /8, /16 or /24) |
| Memory limits | `LIBRECHAT_MEMORY_LIMIT` 640m, `LIBRECHAT_MONGODB_MEMORY_LIMIT` 384m, `SEMANTIC_MODELS_MCP_MEMORY_LIMIT` 256m, `STARROCKS_MCP_MEMORY_LIMIT` 256m |
| Secrets | `.runtime/container-mounts/librechat.env` (0600), written by `scripts/setup/prepare-librechat.py` from `.runtime/credentials/` (LibreChat keys, the `librechat` client secret, the Anthropic key); never printed |
| Images | `local/lakehouse-librechat:v0.8.9` (upstream, pinned, plus a patch so LibreChat accepts the platform's HTTP Keycloak issuer), `local/lakehouse-semantic-models-mcp:1.0.0`, `local/lakehouse-starrocks-mcp:058051b` (the StarRocks MCP server at that commit, with the read-only launcher), `mongo:8.0.20` |

**Data**: conversations are in volume `librechat-mongodb`. `./scripts/lakehouse.sh reset` deletes the module's volumes and networks with the rest.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `start-librechat` says the Anthropic key is missing | Create `.runtime/credentials/anthropic-api-key` (step 1). |
| `start-librechat` says `keycloak` or `starrocks-fe` is not healthy | Start the platform first: `./scripts/lakehouse.sh start`. |
| Sign-in loops back to the LibreChat login | You opened `localhost:3080`; use `http://127.0.0.1:3080`. |
| The agent says it is "not signed in to StarRocks" again and again | Open the link it shows and finish the Keycloak sign-in, then tell it to continue. If the link fails at the FE, check that the FE has the OAuth2 settings (`start-librechat` recreates it once) and that `STARROCKS_HTTP_PORT` matches the Keycloak client redirect. |
| "Access denied" for a table | Expected when your roles lack it (uat for analysts). Ask the product owner for access. |
| StarRocks says the user does not exist | The agent login is created by the user sync: run `./scripts/lakehouse.sh reconcile-starrocks`. |
| `list_models` shows "not loaded yet" or a refresh error | The model server can't reach the repository (network or GitHub). The last good copy is kept; `docker logs lakehouse-local-semantic-models-mcp-1` has details. |
| Tests | `scripts/verify/semantic-models-mcp-tests.sh` and `scripts/verify/starrocks-mcp-tests.sh` run the servers' tests in their images; `tests/librechat/` checks the module's contracts. |
