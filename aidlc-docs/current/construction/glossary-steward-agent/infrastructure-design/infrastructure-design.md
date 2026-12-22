# Infrastructure Design: `glossary-steward-agent`

## LibreChat configuration (`infra/librechat/librechat.yaml`)
| Item | Value |
|---|---|
| `mcpSettings.allowedDomains` | add `http://openmetadata:8585`, `http://localhost:8585`, `http://glossary-mcp:8000` |
| `mcpServers.openmetadata` | title `OpenMetadata as you`, `streamable-http`, `http://openmetadata:8585/mcp`, `requiresOAuth: true`, timeout 120000 |
| `mcpServers.glossary` | title `Glossary rules`, `streamable-http`, `http://glossary-mcp:8000/mcp`, `requiresOAuth: true`, timeout 120000 |
| `oauth` (both) | `authorization_url: http://localhost:8585/mcp/authorize` (browser), `token_url: http://openmetadata:8585/mcp/token` (server), `client_id`: `${OPENMETADATA_MCP_CLIENT_ID}` for `openmetadata`, `${GLOSSARY_MCP_CLIENT_ID}` for `glossary` (written out for each server, no shared YAML anchor; FR-20, change request 2026-12-22), `redirect_uri: http://127.0.0.1:${port}/api/mcp/<server>/oauth/callback`, `scope: openid profile email offline_access`, `token_exchange_method: DefaultPost`, `skip_code_challenge_check: false` |
| model spec | `glossary-steward`, label `Glossary Steward`, `anthropic` / `claude-sonnet-5-5`, `mcpServers: [openmetadata, glossary]`, not default, starters: "Show my work queue", "Onboard a table: layer, lifecycle and description" (change request 2026-12-22), "Map the columns of a table to glossary terms", "Change the glossary: improve, move, combine, split or remove terms" (glossary management, GM3-Q3 A) |
| `promptPrefix` | the assembled skills between `# BEGIN glossary-steward (generated)` and `# END …` markers |

Neither server is `startup: true`: both need a person's token, so LibreChat connects when a person signs in.

## Compose (`compose.librechat.yml`)
- `librechat.networks`: add `openmetadata-web` (declared in unit 2).
- `librechat.depends_on`: add `glossary-mcp: service_healthy`.
- No memory change; the contract test's memory sum stays ≤ 1792.

## Sign-in client (C7)
- `scripts/setup/register-openmetadata-mcp-client.py` (change request 2026-12-22, FR-20): reads `.runtime/credentials/openmetadata-librechat-oauth-client.json`, now `{"clients": {"openmetadata": {client_id, redirect_uris}, "glossary": {...}}}`; a record in the earlier format (`client_id`, `redirect_uris` at the top) is read as the `openmetadata` client. For each server whose client is missing, or whose redirect URIs do not contain the wanted one (the port changed), and when `http://127.0.0.1:8585/mcp/register` answers, it registers `{client_name: "LibreChat Glossary Steward (<server>)", redirect_uris: [that server's callback], grant_types: [authorization_code, refresh_token], response_types: [code], token_endpoint_auth_method: none}` and writes the record (mode 0600, atomic) in the new format. If OpenMetadata does not answer, it keeps any record and says so; exit 0 either way. OpenMetadata has no API to delete a client, so a replaced client stays registered and unused.
- `start_librechat`: runs it before `prepare-librechat.py`.
- `prepare-librechat.py`: writes `OPENMETADATA_MCP_CLIENT_ID` and `GLOSSARY_MCP_CLIENT_ID` from the record, each `not-registered` when missing (LibreChat then shows a failed sign-in for the two servers; the data agent works).
- `librechat-status`: one line per server, `glossary-steward sign-in client (<server>) <id prefix>… registered` / `not registered (start OpenMetadata, then start-librechat)`.
- `reset` removes `.runtime/` with everything else, so client and OpenMetadata reset together.

## Security
- Each person signs in as themselves; OpenMetadata enforces their rights on every read and write (NFR-3). No service token reaches the agent.
- The public client has no secret; PKCE (S256) is used.
- Network `openmetadata-web` has no outbound NAT; the browser reaches OpenMetadata only on loopback.
