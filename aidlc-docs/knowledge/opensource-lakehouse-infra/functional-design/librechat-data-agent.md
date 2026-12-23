# Functional Design — LibreChat Data Agent

Since 2026-12-08 (intent 20261208-librechat-semantic-agent). Reference for users: `docs/reference/data-agent.md` (the agent) and `docs/reference/librechat.md` (the module).

## Responsibility
A chat agent that answers questions about the data products by writing StarRocks SQL from their semantic models and running it as the person asking, read only. It is an optional Compose module (`compose.librechat.yml`, profile `librechat`), started and stopped on demand with `lakehouse.sh start-librechat | librechat-status | stop-librechat`; `stop` stops it before StarRocks and Keycloak. It needs StarRocks.

## Components
| Service | Image | Networks | Memory |
|---|---|---|---|
| `librechat` | `local/lakehouse-librechat:v0.8.9` (upstream digest plus the OpenID patch below) | librechat, librechat-egress, librechat-identity; port `127.0.0.1:${LIBRECHAT_HOST_PORT:-3080}` | 640m |
| `librechat-mongodb` | `mongo:8.0.20` (digest), `--wiredTigerCacheSizeGB 0.25`, no auth | librechat (internal) | 384m |
| `semantic-models-mcp` | `local/lakehouse-semantic-models-mcp:1.0.0` (`infra/semantic-models-mcp/`) | librechat, librechat-egress | 256m |
| `starrocks-mcp` | `local/lakehouse-starrocks-mcp:058051b` (`infra/starrocks-mcp/`) | librechat, starrocks-agent | 256m |
| `glossary-mcp` | `local/lakehouse-glossary-mcp:1.0.0` (`infra/glossary-mcp/`), for the Glossary Steward | librechat, openmetadata-web | 256m |

The module also serves a second model spec, the Glossary Steward, with OpenMetadata's MCP server and `glossary-mcp`: see `glossary-stewardship.md`. LibreChat joins `openmetadata-web` for it.

## The agent (model spec, `infra/librechat/librechat.yaml`)
- **Spec**: `modelSpecs.enforce: true`, the default spec `lakehouse-data-agent` (the second, `glossary-steward`, is in `glossary-stewardship.md`): endpoint `anthropic`, model `claude-sonnet-5-5`, `mcpServers: [semantic-models, starrocks]`, two conversation starters. LibreChat runs it as an ephemeral agent; no agent record exists in its database.
- **Instructions** (`promptPrefix`), in order: find the model (`list_models`, `describe_model`, per dataset); uat unless prod is asked, and say which; only the model's tables, columns, relationships, metrics and examples, fully qualified; `LIMIT` 100 unless aggregating; run with `read_query` and show the SQL; on "not signed in" call `oauth2_login` and show the link; "Access denied" is missing access, never worked around; never write.
- **Interface**: trimmed to the spec (no model select, parameters, presets, prompts, agent builder, marketplace, MCP management, code, web or file search). `interface.mcpServers.use` stays true: LibreChat loads a spec's MCP tools only for roles with MCP USE permission (otherwise "none are available"); create, share and public are off.
- **No tool filter in LibreChat**: v0.8.9's `filteredTools`/`includedTools` apply to built-in tools, not MCP tools, so the StarRocks server's own allow-list is the tool boundary.
- **MCP domain allow-list**: LibreChat refuses MCP servers on private addresses (SSRF guard) unless `mcpSettings.allowedDomains` lists them; it lists exactly `http://semantic-models-mcp:8000`, `http://starrocks-mcp:8000`, and for the Glossary Steward `http://glossary-mcp:8000`, `http://openmetadata:8585` and `http://localhost:8585`, so no other MCP server is reachable. The data agent's spec names only its own two servers.
- **Process**: the image runs `node api/server/index.js` with `NODE_ENV=production` (upstream's `npm run backend` keeps npm and cross-env alive, about 180 MiB) under `init: true`. `SCHEDULES_DISABLED=true`; `SCHEDULES_SINGLE_PROCESS=true` because LibreChat checks the replica topology at start even with schedules off.

## Sign-in to LibreChat
- Keycloak client `librechat` (confidential, PKCE S256, redirects `/oauth/openid/callback` on both loopback forms, port-movable), created by `bootstrap-realm.py --librechat-secret-file` from `start-librechat`. Every realm user may sign in; email login and registration are off; `OPENID_USERNAME_CLAIM=preferred_username`.
- LibreChat reaches the canonical issuer `http://keycloak.localhost:8080` through network `librechat-identity`, where Keycloak has that alias.
- **HTTP issuer patch**: openid-client 6 refuses plain-HTTP issuers and LibreChat has no setting for it. `infra/librechat/patch-openid-http.cjs` adds `allowInsecureRequests` to LibreChat's single `discovery()` call when `OPENID_ALLOW_HTTP_ISSUER=true`; the build fails if the upstream code no longer matches. `SESSION_COOKIE_SECURE=false`, and people use `http://127.0.0.1:<port>`.
- **Secrets**: `scripts/setup/prepare-librechat.py` refuses (exit 2) without `.runtime/credentials/anthropic-api-key`, creates `CREDS_KEY`, `CREDS_IV`, `JWT_SECRET`, `JWT_REFRESH_SECRET`, `OPENID_SESSION_SECRET` and the client secret once in `.runtime/credentials/`, and writes `.runtime/container-mounts/librechat.env` (0600, single-quoted values). It never prints a value. Everything else is plain environment in the Compose file. The env file is optional to Compose, so `stop` and status work before the first start.

## Semantic-model server (`infra/semantic-models-mcp/`)
- **Catalog**: product files through `data_products.py` (both mounted read-only). A product without `repo` is skipped. Each product with one gets a source per environment `prod` (`prod_branch`) and `uat` (`uat_branch`); dev is not served.
- **Copies**: per source, a shallow sparse checkout of `semantic_models/` in volume `semantic-models-cache` (`<product>/<env>`), refreshed every `SEMANTIC_MODELS_REFRESH_SECONDS` (900, minimum 60). Git runs with no prompts, credential helpers, hooks or global config, a 60 s timeout, and only `https://` (or `file://` for tests). A failed refresh keeps the last good copy and records the error.
- **Models**: `semantic_models/**/*.yml|yaml` (no symlinks), YAML safe-load. Valid when `version` is a string, `name` matches `[a-z][a-z0-9_]*`, datasets are a non-empty list of unique names with `catalog.database.table` sources and named fields, and relationships name existing datasets with non-empty column lists. Other keys pass through. Errors name the problem (and YAML line), never the content. A model name defined in two files is refused in both. Model id: `<product>/<name>`.
- **Environment rewrite** (pure): a production prefix (`<prod catalog>.<prod namespace>` and `default_catalog.<prod mv database>`) is replaced by the environment's wherever it starts a qualified name: not after an identifier character, dot or backtick, and followed by a dot, with each part bare or backticked. One combined pass, so replacements are never rewritten again. Prod is the identity. Strings in every value are rewritten; keys never are.
- **Tools**: `list_models(environment="uat")` (per product: branch, commit, refresh time, last error, models with description, datasets and tables, invalid files) and `describe_model(model, environment="uat", dataset=None)` (overview with instructions, known-good examples, datasets, relationships as join conditions and metrics; or one dataset's fields with type, dimension or time dimension, `expression.sql`, description, metrics and related joins). Output is capped at `SEMANTIC_MODELS_MAX_CHARS` (40000) with a hint to ask for one dataset. Unknown model, dataset or environment return the valid choices; a model that already names the target environment's objects gets a note.
- **Shared with Metabase (since 2026-12-09)**: the Metabase sync image installs this package (`fetch.ModelStore`, `models.load_models`, `catalog.load_catalog`, `catalog.environment_mapping`, `rewrite`), so the agent and Metabase use one parser and one environment rewrite; it keeps its own copies in `metabase-models-cache`. A change to these modules must keep both images' tests passing (`scripts/verify/semantic-models-mcp-tests.sh`, `scripts/verify/metabase-sync-tests.sh`).
- **Transport**: MCP Python SDK 2.3.0 `MCPServer`, Streamable HTTP on `:8000/mcp`, DNS-rebinding protection with the allowed hosts; `/healthz` is 200 once any copy is loaded, else 503.

## StarRocks MCP server (`infra/starrocks-mcp/`)
- **Upstream**: StarRocks/mcp-server-starrocks at commit `058051be37b06dbe702cd34b86f18120318aa9a2` (fastmcp 4.2.7), added at build time; dependencies frozen in `requirements.txt` on Python 3.12.
- **Launcher** (`lakehouse_starrocks_mcp.py`): refuses to start unless `STARROCKS_AUTH_MODE=oauth2`, session scope `session`, and no `STARROCKS_USER`, `STARROCKS_PASSWORD`, `STARROCKS_URL` or Arrow Flight port. It then:
  - hides every resource, template, prompt and tool except `oauth2_login`, `oauth2_logout`, `read_query`, `table_overview`, `db_summary`, `set_session_db` (FastMCP visibility, `enable(only=True)`);
  - replaces `oauth2_login` with one without arguments that signs in the user named by header `X-Lakehouse-User` (LibreChat sends `{{LIBRECHAT_USER_USERNAME}}`, which also gives each person their own cached MCP connection); a missing or non-plain name is refused;
  - replaces `read_query(query, db)` with a guarded one: the statement guard, then upstream `db_client.execute` on the session's login, at most `STARROCKS_MCP_MAX_ROWS` rows (500, 1 to 10000) with a note when cut; no file output;
  - wraps `set_session_db`; `db` arguments must be a plain or `catalog.database` identifier.
- **Statement guard** (`sql_guard.py`, pure): comments are removed outside literals and quoted identifiers, taking the reading that sees more code where StarRocks could differ: `--` needs whitespace after it, `#` is not a comment, and `/*+ */` and `/*! */` bodies count as code. Unterminated literals or comments, NUL, an empty statement, or a `;` before the end are refused. The first keyword must be `SELECT`, `WITH`, `SHOW`, `DESC`, `DESCRIBE` or `EXPLAIN`; `INTO OUTFILE|DUMPFILE` is refused anywhere; `SELECT` and `WITH` bodies may not contain write keywords (`INSERT`, `UPDATE`, `DELETE`, `MERGE`, `CREATE`, `DROP`, `ALTER`, `GRANT`, `REVOKE`, `SUBMIT`, `OUTFILE`, `LOAD`, `EXPORT`, `INSTALL`, `UNINSTALL`, `KILL`; `REPLACE` and `TRUNCATE` are function names too); `EXPLAIN` (with options such as `ANALYZE`) must be followed by a statement that passes.
- **Identity**: see `starrocks-sql-access.md` (agent logins and the OAuth2 login). StarRocks privileges are the real boundary; the guard keeps the agent to reads even for people who may write.

## Failure behavior
- `start-librechat` refuses when StarRocks is disabled, Keycloak or the FE is not healthy, or the Anthropic key is missing. It recreates Keycloak and the FE only when their configuration changed (first run after the upgrade), then runs the realm bootstrap and the StarRocks user sync (agent logins, LDAP bind pattern).
- The model server keeps serving the last good copies when GitHub is unreachable. The StarRocks server answers "not signed in" until the person finishes the Keycloak link; idle logins close after an hour.

## Testable properties (Hypothesis; partial PBT mode)
- Rewrite: prod is the identity; prod to uat to prod round-trips for texts without uat names; rewriting is idempotent; no prod prefix remains; look-alike names are unchanged.
- Models: a dumped generated valid model parses back equal.
- Guard: statements starting with a write keyword are refused; `SELECT`s of arbitrary literals pass; a second statement is always refused.
- Agent logins: the subnet maps to a pattern exactly for /8, /16, /24 and everything else is refused; rows are capped exactly.
- Runs: `scripts/verify/semantic-models-mcp-tests.sh`, `scripts/verify/starrocks-mcp-tests.sh` (in the images), `tests/semantic_models_mcp`, `tests/starrocks_mcp`, `tests/starrocks/test_starrocks_agent_logins.py`, `tests/keycloak/test_agent_clients_contract.py`, `tests/librechat/`.

## Verification and limits
- Code generation verified the images, the in-image tool lists and refusals, the config against LibreChat's own schema, and the model server against the real product repositories (uat and prod rewriting, about 57 MiB; the StarRocks server idles at about 122 MiB). Build and Test (2026-12-08, live): Keycloak sign-in; a per-user StarRocks MCP connection (6 tools) and an OAuth2 session for the signed-in person; memory under use LibreChat 442 of 640 MiB, MongoDB 198, model server 63, StarRocks MCP 132; `stop-librechat` and `start-librechat` leave the core running and keep conversations. Not run live: the write-refusal prompt and a second person (covered by tests). Archive: `aidlc-docs/archive/20261208-librechat-semantic-agent/`.
- The questions, models, SQL and result rows go to the Anthropic API.
