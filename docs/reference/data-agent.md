# Lakehouse Data Agent

Reference: a chat agent that answers questions about the data products with SQL it writes from their semantic models and runs in StarRocks as you. It runs in the [LibreChat module](librechat.md), which covers starting it, configuration and its other agent. Back to the [README](../../README.md).

The Lakehouse Data Agent is LibreChat's default model spec (Anthropic `claude-sonnet-5-5`), with two MCP servers:

| Server | What it does | Reaches |
|---|---|---|
| `semantic-models` | Serves each data product's semantic models (`semantic_models/**/*.yml` in the product repository, Apache Ossie format): datasets, fields, joins, metrics, instructions and known-good SQL, with table names rewritten to the chosen environment. Tools `list_models` and `describe_model`. | The product repositories on GitHub (read only); no database |
| `starrocks` | Runs one read statement at a time in StarRocks as the person in the chat, with their own roles. Tools `oauth2_login`, `oauth2_logout`, `read_query`, `table_overview`, `db_summary`, `set_session_db`. | StarRocks only, from the agent subnet |

It needs StarRocks. Start LibreChat as described in [LibreChat: Start, use, stop](librechat.md#start-use-stop).

## Use it

Open <http://127.0.0.1:3080>, sign in, pick **Lakehouse Data Agent** (the default), and ask, for example, "Revenue per customer region and order year in uat".
- The agent reads the models first, then writes and runs the SQL, and answers with the result and the SQL it ran.
- It uses **uat** unless you ask for **prod**. Analysts have no uat access by default ([access levels](data-products.md#access-levels)), so they should ask for prod.
- **First query of a chat session**: StarRocks asks you to sign in. The agent shows a Keycloak link; open it, sign in (usually without a password prompt, since you are already signed in), close the tab, and tell the agent to go on. The sign-in lasts while you keep using it, and ends after an hour idle.
- "Access denied" means your roles don't allow that table or environment: the agent says so and doesn't work around it.

## Its instructions

Its `promptPrefix` in `infra/librechat/librechat.yaml` sets eight rules, in order:
1. find the model first (`list_models`, then `describe_model` for the model and its datasets), never guessing names;
2. use uat unless prod is asked, and say which;
3. use only the model's tables, columns, relationships, metrics, instructions and examples, fully qualified;
4. add a `LIMIT` of 100 unless the query aggregates;
5. run it with `read_query` and show the SQL;
6. on "not signed in", call `oauth2_login` and show the link;
7. treat "Access denied" as missing access, never something to work around;
8. never write.

If a question can't be answered from the models, it says what is missing. Starters: "Revenue per customer region and order year in uat", "Which Airflow DAG runs failed most in the last week?". To change the rules: [LibreChat: Changing an agent](librechat.md#changing-an-agent).

## How access works

- **Queries run as you**: each person has an **agent login** in StarRocks, `'<name>'@'10.250.250.%'` `IDENTIFIED WITH authentication_oauth2`, with the same roles as their own user. The StarRocks MCP server is the only container on network `starrocks-agent` (subnet `STARROCKS_AGENT_SUBNET`, default `10.250.250.0/24`), so only it uses these logins. Your password logins from other hosts are unchanged.
  - LibreChat sends your username in header `X-Lakehouse-User`, and the server signs in only that user. StarRocks then checks that the Keycloak sign-in (client `starrocks-oauth2`, audience checked) is yours: another person can't complete your link.
  - The user sync creates, updates and drops agent logins together with the people's users ([StarRocks — Users](starrocks.md#users)); product writers get none.
- **Read only, twice over**: StarRocks privileges are the boundary. In addition, the server keeps only the read tools, and `read_query` refuses anything but one `SELECT`, `WITH`, `SHOW`, `DESCRIBE` or `EXPLAIN` statement, including `INTO OUTFILE`. It returns at most 500 rows (`STARROCKS_MCP_MAX_ROWS`).
- **What the model provider sees**: your questions, the semantic models, the SQL and the rows the agent reads go to the Anthropic API.

## The semantic models

- **Where they come from**: for each product with a `repo` in its product file, the model server keeps a shallow copy of `semantic_models/` from the uat and prod branches. It refreshes them every 15 minutes (`SEMANTIC_MODELS_REFRESH_SECONDS`) in volume `semantic-models-cache`. A failed refresh keeps the last good copy, and `list_models` shows the error. Merging a model change to a branch reaches the agent within a refresh.
- **Environment names**: models name production objects (`lakehouse.default_lh.tpch_orders`, `default_catalog.default_lh.<mv>`). For uat the server rewrites them to the product's uat names (`lakehouse_uat.default_lhuat...`), from the product file.
- **Invalid files** are listed by `list_models` with the reason and left out. A model name defined in two files is refused in both.

## Troubleshooting

Module-level problems (start, sign-in, no answer, no tools): [LibreChat: Troubleshooting](librechat.md#troubleshooting).

| Symptom | Cause and fix |
|---|---|
| The agent says it is "not signed in to StarRocks" again and again | Open the link it shows and finish the Keycloak sign-in, then tell it to continue. If the link fails at the FE, check that the FE has the OAuth2 settings (`start-librechat` recreates it once) and that `STARROCKS_HTTP_PORT` matches the Keycloak client redirect. |
| "Access denied" for a table | Expected when your roles lack it (uat for analysts). Ask the product owner for access. |
| StarRocks says the user does not exist | The agent login is created by the user sync: run `./scripts/lakehouse.sh reconcile-starrocks`. |
| `list_models` shows "not loaded yet" or a refresh error | The model server can't reach the repository (network or GitHub). The last good copy is kept; `docker logs lakehouse-local-semantic-models-mcp-1` has details. |
| Tests | `scripts/verify/semantic-models-mcp-tests.sh` and `scripts/verify/starrocks-mcp-tests.sh` run the servers' tests in their images. |
