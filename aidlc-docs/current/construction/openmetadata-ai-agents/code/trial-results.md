# Trial Results: openmetadata-ai-agents (Code Generation step 1)

Run 2026-12-21, 11:40 to 12:05 UTC, against the live platform:
- OpenMetadata 2.1.1;
- the ingestion image 2.1.1;
- LibreChat v0.8.9, started for the trial and stopped again.

Writes went only to `trial_mcp`, `trial_anthropic` and `trial-agent`, and all three were hard-deleted afterwards. The catalog has no MCP or LLM services, servers, models or applications left.

## Before the trial (platform)
- **StarRocks FE:** it was down. It had been OOM-killed at its 3 GiB limit on 2026-12-18 at 20:30 UTC, and had stayed down for about 2.5 days. `start-librechat` refused to run. With the user's approval, `lakehouse.sh start` brought it back.
- **Container DNS:** the resolver 192.168.5.2 answers A queries but fails AAAA queries, so musl (Alpine) lookups fail. As a result:
  - `apk` fails in every Alpine-based build;
  - `start-librechat`'s `up --build` fails at `apk upgrade`.

  LibreChat was started with the same Compose command and `--no-build`, on the existing `local/lakehouse-librechat:v0.8.9` image. This is a platform finding, outside this intent.
- **OpenMetadata restart:** OpenMetadata restarted once at 11:39. While the JVMs started, it waited 87 s for a database connection, and the host load rose from 2 to 10. It was healthy again after about 2 minutes.

## Results
| Point | Result | Effect on the design |
|---|---|---|
| T-1 connector | Pass, with a finding. With `DirectConnection` on `openmetadata-ingest` plus `lakehouse-local_librechat`, both servers connected and the workflow reported SUCCESS with 0 errors. `semantic-models` lists `list_models` and `describe_model`. `starrocks` lists `read_query`, `table_overview`, `db_summary`, `set_session_db`, `oauth2_login` and `oauth2_logout`, with no header needed. Neither has resources or prompts. The descriptions are the server's own `<name> <version>` (`lakehouse-semantic-models`, `mcp-server-starrocks 4.2.7`). OpenMetadata masks `connectionConfig.url` in reads. **Finding:** the connector does not create its service; the sink fails with "Entity not found: mcpService" until the service exists. | None: the sync PUTs `librechat_mcp` before the connector runs (already planned) |
| T-1b connector rerun | Pass. A description and owners PATCHed on a server survive a rerun. A rerun with nothing changed keeps the version. **Finding:** the rerun clears `usedByApplications` on the server. | The sync writes no reverse links (finding F-3) |
| T-2 LLM service | Pass. `llmService` type `Anthropic` with connection `{"type": "Anthropic"}` and no key is accepted; OpenMetadata fills `baseURL` and `timeout` defaults. `llmModel` PUT works with `service`, `modelProvider`, `providerModelId` and `baseModel`. | None |
| T-3 application | Pass, with findings. `applicationType` `DataAnalyst`, `developmentStage` `Production`, and `primaryModel` (FQN) work. `mcpServers` (references) are returned with their FQNs. `dataSources` takes `dataProduct` references, but they are stored as id and type only, without names. `modelConfigurations` items are `{model: reference, purpose}`, with purposes `Primary`, `Reasoning`, `Embedding`, `CodeGeneration`, `Fallback` and `CostOptimization`. **Finding:** `framework.name` is an enum (LangChain, LlamaIndex, AutoGen, CrewAI, Semantic Kernel, Haystack, Custom), so it has no LibreChat value. | Compare `dataSources` and `modelConfigurations` by id. Mark the sync's applications with `sourceCode: infra/librechat/librechat.yaml`, with `framework {name: Custom, language: JavaScript}` (F-1). Titles purpose: F-2 |
| T-4 owners | Pass, with a finding. Several users own the services and the application. **Finding:** servers and models do not inherit their service's owners; they show none. | Owners decision: F-4 |
| T-5 probe | Pass. An MCP `initialize` POST gets HTTP 200 (`text/event-stream`) from each running server. With LibreChat stopped, the names don't resolve (`gaierror`), with or without the LibreChat network. The network `lakehouse-local_librechat` stays after `stop-librechat`, but it doesn't exist before the first `start-librechat`. | The DAG attaches the network only when it exists. An unreachable server is a name or connection error. |
| Owners source | `isAdmin` users are `admin` (built-in) and `platform-admin`. The access sync's own admin set leaves out `admin` and the bots (`PROTECTED_USERS`). | Owners = the access sync's admin set (`platform-admin` today) |

## Findings for the gate
- **F-1 Marker:** applications count as the sync's when `sourceCode` is `infra/librechat/librechat.yaml`. `framework` is set to `Custom` with language `JavaScript`. This changes BR-A6 and the domain entities' "framework LibreChat".
- **F-2 Titles model purpose:** there is no "titles" purpose. The options are `CostOptimization`, or keeping Haiku only as a model in the LLM service, without an application link.
- **F-3 Reverse links:** the connector wipes `usedByApplications`, and `usedByAgents` is not derived. The sync writes forward links only, on the application.
- **F-4 Owners on servers and models:** they are not inherited, unlike what Q2's answer assumed. The options are to set the admins on servers and models too, or to leave them unowned and rely on their service's owners.

## Gate decisions (user, 2026-12-21)
- **D-1** (F-4): the platform admins own every entity: both services, each MCP server, each LLM model and the application. This replaces Q2 A.
- **D-2** (F-2): Haiku is linked to the application with purpose `CostOptimization`, and its description says it writes conversation titles.
- **F-1 and F-3 adopted as proposed:** the marker is `sourceCode`, and there are forward links only.
