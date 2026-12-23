# Infrastructure Design Plan: unit 2 `glossary-mcp`

Design: `../glossary-mcp/functional-design/` (approved 2026-12-21). Local Docker Compose platform (no cloud). Pattern: `semantic-models-mcp` in `compose.librechat.yml`.

## Steps
- [x] Deployment environment: the local Compose platform, profile `librechat`
- [x] Compute: one container, image `local/lakehouse-glossary-mcp:1.0.0`, Python 3.12 slim, `mcp` 2.3.0, memory limit
- [x] Storage: none (stateless; no volume)
- [x] Messaging: none (synchronous MCP calls)
- [x] Networking: networks, host names, Host allow-list, OAuth metadata
- [x] Monitoring: health check, logs without tokens, status line
- [x] Shared infrastructure: the OpenMetadata network shared with the OpenMetadata module; `glossary-certify` on the host

## Categories evaluated
| Category | Decision | Justification |
|---|---|---|
| Deployment environment | Compose profile `librechat`, started by `start-librechat` | Same module as the agent (NFR-4) |
| Compute | 1 container, `mem_limit ${GLOSSARY_MCP_MEMORY_LIMIT:-256m}`, uid 65532 | As the other MCP servers; stateless |
| Storage | none | Stateless change sets (Application Design Q3 A) |
| Messaging | none | Request/response only |
| Networking | Q1 below | |
| Monitoring | health `/healthz`, stdout logs (no token, no data values), `librechat-status` line | As semantic-models-mcp |
| Shared | `lakehouse-local_openmetadata-web` (Q1); certify reuses the pure modules on the host | NFR-3 |

## Questions

### Q1 OpenMetadata network when the modules start separately
A) Declare `openmetadata-web` in `compose.librechat.yml` exactly as in `compose.openmetadata.yml`; whichever module starts first creates it; glossary-mcp always runs and answers "OpenMetadata not reachable" without it
B) An overlay file used by `start-librechat` only when OpenMetadata runs
[Answer]: A (wizard, 2026-12-21)
