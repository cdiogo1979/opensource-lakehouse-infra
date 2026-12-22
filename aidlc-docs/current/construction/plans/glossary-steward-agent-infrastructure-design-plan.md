# Infrastructure Design Plan: unit 3 `glossary-steward-agent`

Design: `../glossary-steward-agent/functional-design/` (approved 2026-12-21). Local Docker Compose platform. Unit 2's deployment (`../glossary-mcp/infrastructure-design/deployment-architecture.md`) already places librechat on `openmetadata-web`.

## Steps
- [x] Deployment environment: the LibreChat module (`compose.librechat.yml`, `librechat.yaml`), started by `start-librechat`
- [x] Compute: no new container; LibreChat's memory limit unchanged (the agent is configuration)
- [x] Storage: the OAuth client record in `.runtime/credentials/`; per-person MCP tokens in LibreChat's MongoDB (LibreChat's own token store, encrypted with its `CREDS_KEY`)
- [x] Messaging: none
- [x] Networking: networks, allow-list, OAuth URLs (browser and server side), redirect URIs
- [x] Monitoring: `librechat-status` line for the sign-in client
- [x] Shared infrastructure: OpenMetadata's MCP server and OAuth endpoints

## Categories evaluated
| Category | Decision | Justification |
|---|---|---|
| Deployment | model spec + two `mcpServers` entries in `librechat.yaml`, edited in place (single-file bind mount) | C1, C7 |
| Compute | none new | NFR-4 |
| Storage | client id file (public client: no secret); tokens in LibreChat's store | T-2 |
| Networking | librechat joins `openmetadata-web`; `allowedDomains` + `http://openmetadata:8585`, `http://localhost:8585`, `http://glossary-mcp:8000` | T-2: LibreChat checks OAuth URLs against the list |
| Monitoring | status says registered / not registered / OpenMetadata down | AR-14 |

## Questions
None: the open choices (model, approval, start, network, one client) were decided in functional design (unit 3 Q1 to Q3, AR-14) and unit 2 (Q1 A).
