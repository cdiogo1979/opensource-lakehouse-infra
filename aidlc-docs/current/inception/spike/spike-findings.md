# Spike Findings (FR-3.1): LibreChat Semantic Agent (`20261208-librechat-semantic-agent`)

Run 2026-12-08 against a throwaway StarRocks 4.1.7 all-in-one container on the platform's `core` network, using the platform's Keycloak (`lakehouse` realm) and a temporary confidential client `spike-starrocks-oauth2`. The platform's StarRocks wasn't changed. Everything was removed afterwards: the containers, the network, the Keycloak client, the secret file and the image.

The StarRocks MCP server was built from `StarRocks/mcp-server-starrocks` commit `058051b`, which added OAuth2 mode (#62). It ran with `STARROCKS_AUTH_MODE=oauth2`. A Python MCP client drove the tools, and a script played the browser.

## Results

| Question | Result |
|---|---|
| Can a person keep the LDAP password login and also sign in through Keycloak OAuth2 with the same roles? | **Yes.** It works with a second, host-scoped StarRocks user per person (details below). |
| Does the sign-in link reach the caller, and does the Keycloak redirect to the FE work? | **Yes.** Querying before sign-in returns "Not signed in"; `oauth2_login` returns a `keycloak.localhost:8080` link; signing in redirects to `<fe>/api/oauth2`, the FE answers 200, and later queries run. A real browser click is checked in Build and Test. |
| Can one person sign in on another's link? | **No.** When `maria-owner` completed the link started for `peter-analyst`, the session stayed signed out. |
| Do StarRocks grants apply to the OAuth2 session? | **Yes.** `SELECT current_user()` gives `'peter-analyst'@'10.250.250.%'`. A SELECT on a granted table works, and an INSERT is denied (5203). |
| Does LibreChat keep one MCP session per user? | **By default, no.** LibreChat v0.8.9 (`packages/api/src/mcp/utils.ts`: `canUseAppConnection`, `requiresUserScopedConnection`) shares one app-level connection, and so one MCP session, for a `librechat.yaml` server unless it uses OAuth, OBO, custom user variables or a runtime placeholder. A user placeholder in the server's headers (for example `{{LIBRECHAT_USER_ID}}`) makes the connection per user. Checked live in Build and Test. |

## Findings that shape the design

1. **`@` isn't valid in a StarRocks user name.** `CREATE USER 'peter-analyst@lakehouse.local'` fails with "invalid user name", so the email claim can't name the OAuth2 user.
2. **A host-scoped user with the same name works.**
   - Created: `'peter-analyst'@'10.250.250.%' IDENTIFIED WITH authentication_oauth2`, with `principal_field = preferred_username`, next to the LDAP user `'peter-analyst'@'%'`.
   - Connections from the MCP server's subnet (10.250.250.0/24) match the OAuth2 user. Connections from anywhere else match the LDAP user: a host login was answered with the LDAP clear-password plugin request.
   - The StarRocks audit log shows the person's own name.
3. **The OAuth2 settings need a home.**
   - Settings stored per user (the `AS '{...}'` clause) include `client_secret`. Anyone allowed to run `SHOW AUTHENTICATION` sees it (platform admins hold `user_admin`).
   - The FE-wide `oauth2_*` settings aren't runtime-mutable, so they must be in `fe.conf`. With them there, users are created without an `AS` clause and no secret is stored per user.
   - `oauth2_connect_wait_timeout` defaults to 300 s.
4. **Working values**:
   - audience: the client id (`required_audience` = client id);
   - issuer: `http://keycloak.localhost:8080/realms/lakehouse`;
   - browser auth URL: `http://keycloak.localhost:8080/...`;
   - token and JWKS URLs on the Docker network: `http://keycloak:8080/...`;
   - redirect: the FE HTTP port as the browser sees it. For the platform that is `http://127.0.0.1:8030/api/oauth2`, since the FE publishes 8030 on loopback.
5. **The MCP server needs a fixed subnet.** It must sit on its own network with a subnet no other network uses, because the host pattern trusts that range. Existing Docker networks use 172.17-172.31, 172.29.252/24, 172.30.240/24, 172.30.250/24, 172.31.250/24, 172.31.252/24 and 192.168.16-64/20. Only the MCP server and the FE may join this network.
6. **The server exposes write and admin tools.** Its tools are `read_query`, `write_query`, `analyze_slow_queries_topn`, `analyze_query`, `collect_query_dump_and_profile`, `top_hot_tables`, `top_bad_tables`, `query_and_plotly_chart`, `table_overview`, `db_summary`, `set_session_db`, `oauth2_login` and `oauth2_logout`. The agent gets only `oauth2_login`, `oauth2_logout`, `read_query`, `table_overview`, `db_summary` and `set_session_db`. StarRocks grants apply in any case.
7. **A host tool quirk.** Keycloak's login cookies are `Secure`. Browsers send them to `*.localhost` over http, but Python `requests` doesn't. This matters only for scripted tests.

## Gate FR-3.3

FR-3.1 is met: the per-user design works without touching password logins. Design (a) is chosen: a host-scoped OAuth2 user per person, with FE-wide OAuth2 settings in `fe.conf`. No fallback question is needed.

## Environment notes

- The Homebrew Python on the host was upgraded to 3.14 and lost its packages (PyYAML, pytest). The spike and the platform start used a scratch virtualenv. The host test suite needs the same: PyYAML, pytest and Hypothesis.
- After the Mac restart, only Jenkins and the StarRocks FE came back. The core and StarRocks were started with `JUPYTER_ENABLED=false JENKINS_ENABLED=false scripts/lakehouse.sh start`, from the main checkout.
