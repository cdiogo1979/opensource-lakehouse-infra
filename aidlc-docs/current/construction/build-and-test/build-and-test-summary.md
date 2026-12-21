# Build and Test Summary: openmetadata-ai-agents

## Build Status
No image was built: the task runs in the pinned ingestion image 2.1.1. Inside that image, the new modules import, the real `librechat.yaml` gives no problems (2 servers, 2 models), and the generated MCP workflow configuration passes OpenMetadata's `OpenMetadataWorkflowConfig` validation.

## Unit tests
- `test_agents_model.py` (13) and `test_agents_sync.py` (13): pass. `tests/openmetadata` and `tests/librechat`: 156 passed.
- **Host suite** (`PATH` with the venv's `python3`, JupyterHub token broker module left out): **1365 passed, 7 skipped, 0 failed**.
  - `tests/jupyterhub/test_unit2_token_broker.py` can't be collected in the test venv, which has no `jupyterhub`. It fails the same way on `main`.
  - The workload_env Hypothesis failure noted in the last intent did not appear in this run.
- `scripts/verify/docs-links.py`: 29 files, no broken links.

## Integration tests (live, worktree code through the DAG's own `run_task`, 2026-12-21)
| Check | Result |
|---|---|
| 1. LibreChat stopped | `AirflowSkipException`: "LibreChat isn't running (no MCP server answers)". Nothing written; about 1 s |
| 2. Run 1 (LibreChat up) | Success in 12 s. 2 servers with 8 tools, 2 models, 1 agent; 0 failed, 0 notes. Created: `librechat_mcp` with `semantic-models` (2 tools) and `starrocks` (6 tools), `anthropic` with `claude-sonnet-5-5` and `claude-haiku-5-5`, and `lakehouse-data-agent`. The agent is Data Analyst, Production, with purposes Primary and CostOptimization, both servers, data sources `audit` and `default`, and `sourceCode` `infra/librechat/librechat.yaml`. Owner `platform-admin` on all seven entities. The sync's descriptions replaced the connector's. No `apiKey` on either service |
| 3. Run 2 | `changed: []`, `deleted: []`; no new versions (the MCP service PUT included) |
| Defect found | The application's references were stored as PATCHed: id and type only, with no names (`primaryModel.name` was empty). Fixed: the references now carry `name` and `fullyQualifiedName` and are compared by id and FQN, while owners are compared by id only; a property test was added. Run 3 wrote the agent once (`changed: [lakehouse-data-agent]`); now every link resolves to its FQN. Run 4: `changed: []` |
| 4. Removal | Worktree `librechat.yaml` with titles off and `starrocks` removed: `deleted: [librechat_mcp.starrocks, anthropic.claude-haiku-5-5]`, and the agent is left with 1 server and 1 model. File restored: both come back (connector and restore), a single live `starrocks` server with its owner and description. Next run: `changed: []` |
| 5. One server down | `starrocks-mcp` stopped: the task fails with "MCP server starrocks: not reachable" and writes nothing (`changed: []`). Container started again |
| 6. Status | `openmetadata-status`: "Agent catalog: Lakehouse Data Agent; 2 MCP server(s) with 8 tool(s); 2 model(s)" |
| Read access | `lakehouse-read-all` (live policy) already holds `aiApplication`, `llmModel` and `mcpServer`. The services stay admin-only, and `agentExecution` and `mcpExecution` are excluded |
| Not run | The OpenMetadata UI (left to the user), the memory peak of the task container (not measured; the runs take 9 to 12 s), and the DAG in Airflow itself (`main` has no `agents` task until the merge; deploy step) |

LibreChat was stopped again afterwards. The catalog keeps the entities from these runs, which are the same ones the DAG writes after the merge.

## Platform findings (outside this intent)
- **StarRocks FE OOM:** the FE was OOM-killed on 2026-12-18 at 20:30 UTC and stayed down until 2026-12-21; the DAG's runs on the 19th, 20th and 21st failed. Brought back with `lakehouse.sh start`.
- **Container DNS:** AAAA lookups fail through the VM resolver (192.168.5.2), so musl and `apk` fail in Alpine builds, and `start-librechat` (`up --build`) fails at `apk upgrade`.
- **OpenMetadata restart:** OpenMetadata restarted once at 11:39 after an 87 s database connection wait under load.

## Overall Status
Ready for the deploy handoff.
