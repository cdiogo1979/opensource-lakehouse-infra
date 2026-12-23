# Code Generation Plan: unit 2 `glossary-mcp`

Single source of truth for this unit's code generation. Design: `../glossary-mcp/functional-design/` and `../glossary-mcp/infrastructure-design/` (approved 2026-12-21). Requirements: GR-2 to GR-9, FR-2 to FR-13, FR-16, NFR-1 to NFR-5. Branch `om-glossary`, one commit for the unit.

## Context
- Brownfield; pattern `infra/semantic-models-mcp/` (package, Dockerfile, pinned requirements, tests in `tests/<package>/`, an in-image test script in `scripts/verify/`).
- Depends on unit 1 objects by name; on OpenMetadata 2.1.1 REST and its MCP tool schemas (for the calls change sets produce).
- Used by unit 3 (MCP server entry `glossary`, skill files).
- Pure modules (`catalog`, `rules`, `evidence`, `scoring`, `changes`, `envelope`) use the standard library only, so `glossary-certify` imports them on the host.

## Steps
- [x] **Step 1 Token trial (live, gate)**: a script in the scratchpad (not the repo) registers a temporary public OAuth client at OpenMetadata's `/mcp/register` with redirect `http://127.0.0.1:<free port>/callback`, prints the authorize URL; **you sign in once in the browser** as a tpch owner (e.g. `maria-owner`); it exchanges the code at `/mcp/token`, then calls `GET /api/v1/users/loggedInUser`, `GET /api/v1/tables/name/<tpch_orders>` and the profile endpoint with that token, and prints only status codes and the user name. Cleanup: the client row deleted in OpenMetadata's Postgres (as T-2; no API), the token dropped from memory. It also saves OpenMetadata's MCP `tools/list` schemas (read-only) to `tests/glossary_mcp/fixtures/openmetadata-mcp-tools.json` for the contract tests. **Gate**: if `/api/v1` refuses the token, stop and ask for a decision before step 2.
- [x] **Step 2 Package skeleton**: `infra/glossary-mcp/` with `Dockerfile` (as semantic-models-mcp, no git), `requirements.txt` (resolved from `mcp==2.3.0`), `glossary_mcp/__init__.py`.
- [x] **Step 3 `catalog.py`**: OpenMetadata JSON → Table, Column, Term, Edge, Profile, Sample, Caller; column state (BR-1, BR-2); type families.
- [x] **Step 4 `rules.py`**: BR-2 to BR-8 findings; `check_entity` (BR-6); layer proposal (BR-7); core rule (BR-8).
- [x] **Step 5 `evidence.py`**: edge verdicts (BR-9), profile comparison (BR-10), propagation candidates and multi-source proposals (BR-11, BR-12).
- [x] **Step 6 `scoring.py`**: coverage, meaningful coverage, eligibility, queue (BR-19 to BR-21); certify plan (BR-22).
- [x] **Step 7 `changes.py`**: change validation (BR-13), calls for OpenMetadata's MCP `create_entity`/`patch_entity` (BR-14), refresh (BR-15), blocking (BR-16), versions, digest and verification (BR-17), uat copy (BR-18).
- [x] **Step 8 `envelope.py` and `om_client.py`**: results with `unknowns` and `notes`; REST client with the caller's token per call, 401/403/404 handling (BR-23), no logging of tokens or values.
- [x] **Step 9 `server.py`**: the twelve tools, `/healthz`, `/.well-known/oauth-protected-resource`, 401 with `WWW-Authenticate`, Host guard, one log line per call.
- [x] **Step 10 Tests (host)**: `tests/glossary_mcp/` with Hypothesis strategies and the nine properties of business-rules.md, examples per rule, a fake OpenMetadata REST for the tools' read paths, contract tests that every generated call matches the saved OpenMetadata MCP tool schemas.
- [x] **Step 11 Tests (image)**: `scripts/verify/glossary-mcp-tests.sh` runs the suite and the MCP-level tests (tool list, 401 without token, Host guard) inside the image.
- [x] **Step 12 `glossary-certify`**: `scripts/operations/glossary-certify.py` (admin token as openmetadata-status, BR-22, `--dry-run`, expiries), the `glossary-certify` command in `scripts/lakehouse.sh` (usage line), tests with the fake.
- [x] **Step 13 Compose and scripts**: service `glossary-mcp` and network `openmetadata-web` in `compose.librechat.yml`; `glossary-mcp` in `LIBRECHAT_SERVICES` and `librechat-status`; a test that the two network declarations are identical; LibreChat's own network membership and MCP entries stay for unit 3.
- [x] **Step 14 Documentation**: `docs/reference/openmetadata.md` (`glossary-certify`); `aidlc-docs/current/construction/glossary-mcp/code/summary.md`. The agent reference page is unit 3 (FR-15).
- [x] **Step 15 Run the tests**: the host suite and `scripts/verify/glossary-mcp-tests.sh` (builds the image); fix failures.
- [x] **Step 16 Commit**: one local commit on `om-glossary` for unit 2 (not pushed).

Live checks of the tools against tpch wait for Build and Test.

## Step 1 result (2026-12-21): PASS, gate open
- Sign-in as `maria-owner` through `/mcp/authorize`; `/mcp/token` 200; the access token is an OpenMetadata JWT (`iss open-metadata.org`, `sub maria-owner`, `tokenType OM_USER`), lifetime 600 s, with a refresh token.
- With it on `/api/v1`: `users/loggedInUser` 200 (`maria-owner`, team `default-owner`), table 200, `tableProfile/latest` 200, `sampleData` 200, lineage 200. OpenMetadata applies the person's permissions as for its UI.
- OpenMetadata MCP `tools/list` (17 tools) saved to `tests/glossary_mcp/fixtures/openmetadata-mcp-tools.json`.
- Cleanup: token revoked (200); the two trial clients (one from a run that failed before the sign-in) deleted from `oauth_clients` with their refresh token and code (cascade); all four `oauth_*` tables empty, as before.
- Consequence: tokens last 10 minutes, so LibreChat must refresh them (unit 3 checks the refresh in Build and Test).


## Traceability
| Steps | Requirements |
|---|---|
| 1 | FR-2 (gate), NFR-3 |
| 3 to 7 | GR-2 to GR-9, FR-4 to FR-13, NFR-1, NFR-2 |
| 8, 9 | FR-2, FR-9, FR-16, NFR-3 |
| 10, 11, 15 | NFR-5, PBT-02/03/07/08/09 |
| 12 | GR-8, FR-12 |
| 13 | NFR-4 |

## Outcome (2026-12-21)
- Steps 2 to 15 done; files in `../glossary-mcp/code/summary.md`.
- Tests: `tests/glossary_mcp` 43 passed on the host; in the image (`scripts/verify/glossary-mcp-tests.sh`) 40 passed, 1 skipped (compose test, no PyYAML there); host suite 1354 passed, 6 skipped.
- Changed during generation: propagation passes over the edges read until nothing new (instead of a hop frontier: a term mapped upstream reaches the table itself); derivatives through aggregates proposed as measures; the server uses the MCP SDK's resource-server support (401, protected-resource document) with a token verifier asking OpenMetadata.
