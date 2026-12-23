# Infrastructure Design: `glossary-mcp`

Plan and answers: `../../plans/glossary-mcp-infrastructure-design-plan.md` (Q1 A).

## Service `glossary-mcp` (in `compose.librechat.yml`, profile `librechat`)
| Item | Value |
|---|---|
| Image | `local/lakehouse-glossary-mcp:1.0.0`, built from `infra/glossary-mcp/Dockerfile`: `python:3.12-slim-bookworm` pinned by digest (as semantic-models-mcp), `requirements.txt` pinned by resolving `mcp==2.3.0`, `pip check`, uid 65532, no git |
| Process | `python -m glossary_mcp.server`, Streamable HTTP on port 8000, path `/mcp`; `/healthz` for the health check |
| Environment | `GLOSSARY_MCP_OPENMETADATA_URL=http://openmetadata:8585/api`, `GLOSSARY_MCP_ALLOWED_HOSTS=glossary-mcp:8000`, `GLOSSARY_MCP_RESOURCE_URL=http://glossary-mcp:8000/mcp`, `GLOSSARY_MCP_AUTHORIZATION_SERVER=http://localhost:8585/mcp` (the issuer OpenMetadata advertises, T-2), `GLOSSARY_MCP_TIMEOUT_SECONDS=${GLOSSARY_MCP_TIMEOUT_SECONDS:-30}` |
| Networks | `librechat` (LibreChat calls it), `openmetadata-web` (it calls OpenMetadata). No egress network: it reaches nothing else |
| Memory | `${GLOSSARY_MCP_MEMORY_LIMIT:-256m}` |
| Restart | `on-failure:3` |
| Volumes | none; no secrets mounted (it holds only the caller's token per request, NFR-3) |
| Ports | none published |

## Network `openmetadata-web` (Q1 A)
- Declared in `compose.librechat.yml` with the same key, `name: lakehouse-local_openmetadata-web`, driver and `driver_opts` (`com.docker.network.bridge.enable_ip_masquerade: "false"`) as `compose.openmetadata.yml`, so either module creates it and the other attaches. A test compares the two declarations (they must stay identical, or Compose refuses the network).
- Members: OpenMetadata's server (`openmetadata`), `glossary-mcp`, and LibreChat (unit 3, for OpenMetadata's own MCP server and OAuth token calls).
- Without OpenMetadata the network exists empty; glossary-mcp starts and each tool answers "OpenMetadata not reachable"; LibreChat and the data agent are unaffected (NFR-4).

## Authentication path
- LibreChat sends the person's OpenMetadata MCP OAuth token as `Authorization: Bearer`; glossary-mcp forwards it unchanged to OpenMetadata's REST API and never stores or logs it.
- Without a token, or when OpenMetadata answers 401, glossary-mcp answers 401 with `WWW-Authenticate: Bearer resource_metadata="http://glossary-mcp:8000/.well-known/oauth-protected-resource"`; that document names OpenMetadata as the authorization server.
- The Host guard accepts only `glossary-mcp:8000` (DNS rebinding protection, as semantic-models-mcp).
- Code generation step 1 checks live that OpenMetadata accepts that token on `/api/v1` (gate).

## glossary-certify (host)
- `./scripts/lakehouse.sh glossary-certify <product> [--env prod|uat] [--dry-run]` runs `scripts/operations/glossary-certify.py` with the host `python3` (standard library only); it imports glossary-mcp's pure modules (`catalog`, `rules`, `evidence`, `scoring`) from `infra/glossary-mcp/`, so those modules use the standard library only.
- It reaches OpenMetadata on `127.0.0.1:${OPENMETADATA_HOST_PORT:-8585}` with a 10-minute admin token signed as `openmetadata-status` does; nothing is stored.

## Monitoring
- Logs: one line per tool call (tool, duration, OpenMetadata status codes), never the token, arguments with values, or data values.
- `librechat-status` lists `glossary-mcp` with its health; `openmetadata-status` keeps the `Glossary setup:` line (unit 1).

## Risks
- OpenSearch out of memory stops term search (`search_metadata`): glossary-mcp's term lookups by name use `/v1/glossaryTerms/name/...` (no search) where it can; tables by term use search and report "search unavailable".
- The two network declarations drifting: covered by the test above.

## Change request 2026-12-22
Unchanged: table onboarding and active focus add tool parameters and change kinds only; no new service, dependency, network, secret or resource limit.
