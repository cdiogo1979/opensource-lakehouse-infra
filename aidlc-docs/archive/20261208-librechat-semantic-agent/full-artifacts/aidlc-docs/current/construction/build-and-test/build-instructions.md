# Build Instructions: LibreChat data agent

## Prerequisites
- The platform runs with StarRocks enabled (`.env`), and Keycloak and the StarRocks FE are healthy.
- `.runtime/credentials/anthropic-api-key` exists (mode 0600). `prepare-librechat.py` refuses to start without it.
- The `python3` on `PATH` has PyYAML: the setup scripts import it. If the first `python3` on `PATH` lacks it (for example Homebrew Python), put a Python that has it first. Don't put all of `/usr/bin` first: its LibreSSL `openssl` can't read certificate extensions (`-ext`), and the TLS checks fail.

## Build steps
1. `scripts/lakehouse.sh start` (core, StarRocks with the FE OAuth2 settings, agent logins through the reconciler).
2. `scripts/lakehouse.sh start-librechat`:
   - prepares the runtime and `librechat.env`;
   - runs the Keycloak bootstrap (clients `starrocks-oauth2` and `librechat`);
   - reconciles the StarRocks users;
   - then `up --build -d` for `librechat`, `librechat-mongodb`, `semantic-models-mcp` and `starrocks-mcp`.
3. The command builds `local/lakehouse-librechat:v0.8.9`, `local/lakehouse-semantic-models-mcp:1.0.0` and `local/lakehouse-starrocks-mcp:058051b`.

## Verify the build
- The command ends with "LibreChat is ready at http://127.0.0.1:3080".
- `scripts/lakehouse.sh librechat-status` shows all four services healthy.
- The LibreChat log shows `[MCP] Initialized with 2 configured servers` and has no "Domain ... is not allowed" errors.

## Troubleshooting
- **"Domain ... is not allowed"**: the MCP server is missing from `mcpSettings.allowedDomains` in `infra/librechat/librechat.yaml`.
- **"none are available" (MCP tools)**: `interface.mcpServers.use` must be `true`.
- **`patch-openid-http.cjs` fails the build**: the upstream openid code no longer matches. Check the image version before changing the patch.
