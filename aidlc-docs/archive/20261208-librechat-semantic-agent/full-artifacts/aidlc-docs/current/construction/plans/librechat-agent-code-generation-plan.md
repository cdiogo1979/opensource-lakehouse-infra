# Code Generation Plan: LibreChat Semantic Agent (`20261208-librechat-semantic-agent`)

Unit `librechat-agent`. Designs: `inception/application-design/application-design.md` (C1-C7), `construction/librechat-agent/functional-design/functional-design.md` (sections 1-5). Branch `librechat-agent`, worktree `../infra-librechat`.

## Steps

- [x] 1. Semantic-model server, `infra/semantic-models-mcp/`: `catalog.py`, `fetch.py`, `models.py`, `rewrite.py`, `server.py`, `requirements.txt` (pinned), `Dockerfile` (python 3.12 slim digest, git, non-root, health check on `/healthz`). (FR-4; FD 1)
- [x] 2. Model server tests: `tests/semantic_models_mcp/`: rewrite properties (Hypothesis), parse round trip, validation errors, catalog from product files, fetch against a local `file://` git repository (branch per environment, refresh keeps the last good copy on failure), tool output and errors; `scripts/verify/semantic-models-mcp-tests.sh` runs them in the image. (FR-6.3; FD 5)
- [x] 3. StarRocks MCP image, `infra/starrocks-mcp/`: Dockerfile (upstream at commit `058051b`), `sql_guard.py`, `lakehouse_starrocks_mcp.py` launcher (allow-list, guarded `read_query`, row cap, refuses non-OAuth2 or a shared user). Tests: `tests/starrocks_mcp/` (guard properties and examples; launcher tool list in the image); `scripts/verify/starrocks-mcp-tests.sh`. (FR-2; FD 2)
- [x] 4. StarRocks agent logins: `fe-entrypoint.sh` appends the `oauth2_*` settings from the mounted secret; `compose.starrocks.yml` mounts the secret, adds network `starrocks-agent` (internal, `${STARROCKS_AGENT_SUBNET:-10.250.250.0/24}`) to the FE; `reconcile-starrocks-users.py` keeps the agent login per person (host-aware user reading, plan, render); `starrocks_common.py` gets the agent pattern. Tests in `tests/starrocks/`. (FR-3; FD 3)
- [x] 5. Keycloak: `starrocks-oauth2` client (core bootstrap when StarRocks is enabled) and `librechat` client (`--librechat-secret-file`); `prepare-runtime.py` creates both secret files and stages the StarRocks one for the FE mount. `compose.core.yml`: network `librechat-identity` with Keycloak alias `keycloak.localhost`. Tests in `tests/keycloak/`. (FR-1.4; C2)
- [x] 6. LibreChat module: `compose.librechat.yml` (four services, profile `librechat`, pins, memory limits, networks, volumes, loopback port), `infra/librechat/librechat.yaml` (Anthropic endpoint, MCP servers with the per-user header, model spec `lakehouse-data-agent` with instructions, trimmed interface, `filteredTools`), `scripts/setup/prepare-librechat.py` (Anthropic key check, generated secrets, `librechat.env` 0600). (FR-1, FR-5; C1, C6)
- [x] 7. `scripts/lakehouse.sh`: `start-librechat`, `librechat-status`, `stop-librechat`; `stop` also stops the module; usage text. (FR-1.2; C7)
- [x] 8. Contract tests: `tests/librechat/`: Compose module (pins with digests, memory limits, only LibreChat published on loopback, internal networks, profile), `librechat.yaml` (spec, servers, header placeholder, filtered tools, no secrets), `lakehouse.sh` commands, `prepare-librechat.py` (refuses without key, file modes, values never printed). (FR-6.3)
- [x] 9. Docs: `docs/reference/` page for LibreChat and the agent (start, sign-in, use, stop, memory), operations troubleshooting; links from the docs index. (FR-6.1)
- [x] 10. Knowledge (DOC-01): `application-design.md` (components, Compose modules table, entry points), `functional-design/starrocks-sql-access.md` (agent logins), `functional-design/lakehouse-product-access.md` (two clients), new `functional-design/librechat-data-agent.md`. (FR-6.2)
- [x] 11. Run host tests and docs link check; record results.
  - Host suite (2026-12-08, Python 3.14 venv with `tests/requirements-pbt.txt`): 1013 passed, 6 skipped. `tests/jupyterhub/test_unit2_token_broker.py` was left out: it imports JupyterHub, which only its image has (unrelated to this intent).
  - In images: `scripts/verify/semantic-models-mcp-tests.sh` 49 passed; `scripts/verify/starrocks-mcp-tests.sh` 63 passed.
  - `scripts/verify/docs-links.py`: 27 files, no broken links.
  - Smoke: the model server against the real product repositories (uat rewriting `lakehouse_uat.default_lhuat`, prod unchanged, audit and tpch models, 57 MiB); the StarRocks MCP server's tool list and refusals in its image (122 MiB idle); `librechat.yaml` valid against LibreChat's own config schema in the image.

## Traceability

| Requirement | Steps |
|---|---|
| FR-1 | 5, 6, 7, 8 |
| FR-2 | 3 |
| FR-3 | 4 |
| FR-4 | 1, 2 |
| FR-5 | 6 |
| FR-6 | 2, 3, 4, 8, 9, 10, 11 |
| NFR-1..5 | 6, 8 (limits, ports, secrets, pins) |

## Code Generation findings (applied, DOC-01)

1. **HTTP issuer**: LibreChat v0.8.9 (openid-client 6.5.0) refuses the plain-HTTP issuer `http://keycloak.localhost:8080` (`OAUTH_HTTP_REQUEST_FORBIDDEN`, checked in the image). The module builds `local/lakehouse-librechat:v0.8.9` from the pinned upstream with a guarded build-time patch that allows it when `OPENID_ALLOW_HTTP_ISSUER=true`.
2. **No MCP tool filter**: LibreChat's `filteredTools`/`includedTools` apply to built-in tools only, so the StarRocks server's allow-list is the only tool layer besides StarRocks privileges.
3. **Username**: `{{current_user}}` is the display name. LibreChat sends `{{LIBRECHAT_USER_USERNAME}}` (with `OPENID_USERNAME_CLAIM=preferred_username`) in header `X-Lakehouse-User`; the launcher's `oauth2_login` signs in exactly that user and takes no arguments. The placeholder also makes the MCP connection per user.
4. **Validation**: `relationships: {}` passed the model validator; fixed. `prepare-librechat.py` bound its key path at import; fixed. Both found by the new tests.
5. **Existing contracts updated on purpose**: StarRocks Compose (one non-secret FE environment variable, one more secret mount, network `starrocks-agent`), the RustFS identity alias count (two identity networks), the reset lists, the module list and the vulnerability-scan image list (three images built here, each upgrading its OS packages).
