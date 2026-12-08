# Build and Test Summary: 20261208-librechat-semantic-agent

## Build
- All three images built from the `librechat-agent` branch in the main checkout, on 2026-12-08.
- `start-librechat` exits 0.
- Keycloak bootstrap: clients `starrocks-oauth2` and `librechat` configured.
- The FE has the 8 `oauth2_*` settings plus the client secret.
- Reconciler: 6 users desired. A dry run plans nothing for either the users or the agent logins (`10.250.250.%`).

## Tests
| Suite | Result |
|---|---|
| Host suite | 1012 passed, 6 skipped, 2 failed: both pre-existing and outside this intent (below) |
| `tests/librechat` (after the fixes below) | 22 passed |
| Model server, in the image | 49 passed |
| StarRocks MCP, in the image | 63 passed |

## Live verification (user joe-developer, 2026-12-08)
- **Sign-in**: works. LibreChat redirects to Keycloak and the user is created.
- **Agent**: answered a tpch question from the semantic model, with SQL run in StarRocks.
  - LibreChat opened a connection for this user only (6 StarRocks tools).
  - The StarRocks MCP server logged "Started OAuth2 session for user 'joe-developer'". The OAuth2 login through the FE works.
- The user confirmed: "worked very well".
- **Start and stop on its own** (scenario 5): `stop-librechat` stopped the four module containers and left Keycloak, the StarRocks FE and Polaris running. `start-librechat` brought them back healthy, and both conversations were still in MongoDB.

| Container | Memory under use | Limit |
|---|---|---|
| `librechat` | 442 MiB (346 MiB idle) | 640 MiB |
| `librechat-mongodb` | 198 MiB | 384 MiB |
| `semantic-models-mcp` | 63 MiB | 256 MiB |
| `starrocks-mcp` | 132 MiB | 256 MiB |

## Defects found and fixed in Build and Test
1. **MCP servers refused** (`Domain ... is not allowed`): LibreChat blocks private addresses. Fixed by adding `mcpSettings.allowedDomains` with exactly the two servers.
2. **"none are available" (MCP tools)**: `interface.mcpServers.use: false` removes MCP USE from the roles, and with it the spec's tools. Fixed with `use: true`; create, share and public stay off.
3. **LibreChat at 579 of 640 MiB while idle**: upstream's `npm run backend` keeps npm and cross-env alive. The image now runs `node api/server/index.js` with `NODE_ENV=production` and compose `init: true`.
4. **Schedules error at start**: fixed with `SCHEDULES_DISABLED=true` and `SCHEDULES_SINGLE_PROCESS=true` (one replica).

Each fix updated the code, the tests, `docs/reference/librechat-agent.md` and `knowledge/.../functional-design/librechat-data-agent.md`.

## Pre-existing findings (outside this intent; not changed)
- `tests/airflow/test_workflow_spec.py::test_p5_flat_and_subproject_repositories_round_trip`: Hypothesis generates workflows `R00000000000` and `r00000000000`, which collide on macOS's case-insensitive file system. This is a test-generator issue.
- `tests/workload_env/test_lakehouse_starrocks.py::test_settings_are_complete_or_refused_without_echoing_values`: `infra/workload-python/python/lakehouse_starrocks.py:77` uses `str.isdigit()`, which accepts `'¹'`, and then `int()` raises. The fix would be `isdecimal()` plus ASCII digits only.

## Not run
- Performance and security tests: Security Baseline and Resiliency are off (PoC); NFR stages were skipped.
- Scenario 4 (write refusal) and a second person were not run live. The in-image tests cover the statement guard (63 passed); per-person isolation rests on the per-user connection and the OAuth2 login checked above.

## Ready for Deploy handoff
Yes.
