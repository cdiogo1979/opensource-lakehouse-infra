# Application Design: LibreChat Semantic Agent (`20261208-librechat-semantic-agent`)

Inputs:
- `../requirements/requirements.md`;
- `../spike/spike-findings.md`;
- canonical `knowledge/opensource-lakehouse-infra/application-design.md` (Compose modules, Startup) and `functional-design/starrocks-sql-access.md`.

## Overview

```text
 browser (127.0.0.1)
   |  :3080 LibreChat UI           :8080 keycloak.localhost (sign-in)    :8030 FE /api/oauth2 (redirect)
   v
+---------------- compose.librechat.yml (profile librechat) ----------------+
| librechat --(librechat net, internal)--> semantic-models-mcp :8000/mcp   |
|     |                                --> starrocks-mcp :8000/mcp         |
|     +--> librechat-mongodb (librechat net)                               |
|     +--> keycloak.localhost (librechat-identity net, alias)              |
|     +--> api.anthropic.com (librechat-egress net)                        |
| semantic-models-mcp --> git hosts (librechat-egress net)                 |
| starrocks-mcp --(starrocks-agent net 10.250.250.0/24)--> starrocks-fe    |
+--------------------------------------------------------------------------+
```

Text alternative:
- The browser reaches LibreChat on loopback port 3080, Keycloak's sign-in pages on `keycloak.localhost:8080`, and the StarRocks FE's OAuth2 redirect on `127.0.0.1:8030`.
- LibreChat calls both MCP servers and MongoDB on the module's internal network. It reaches Keycloak through an alias network and Anthropic through an egress network.
- The semantic-model server reads git repositories through the egress network.
- The StarRocks MCP server reaches the StarRocks FE only through a dedicated network with a fixed subnet.

## Components

### C1: LibreChat module (`compose.librechat.yml`, `infra/librechat/`)

| Service | Image | Networks | Host port | `mem_limit` |
|---|---|---|---|---|
| `librechat` | `local/lakehouse-librechat:v0.8.9`, built from `ghcr.io/librechat-ai/librechat:v0.8.9@sha256:4a3967a47031c1fdba8302a6a341be7671101e40b617f7934ba25aac69fcea2b` with the HTTP-issuer patch (Code Generation finding) | `librechat` (internal), `librechat-egress`, `librechat-identity` | `127.0.0.1:${LIBRECHAT_HOST_PORT:-3080}:3080` | 640m |
| `librechat-mongodb` | `mongo:8.0.20@sha256:098862b1339f031900ca66cf8fef799e616d6324fa41b9a263f2ec899552c1ef`, `--wiredTigerCacheSizeGB 0.25` | `librechat` | none | 384m |
| `semantic-models-mcp` | `local/lakehouse-semantic-models-mcp:1.0.0` (C3) | `librechat`, `librechat-egress` | none | 256m |
| `starrocks-mcp` | `local/lakehouse-starrocks-mcp:058051b` (C4) | `librechat`, `starrocks-agent` | none | 256m |

- **Profile and volumes**:
  - Every service is in profile `librechat`, so `start`, which doesn't pass the file, never starts them.
  - Volume `librechat-mongodb` keeps conversations.
  - Volume `semantic-models-cache` keeps the last good model copies.
- **Networks**:
  - `librechat` is internal.
  - `librechat-egress` is a normal bridge, for Anthropic and git.
  - `librechat-identity` is defined in `compose.core.yml`, joined by Keycloak with the alias `keycloak.localhost`, the same pattern as `rustfs-identity`. That way LibreChat reaches the canonical issuer `http://keycloak.localhost:8080`.
  - `starrocks-agent` is defined in `compose.starrocks.yml`: internal, subnet `${STARROCKS_AGENT_SUBNET:-10.250.250.0/24}`, joined by `starrocks-fe`. Only `starrocks-mcp` joins it.
- **Configuration**: `infra/librechat/librechat.yaml` is mounted read-only. It sets:
  - the Anthropic endpoint only, with model `claude-sonnet-5-5`;
  - the two `mcpServers` (streamable HTTP);
  - `modelSpecs` with `enforce: true` and one spec, the agent (C6);
  - an interface trimmed to that spec: no endpoint menu, presets, prompts, parameters, agent builder or marketplace;
  - no `filteredTools`: v0.8.9 applies them to built-in tools only, so C4's allow-list is the tool boundary (Code Generation finding).
- **Environment**: `.runtime/container-mounts/librechat.env` (0600), written by `scripts/setup/prepare-librechat.py` (C7). It holds:
  - `MONGO_URI`;
  - generated `CREDS_KEY`, `CREDS_IV`, `JWT_SECRET`, `JWT_REFRESH_SECRET`, `OPENID_SESSION_SECRET` (files in `.runtime/credentials`, created once);
  - `OPENID_ISSUER=http://keycloak.localhost:8080/realms/lakehouse`, `OPENID_CLIENT_ID=librechat`, `OPENID_CLIENT_SECRET`, `OPENID_SCOPE="openid profile email"`, `OPENID_CALLBACK_URL=/oauth/openid/callback`;
  - `ALLOW_EMAIL_LOGIN=false`, `ALLOW_REGISTRATION=false`, `ALLOW_SOCIAL_LOGIN=true`, `ALLOW_SOCIAL_REGISTRATION=true`, `OPENID_AUTO_REDIRECT=true`;
  - `DOMAIN_CLIENT` and `DOMAIN_SERVER=http://127.0.0.1:${LIBRECHAT_HOST_PORT}`;
  - `SEARCH=false`, `APP_TITLE="Lakehouse Chat"`;
  - `ANTHROPIC_API_KEY`, from the user-provided `.runtime/credentials/anthropic-api-key`.

  LibreChat reads only its environment, so these values are environment variables. The file stays private to the host user and is never printed.

### C2: Keycloak clients (`infra/keycloak/bootstrap-realm.py`)
- **`librechat`**:
  - confidential, standard flow only;
  - redirects `http://127.0.0.1:${LIBRECHAT_HOST_PORT}/oauth/openid/callback` and the `localhost` form;
  - secret `.runtime/credentials/keycloak-librechat-client-secret`.

  It is created when `--librechat-secret-file` is passed, by `start-librechat` only, like `--airflow-secret-file`. Every realm user may sign in (Q5); no group mapper is needed.
- **`starrocks-oauth2`**:
  - confidential, standard flow only;
  - redirects `http://127.0.0.1:${STARROCKS_HTTP_PORT}/api/oauth2` and the `localhost` form;
  - secret `.runtime/credentials/starrocks-oauth2-client-secret`.

  It is created by the core bootstrap whenever StarRocks is enabled, since the FE needs its settings at start. The ID token's audience is the client id.

### C3: Semantic-model MCP server (`infra/semantic-models-mcp/`)
- **Runtime**:
  - Python 3.12 slim (pinned digest), with `git`, the `mcp` SDK (FastMCP, Streamable HTTP on `:8000/mcp`) and PyYAML, all pinned in `requirements.txt`;
  - a non-root user;
  - read-only mounts of `data-products/` and `infra/products/`, so it reads product files through `data_products.py`, the platform's single loader.
- **Modules**:
  - `catalog.py`: products, their repositories, and environment names from the product files;
  - `fetch.py`: a shallow, sparse clone of `semantic_models/` per product and environment branch into the cache volume, refreshed on a timer (`SEMANTIC_MODELS_REFRESH_SECONDS`, default 900);
  - `models.py`: parse and validate Ossie documents;
  - `rewrite.py`: environment rewrite, a pure function;
  - `server.py`: the tools.
- **Tools**: `list_models(environment)` and `describe_model(model, environment, dataset)`. Contracts are in the functional design.
- It has no database access and no credentials.

### C4: StarRocks MCP server image (`infra/starrocks-mcp/`)
- **Build**: the image builds `StarRocks/mcp-server-starrocks` at commit `058051b` (the OAuth2 mode, #62, isn't released yet), checked out by commit in the Dockerfile, on Python 3.12 slim (pinned digest).
- **Launcher**: the image starts `lakehouse_starrocks_mcp.py`, a platform launcher. It imports the upstream server, then:
  - **removes every tool not on the read allow-list**: `oauth2_login`, `oauth2_logout`, `read_query`, `table_overview`, `db_summary`, `set_session_db`;
  - **replaces `read_query`** with a guarded version. It accepts one read statement (`SELECT`, `WITH`, `SHOW`, `DESC`/`DESCRIBE`, `EXPLAIN`), rejects `INTO OUTFILE` and multiple statements, has no `output_file` parameter, and caps the rows returned (`STARROCKS_MCP_MAX_ROWS`, default 500).

  The spike showed upstream `read_query` passes an INSERT straight to StarRocks, so owners could write without this guard.
- **Settings**: `STARROCKS_AUTH_MODE=oauth2`, default session scope, `STARROCKS_USER` unset, host `starrocks-fe:9030`.
- **Users**: LibreChat sends `X-Lakehouse-User: {{LIBRECHAT_USER_USERNAME}}` (the Keycloak username). The user placeholder makes LibreChat open one MCP connection, and so one MCP session, per user; the launcher's `oauth2_login` signs in exactly that user (Code Generation finding: the prompt has no username variable).

### C5: StarRocks per-user OAuth2 login (`infra/starrocks/`)
- **FE settings**: `fe-entrypoint.sh` appends the `oauth2_*` FE settings when `/run/secrets/starrocks_oauth2_client_secret` is mounted:
  - auth URL on `keycloak.localhost:8080`;
  - token and JWKS URLs on `keycloak:8080`;
  - client `starrocks-oauth2`;
  - redirect `http://127.0.0.1:${STARROCKS_HTTP_PORT}/api/oauth2`;
  - `principal_field=preferred_username`;
  - issuer `http://keycloak.localhost:8080/realms/lakehouse`;
  - audience `starrocks-oauth2`.

  The settings aren't runtime-mutable, so the FE restarts once when this ships. No secret is stored in user metadata.
- **Agent logins** (`reconcile-starrocks-users.py`):
  - for every managed person, the reconciler also keeps `'<name>'@'<agent host pattern>'` `IDENTIFIED WITH authentication_oauth2`, with exactly the person's managed roles as default roles;
  - it drops that login with the person;
  - the host pattern comes from `STARROCKS_AGENT_SUBNET` (`10.250.250.%`);
  - product writers, platform service accounts, root and native users get none.

  The LDAP user `'<name>'@'%'` is unchanged, and the StarRocks audit log shows the person's name.

### C6: The agent (model spec in `infra/librechat/librechat.yaml`)
- **What it is**: one model spec, `lakehouse-data-agent`, labelled "Lakehouse Data Agent", default and enforced.
- **Settings**:
  - preset: endpoint `anthropic`, model `claude-sonnet-5-5`, with the instructions as its system prompt;
  - `mcpServers: [semantic-models, starrocks]`;
  - conversation starters: a tpch question and an audit question.
- **Instructions**: the order of FR-5.3. Find the model, default to uat, write StarRocks SQL along the relationships, run it with `read_query` and a `LIMIT`, show the SQL, ask the user to open the sign-in link, and explain privilege errors.
- **Why a model spec**: this replaces FR-5.1's script-provisioned agent. A model spec is configuration as code: reviewed, versioned and applied on start, with no admin login and no dependency on LibreChat's database schema. LibreChat runs a spec with `mcpServers` as an ephemeral agent.

### C7: Host commands (`scripts/lakehouse.sh`, `scripts/setup/prepare-librechat.py`)
- **`start-librechat`**:
  1. Refuses unless StarRocks is enabled and `starrocks-fe` is healthy.
  2. Runs `prepare-runtime.py` (new secret files) and `prepare-librechat.py`, which refuses with instructions if `anthropic-api-key` is missing, then writes `librechat.env`.
  3. Runs `bootstrap-realm.py --librechat-secret-file ...`.
  4. Runs `up -d --build` for the four services, waits for them to be healthy, and prints the URL.
- **`librechat-status`**: service states, and the last model refresh reported by the model server.
- **`stop-librechat`**: stops the four services and keeps the volumes.
- **`stop`**: also stops the module if its containers exist, before StarRocks.
- **No coupling**: none of these recreate core, StarRocks, Jupyter, Jenkins or Airflow containers. Core and StarRocks change once in this intent (C2, C5, the networks). `start` applies that once.

## Interfaces

| From | To | Interface |
|---|---|---|
| Browser | LibreChat | HTTP `127.0.0.1:3080` |
| LibreChat | Keycloak | OIDC discovery, code flow, token (`keycloak.localhost:8080` via `librechat-identity`) |
| LibreChat | MCP servers | MCP Streamable HTTP, per-user connection for `starrocks` |
| StarRocks MCP | StarRocks FE | MySQL protocol `:9030` over `starrocks-agent`; OAuth2 user per session |
| Browser | Keycloak, then FE | Sign-in link, then redirect to `127.0.0.1:8030/api/oauth2` |
| FE | Keycloak | Token exchange and JWKS (`keycloak:8080`, `core`) |
| Model server | Git hosts | HTTPS clone of `semantic_models/` |
| LibreChat | Anthropic | HTTPS API |

## Design decisions

1. The per-person OAuth2 login is host-scoped with the same name (spike). The email can't name a user, and a security integration would need external authorization.
2. A launcher enforces read-only use inside the platform image, because the upstream server has no read-only mode and its `read_query` runs any statement.
3. The agent is a model spec, not a database record (see C6).
4. A dedicated network with a fixed subnet is the trust boundary for agent logins. A connection from it still needs the person's own Keycloak sign-in.
5. The issuer alias network follows the existing `rustfs-identity` pattern.

## Requirement changes (DOC-01)

FR-5.1 is replaced: the agent is the model spec `lakehouse-data-agent` in `librechat.yaml`, not created by a script. FR-2.4 and FR-2.5 are enforced by the C4 launcher. `requirements.md` is updated with a dated note.
