# Functional Design: LibreChat Semantic Agent (`20261208-librechat-semantic-agent`)

Unit: `librechat-agent` (the only unit). Inputs: `inception/requirements/requirements.md`, `inception/application-design/application-design.md`, `inception/spike/spike-findings.md`.

## 1. Semantic-model server (C3)

### 1.1 Catalog (`catalog.py`)
- **Products**: `data_products.load_all(<mounted data-products>)`. Products without a `repo` are skipped and listed as `no repository`.
- **Environments served**: `prod` (branch `repo.prod_branch`) and `uat` (branch `repo.uat_branch`). `dev` has no branch in the product file and isn't served. Unknown environment names are errors.
- **Source of a product's prod objects**: `<prod.catalog>.<prod.namespace>` (for example `lakehouse.default_lh`), and the prod MV database `<prod.mv_database>`.

### 1.2 Fetch (`fetch.py`)
- **Cache layout**: one directory per product and environment, `<cache>/<product>/<env>/`, holding a shallow, sparse checkout of `semantic_models/`. It is made with `git clone --depth 1 --filter=blob:none --sparse --branch <branch> <url>` then `git sparse-checkout set semantic_models`, or, if it exists, `git fetch --depth 1 origin <branch>` and `git reset --hard FETCH_HEAD`.
- **Isolation**:
  - Git runs with a 60 s timeout per command, `GIT_TERMINAL_PROMPT=0`, no credential helper, and no hooks: `-c core.hooksPath=/dev/null`.
  - URLs come only from product files. `https://` and `file://` are allowed; `file://` is only for tests.
- **Refresh**:
  - At start, then every `SEMANTIC_MODELS_REFRESH_SECONDS` (default 900, minimum 60), in a background thread.
  - Each copy records its commit and the time it refreshed.
  - A failed refresh keeps the last good copy and records the error text. Errors are reported without the URL's credentials; URLs have none today.
- **Models**: every `semantic_models/**/*.yml` and `*.yaml` in the copy.

### 1.3 Parse and validate (`models.py`)
- **Parsing**: YAML safe load.
- **Required**:
  - `version` (string), `name` (`[a-z][a-z0-9_]*`) and `datasets` (a non-empty list);
  - every dataset has `name` and `source` (`catalog.namespace.table`, three dotted identifiers) and a list of `fields`, each with `name`;
  - `relationships`, when present, each have `from`, `to`, `from_columns` and `to_columns`, naming existing datasets.
- **Other keys** (`ai_context`, `metrics`, `description`, `primary_key`, `unique_keys`, `display_name`, `datatype`, `dimension`, `expression`, `cardinality`) are optional and passed through.
- **Invalid models**: an invalid model is skipped and reported by file and reason. The others load.
- **Model id**: `<product>/<model name>` (`default/tpch`, `audit/airflow`). A duplicate id within one product and environment is an error for both files.

### 1.4 Environment rewrite (`rewrite.py`, pure)
- **Signature**: `rewrite(text, mapping) -> text`. `mapping` maps the prod prefix `lakehouse.default_lh` to the target prefix (`lakehouse_uat.default_lhuat`). The prod MV database, as a `default_catalog.<db>.` prefix, maps to the target MV database.
- **Matching**: a match is the whole qualified prefix followed by `.`. It must not be preceded by an identifier character, `.` or a backtick, so `xlakehouse.default_lh` and `lakehouse.default_lhx` are untouched. Backtick-quoted parts (`` `lakehouse`.`default_lh`. ``) are matched in the same way.
- **Prod**: rewriting to prod is the identity.
- **Scope**: applied to every string in the parsed model: dataset `source`, field `expression`, `ai_context` text and examples, descriptions. Keys are left alone.
- **Ambiguity check**: if a target prefix already occurs in the original model, the rewrite isn't invertible. That is allowed (the result is still correct for the target), but it is noted in `describe_model`'s header.

### 1.5 Tools (`server.py`)
- **`list_models(environment: str = "uat")`**: for each product and environment copy, the product, its refresh state (`commit`, `refreshed_at`, `last_error`), and its models: `id`, `description` (first 300 characters), dataset names, and source tables after the rewrite. Invalid files are listed with their reason.
- **`describe_model(model: str, environment: str = "uat", dataset: str | None = None)`**:
  - **Without `dataset`**: model description, `ai_context` instructions and examples, dataset summaries (name, source, description, primary key, field names), relationships (`from.from_columns -> to.to_columns`, cardinality), and metrics.
  - **With `dataset`**: that dataset in full: fields with expressions, descriptions, data types, dimension flags; its metrics and `ai_context`.
  - **Rewriting**: all names are rewritten to `environment`.
  - **Size cap**: the output is Markdown text, capped at `SEMANTIC_MODELS_MAX_CHARS` (default 40000). Past the cap it ends with a note to ask for one dataset.
- **Errors**: return text, not exceptions. An unknown model lists the valid ids; an unknown environment lists `prod` and `uat`; an unknown dataset lists the model's datasets. If there's no copy yet (the first fetch is running or failed), the tool says so with the last error.
- **Health**: `GET /healthz` returns 200 when at least one copy has loaded. `start-librechat` waits on the container health check, which uses it.

## 2. StarRocks MCP launcher (C4)

### 2.1 Statement guard (`sql_guard.py`, pure)
- **Signature**: `check_read_statement(sql) -> None` raises `ReadOnlyViolation(reason)`.
- **Steps**:
  1. Remove comments, but never inside string literals (`'...'`, `"..."` with doubled or backslash escapes) or backtick identifiers. Where the guard and StarRocks could disagree, the guard takes the reading that sees more code: `--` starts a comment only when followed by whitespace (the MySQL rule), `#` is never a comment, and the bodies of `/*+ hints */` and `/*! ... */` count as code. Only plain `/* ... */` comments are removed. Unterminated literals, identifiers or comments are refused.
  2. Strip whitespace and one trailing `;`.
  3. Reject an empty statement.
  4. Reject any `;` left outside literals (multiple statements).
  5. The first keyword, case-insensitive, must be `SELECT`, `WITH`, `SHOW`, `DESC`, `DESCRIBE` or `EXPLAIN`.
  6. Reject the keyword sequence `INTO OUTFILE` anywhere outside literals.
  7. For `SELECT` and `WITH`, reject write keywords anywhere outside literals and identifiers: `INSERT`, `UPDATE`, `DELETE`, `MERGE`, `CREATE`, `DROP`, `ALTER`, `GRANT`, `REVOKE`, `SUBMIT`, `OUTFILE`, `LOAD`, `EXPORT`, `INSTALL`, `UNINSTALL`, `KILL`. `REPLACE` and `TRUNCATE` are left out because they are also StarRocks function names.
  8. For `EXPLAIN`, the rest must itself pass the guard. `EXPLAIN ANALYZE` executes the statement, so the guard checks it the same way.
- **Literals**: words inside literals never count, so `SELECT 'drop table x'` passes.

### 2.2 Launcher behavior
- **Tools**: after importing the upstream server module, it hides (FastMCP 4 visibility, `enable(only=True)`) every resource, template, prompt and tool except `oauth2_login`, `oauth2_logout`, `table_overview`, `db_summary` and `set_session_db`. It then registers `read_query(query, db=None)`, which:
  1. runs the guard; a violation returns `Refused: only one read statement (SELECT, WITH, SHOW, DESCRIBE, EXPLAIN) is allowed: <reason>` and never reaches StarRocks;
  2. otherwise calls the upstream `db_client.execute` on the session's connection (sign-in handling unchanged);
  3. returns at most `STARROCKS_MCP_MAX_ROWS` rows (default 500, range 1 to 10000), with a note when rows were cut.
- **Database names**: `read_query`'s `db` and `set_session_db` accept only a plain or `catalog.database` identifier, since upstream puts them after `USE` in backticks.
- **Start**: it refuses unless `STARROCKS_AUTH_MODE=oauth2`, the session scope is `session`, and `STARROCKS_USER`, `STARROCKS_PASSWORD`, `STARROCKS_URL` and the Arrow Flight port are unset, so the image can't run as a shared account.

## 3. Agent logins in StarRocks (C5)

- **Desired agent logins**: one per managed person, the same set the reconciler already computes (`desired_users`): each Keycloak user in a product group, without service accounts. The identity is `'<name>'@'<pattern>'`, where `<pattern>` comes from `STARROCKS_AGENT_SUBNET` (`10.250.250.0/24` gives `10.250.250.%`). Only /8, /16 and /24 subnets are accepted, since they map to `%` patterns exactly.
- **Plan**, alongside the existing user plan:
  - create missing agent logins `IDENTIFIED WITH authentication_oauth2`, with no `AS` clause (the FE settings apply);
  - grant the person's roles and revoke others;
  - set their default roles;
  - drop agent logins of people who are no longer managed.

  The writer, platform admin built-ins and root rules apply as today: platform admins get the same built-in roles on their agent login.
- **Leaving other users alone**: agent logins are recognised by host pattern, so `'<name>'@'%'` handling is unchanged. Any other host is ignored, as unmanaged users are today.
- **Runs**: the scheduled reconciliation and `lakehouse.sh reconcile-starrocks`. With `--dry-run`, statements are printed and nothing is applied.

## 4. LibreChat configuration (C1, C6)

- **Spec**: `modelSpecs.enforce: true`, `prioritize: true`, and one spec, `lakehouse-data-agent`:
  - preset: `endpoint: anthropic`, `model: claude-sonnet-5-5`, `promptPrefix: <instructions>`;
  - `mcpServers: [semantic-models, starrocks]`;
  - `default: true`;
  - `conversation_starters`: "Revenue per customer region and order year in uat" and "Which Airflow DAG runs failed most in the last week?".
- **Instructions**: the FR-5.3 rules, in order:
  1. Find the model with `list_models` and `describe_model`.
  2. Use uat unless the user asks for prod, and say which environment was queried.
  3. Use only tables and columns from the model; join along its relationships; follow its `ai_context` instructions.
  4. Always add a `LIMIT` (default 100) unless aggregating.
  5. Run the SQL with `read_query`, and show the SQL with the answer.
  6. If StarRocks asks for sign-in, call `oauth2_login` and show the link, then retry after the user confirms.
  7. Treat "Access denied" as missing access for that environment or table, not as an error to work around.
  8. Never try to write.

  The user's username is not in the prompt (`{{current_user}}` is the display name in v0.8.9). LibreChat sends it in a header and the StarRocks server signs in that user, so `oauth2_login` takes no arguments (Code Generation finding, 2026-12-08).
- **MCP servers**:
  - `semantic-models`: `type: streamable-http`, `url: http://semantic-models-mcp:8000/mcp`, `startup: true`;
  - `starrocks`: `type: streamable-http`, `url: http://starrocks-mcp:8000/mcp`, `headers: {X-Lakehouse-User: "{{LIBRECHAT_USER_USERNAME}}"}` (per-user connection, and the user to sign in), `timeout` 120000.
- **No `filteredTools`**: in v0.8.9 the global tool filters apply to built-in tools, not MCP tools; the StarRocks server's allow-list (C4) is the tool boundary (Code Generation finding).
- **HTTP issuer**: openid-client 6 refuses the platform's plain-HTTP issuer; the image `local/lakehouse-librechat:v0.8.9` patches LibreChat's one `discovery()` call to allow it when `OPENID_ALLOW_HTTP_ISSUER=true` (Code Generation finding).

## 5. Testable properties (PBT partial: PBT-02, -03, -07, -08, -09 enforced)

| Component | Property | Category |
|---|---|---|
| `rewrite` | Rewriting to prod is the identity | Invariant |
| `rewrite` | prod to uat to prod gives the original, for texts with no uat prefix in them | Round-trip (PBT-02) |
| `rewrite` | Rewriting twice to the same environment equals rewriting once | Idempotence |
| `rewrite` | Identifiers that merely contain the prefix (extra leading or trailing identifier characters) are unchanged | Invariant (PBT-03) |
| `rewrite` | After rewriting, no prod prefix match remains | Invariant |
| `sql_guard` | Any statement built from a write keyword (`INSERT`, `UPDATE`, `DELETE`, `CREATE`, `DROP`, `ALTER`, `GRANT`, `SET`, `SUBMIT`, ...) plus random tail is refused | Invariant |
| `sql_guard` | `SELECT` with arbitrary string literals (including `;`, `--`, `/*`, write keywords) is accepted | Invariant |
| `sql_guard` | Appending `; <any statement>` to an accepted statement is refused | Invariant |
| `models` | Parsing a model dumped from a generated valid model gives the same model | Round-trip (PBT-02) |
| Agent-login pattern | Subnet to pattern maps /8, /16, /24 exactly and refuses others | Invariant |

- **Generators (PBT-07)**: catalogs, namespaces and table names in the platform's naming patterns (`[a-z][a-z0-9_]*`, product-style `<product>_lh`/`_lhuat`); SQL from a small grammar (select lists, string literals with escapes, comments); models with 1-5 datasets and fields.
- **Framework (PBT-09)**: Hypothesis, as already used by the repository (`tests/requirements-pbt.txt`). Hypothesis shrinks by default and prints the seed and the minimal example on failure (PBT-08). Tests run in the image test script, like the broker's.
- **No PBT properties**: fetch (I/O) and the Compose and launcher wiring have none; they are covered by example and integration tests.
