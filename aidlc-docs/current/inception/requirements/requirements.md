# Requirements: LibreChat Semantic Agent (`20261208-librechat-semantic-agent`)

## Intent analysis

- **User request** (2026-12-08): "start a new intent to bring librechat to the platform . the goal is to make available one first agent that takes advantage of the model files we created in the data products to query the data againsta starrocks . keeping it modular i should be able to start and stop that portion of the infra as i need"
- **Request type**: new feature (new optional platform module).
- **Scope**: multiple components: a new Compose module (LibreChat, MongoDB, the StarRocks MCP server, a new platform semantic-model MCP server), Keycloak (an OIDC client), StarRocks login for the agent, `scripts/lakehouse.sh`, docs and knowledge.
- **Complexity**: complex. Per-user identity through an MCP server is new to the platform, and one part depends on a spike.
- **Depth**: standard.
- **Answers**: `requirement-verification-questions.md` (Q1-Q7, extensions) and `requirement-clarification-questions.md` (Q8-Q9).

## Decisions from the answers

| # | Decision |
|---|---|
| Q1 | The model is called through the Anthropic API, with an API key held as a platform secret file. |
| Q2 | SQL runs as the signed-in user's own StarRocks identity, so each user's grants apply and the StarRocks audit log names them. |
| Q3 | Models in scope: `tpch` (`opensource-lakehouse-sample-dp`) and the audit models `airflow`, `polaris`, `starrocks`, `lineage` (`opensource-lakehouse-audit-dp`). |
| Q4 | Both prod and uat; uat is the default, and the user can ask for prod. |
| Q5 | Every user of the Keycloak `lakehouse` realm may sign in to LibreChat. What they can read is decided by StarRocks (Q2). |
| Q6, Q9 | StarRocks' published MCP server (`StarRocks/mcp-server-starrocks`) runs the queries. A new platform MCP server serves the semantic models; the agent writes the SQL from them. The server doesn't compile SQL. |
| Q7 | The platform server reads `semantic_models/` from each product's git repository on the environment's branch (`prod_branch`, `uat_branch` in `data-products/*.yaml`), refreshes it periodically, and rewrites the model's prod table names to the chosen environment. |
| Q8 | The StarRocks MCP server uses its OAuth2 mode (`STARROCKS_AUTH_MODE=oauth2`). A spike comes first. |
| Extensions | Security baseline: no. Resiliency baseline: no. Property-based testing: partial (pure functions and round trips). |

Settled earlier in the conversation:
- LibreChat is a module started and stopped on its own, off by default.
- It runs minimal: no Meilisearch, no RAG API, with memory limits.
- Users sign in with Keycloak.
- Users use LibreChat's own screen, trimmed to the platform agent.

## Functional requirements

### FR-1: LibreChat module
- **FR-1.1 Compose file**: a new `compose.librechat.yml` holds:
  - LibreChat, with a pinned version and digest;
  - MongoDB, pinned, with its WiredTiger cache capped;
  - the StarRocks MCP server;
  - the platform semantic-model MCP server.

  Every service has a `mem_limit`. The module is selected only by its own commands, like Airflow.
- **FR-1.2 Commands**: `scripts/lakehouse.sh` gets `start-librechat`, `librechat-status` and `stop-librechat`, built from the same file list as the other modules.
  - `start` and `stop` of the core don't start LibreChat. `stop` stops it if it is running, as it does Airflow.
  - `stop-librechat` keeps the volumes, so conversations and agents survive.
  - `start-librechat` refuses with a clear message when StarRocks is disabled or not running.
- **FR-1.3 Network**: LibreChat is published on the host's loopback only, on one port. The MCP servers and MongoDB have no host port and are reachable only on the module's own internal network. The StarRocks MCP server also joins the StarRocks network.
- **FR-1.4 Sign-in**:
  - LibreChat signs users in only through Keycloak OIDC, with a new confidential client `librechat` in the `lakehouse` realm. Its secret is held as a protected file, like the other clients.
  - Local email registration and social logins are off.
  - Every realm user may sign in (Q5).
- **FR-1.5 Model provider**:
  - Only the Anthropic endpoint is enabled.
  - The API key is read from a file under `.runtime/credentials/` (0600), never from the repository or the image. Startup refuses with a clear message when it is missing.
  - The agent uses Claude Sonnet 5.5 (`claude-sonnet-5-5`) by default.
- **FR-1.6 Interface**:
  - The screen is trimmed to agents: no raw model picker, no plugins, presets or file search.
  - The app title is "Lakehouse Chat".
  - Meilisearch search and the RAG API are disabled.

### FR-2: StarRocks MCP server (query execution)
- **FR-2.1 Pinning**: the published `StarRocks/mcp-server-starrocks` runs as a platform image, pinned to an exact commit or release. Its OAuth2 mode was merged 2026-11-30 and isn't in a release yet (v0.4.0 is the latest), so a commit pin is acceptable until a release includes it.
- **FR-2.2 Per-user OAuth2**:
  - The server runs with `STARROCKS_AUTH_MODE=oauth2` and session scope, so each LibreChat user gets their own login and connection.
  - The first query of a session returns a Keycloak sign-in link, and the login ends after 1 hour unused (`STARROCKS_OAUTH2_IDLE_TIMEOUT`, default).
  - The server never holds a password or a shared StarRocks account. `STARROCKS_USER` is unset, so a session can't default to anyone.
- **FR-2.3 Separate sessions**:
  - LibreChat must open a separate MCP session per LibreChat user for this server. Configuring the server with a per-user value is one way to force that.
  - A session must never serve another user's login.
- **FR-2.4 Read tools only**: the agent is given only the server's read tools (sign-in, `read_query`, and the read-only describe and overview tools). It is never given `write_query`. Data access is enforced by StarRocks grants. Clarified 2026-12-08 after the spike: the upstream `read_query` runs any statement, so the platform image's launcher removes every other tool and accepts only read statements.
- **FR-2.5 Row cap**: results returned to the agent are capped by a row limit, so a large result can't flood the conversation. The cap comes from the server's settings or from the agent's instructions.

### FR-3: StarRocks login for the agent (spike first)
- **FR-3.1 The spike** runs first and answers:
  1. Can a person who logs in to StarRocks with an LDAP password today also sign in through Keycloak OAuth2, keeping exactly their product roles, without losing the password login used by DBeaver and Jupyter?
  2. Does LibreChat keep one MCP session per user for the StarRocks server?
  3. Does the sign-in link reach the user in the chat, and does the Keycloak redirect to the FE (`/api/oauth2`) work from the user's browser?
- **What the StarRocks docs say** (4.1):
  - Local users are authenticated by their own method, and the `authentication_chain` of security integrations applies only to names with no local user.
  - An OAuth2 security integration can't be combined with other integrations.
  - Users authenticated by an integration are virtual. Their privileges need an external authorization setup or `GRANT ... TO EXTERNAL GROUP` through a group provider, and the platform's groups live in Keycloak, not LDAP.
- **Candidate designs the spike chooses between**:
  - **(a)** A second, OAuth2-authenticated StarRocks user per person, holding the same managed roles. The reconciler creates it. Its name is the token claim used as `principal_field`, for example the email or a dedicated claim. The LDAP user stays as it is.
  - **(b)** Virtual users through an OAuth2 security integration, with roles granted to external groups from a group provider that the platform keeps in step with the Keycloak groups.
  - **(c)** Something else the spike shows.
- **FR-3.2 Applying the chosen design**:
  - StarRocks configuration and the user reconciler apply it idempotently, and an FE restart doesn't lose it. Settings reset by a restart are re-applied, like the LDAP bind pattern is today.
  - Roles follow the same Keycloak groups as the LDAP users, with no extra grants.
  - Product writers, root and native users are unchanged.
- **FR-3.3 Gate**: if the spike shows no design meets FR-3.1 without breaking password logins, work stops. The user then chooses between a service user per product (Q8 option C, Q2 option A) and token pass-through (Q8 option B). Nothing for FR-3 is built before that.

### FR-4: Platform semantic-model MCP server (new)
- **FR-4.1 Model source**:
  - A small Python MCP server (Streamable HTTP) reads every product file in `data-products/`. For each product with a `repo`, it fetches `semantic_models/**/*.yml` from that repository on `uat_branch` and on `prod_branch`.
  - It keeps a local copy per environment and refreshes it periodically (default every 15 minutes).
  - A failed refresh keeps the last good copy and reports the error in the tool output and the logs.
  - Products and models are discovered, not hard-coded, so models in scope (Q3) are the ones present in the registered products' repositories. Today that's `tpch` and the four audit models.
- **FR-4.2 Environment rewrite**: dataset sources and the SQL in `ai_context` examples name the product's prod objects, `<prod catalog>.<prod namespace>.<table>` (for example `lakehouse.default_lh`, `lakehouse.audit_lh`). For uat, the server rewrites them to that environment's catalog and namespace from the product file (`lakehouse_uat.default_lhuat`). The same applies to MV database names where models use them. The rewrite is a pure function, covered by property-based tests (partial PBT).
- **FR-4.3 Tools** (read-only; no database access):
  - `list_models(environment="uat")`: product, model, description, datasets, and the source commit and refresh time.
  - `describe_model(model, environment="uat")`: datasets with fields and descriptions, relationships with join keys, metrics with expressions, `ai_context` instructions and examples, all with environment-rewritten names. A size-bounded form lets a large model be read in parts, for example one dataset at a time.
  - Unknown models or environments return a clear error listing the valid values.
- **FR-4.4 Validity**: models are parsed as Apache Ossie YAML (the version declared in the file). A model that doesn't parse is reported and skipped; the rest still load.
- **FR-4.5 Access**:
  - The server needs only network access to read the product repositories. They are public today; a read token, if one is ever needed, is a secret file.
  - It exposes nothing beyond the semantic models, which hold no data.

### FR-5: The first agent
- **FR-5.1 Provisioning** (changed 2026-12-08 in Application Design): the agent "Lakehouse Data Agent" is a LibreChat model spec, `lakehouse-data-agent`, in `infra/librechat/librechat.yaml`. It is configuration as code: the default and only spec, and available to every user. It replaces the earlier plan of a script creating it through LibreChat's API.
- **FR-5.2 Tools**:
  - the semantic-model tools;
  - the StarRocks server's read tools only (FR-2.4).
- **FR-5.3 Instructions**: the agent:
  1. finds the relevant model with `list_models` and `describe_model`;
  2. uses uat unless the user asks for prod, and says which environment it queried;
  3. writes StarRocks SQL along the model's relationships and follows its `ai_context` rules;
  4. runs the SQL with `read_query`;
  5. shows the SQL it ran with the answer;
  6. asks the user to complete the sign-in link when StarRocks requests it;
  7. explains a privilege error as missing access, not a failure.
- **FR-5.4 Model**: Claude Sonnet 5.5 by default.

### FR-6: Docs, knowledge and tests
- **FR-6.1 Docs**: the reference docs cover the module (what it is, how to start, use and stop it, the sign-in link, memory) and the operations section (troubleshooting sign-in, a stale model copy, the API key).
- **FR-6.2 Knowledge**: canonical knowledge is updated:
  - `application-design.md`: components and the Compose modules table;
  - the StarRocks access design, with the chosen login design;
  - a new functional design for the agent and model server.
- **FR-6.3 Tests**:
  - host tests for the model server: discovery, parsing, rewrite with property-based tests, tool output and errors;
  - contract tests for the Compose module: pins, memory limits, no host ports except LibreChat's loopback, no secrets in files;
  - tests for the new `lakehouse.sh` commands;
  - tests for the reconciler changes from FR-3.

## Non-functional requirements

- **NFR-1 Memory**: the module's limits add up to at most about 1.5 GB: LibreChat about 600 MB, MongoDB about 400 MB, and each MCP server about 256 MB. It is meant to run next to core, StarRocks and optionally Airflow on a 16 GB Docker VM.
- **NFR-2 Modularity**: starting and stopping the module never recreates or restarts core, StarRocks, Jupyter, Jenkins or Airflow containers. The module adds no dependency to them.
- **NFR-3 Secrets**: the Anthropic key, the OIDC client secret and any session secrets are protected files (0600) or generated at first start, never committed or printed. Logs never contain tokens or the key.
- **NFR-4 Supply chain**: every image is pinned to a version and digest, or built locally from a pinned source. Pins follow the platform's existing scanning conventions.
- **NFR-5 Data safety**: the agent can't write. It has no write tool, StarRocks grants apply per user, and Polaris remains the outer bound.

## Out of scope

- The Agents API and custom pages.
- RAG and file upload, and Meilisearch.
- SQL compiled by the platform (Q9 B).
- Metabase and OpenMetadata.
- Running models locally.
- Running StarRocks MCP queries as a service user. That's the FR-3.3 fallback only, if the user chooses it.
- Production hardening (TLS on the LibreChat port, backups of MongoDB).

## Risks

- **R-1**: per-user OAuth2 may not coexist with LDAP password logins (FR-3.1). Mitigated by the spike and the FR-3.3 gate.
- **R-2**: if LibreChat reused one MCP session across users, one user's StarRocks login would serve another. FR-2.3 requires separate sessions, and the spike checks it.
- **R-3**: the StarRocks MCP server's OAuth2 mode is new and only in a commit, not a release.
- **R-4**: LibreChat versions after v0.8.4 are marked pre-release on GitHub. Design picks the exact pin.
