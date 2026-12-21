# Requirements: OpenMetadata AI agents and MCP servers

Intent `20261221-openmetadata-ai-agents`. Answers: `requirement-verification-questions.md` (Q1 A, Q2 A, Q3 A, Q4 A, Q5 A; Security No, PBT Partial, Resiliency No).

## Intent analysis
- **User request**: "start the agents/MCP in catalog intent". This is the queued `docs/future-work.md` row "The LibreChat data agent in the catalog", agreed 2026-12-18.
- **Request type**: Enhancement. The OpenMetadata catalog gets the platform's AI assets.
- **Scope**: Multiple components:
  - the OpenMetadata sync package and DAG;
  - LibreChat configuration (read only);
  - status script, docs and tests.
- **Complexity**: Moderate. These are new OpenMetadata 2.1.1 entity types the platform hasn't used yet, and there is a new network path from the ingestion container to the MCP servers.

## Goal
OpenMetadata shows the LibreChat data agent the same way it shows the data: what it is, which model it uses, which MCP servers and tools it can call, which data products it serves, and who owns it. The catalog never stores what people asked the agent or the SQL it ran.

## Functional requirements
- **FR-1 MCP servers.** The two MCP servers of `librechat.yaml`, `semantic-models` and `starrocks`, appear in OpenMetadata.
  - They are read live by OpenMetadata's MCP connector, over streamable HTTP.
  - Each one is an `mcpServer` in an MCP service, with its tools, resources and prompts as each server lists them.
  - The StarRocks server is listed without a person's header, because only `oauth2_login` needs one.
- **FR-2 Network path.** Only the new task's container joins the internal LibreChat network (`lakehouse-local_librechat`). Other tasks keep their networks, and no port is published.
- **FR-3 The agent.** The model spec `lakehouse-data-agent` appears as an `aiApplication`, built from `librechat.yaml`:
  - name, label and description;
  - a type that fits a data-analyst chat agent;
  - its primary model;
  - links to its two MCP servers.
- **FR-4 Models.** The agent's models appear as `llmModel` entities in one LLM service for the Anthropic endpoint: `claude-sonnet-5-5` for answers (primary) and `claude-haiku-5-5` for conversation titles. No API key or other secret goes into OpenMetadata.
- **FR-5 Data sources.** The agent's data sources are the OpenMetadata data products whose semantic models it serves. These are the products with a `repo` (both `audit` and `default` today), and the list follows the product files.
- **FR-6 Domain and owner.** These entities get no domain, like the StarRocks services and the `platform-*` DAGs. Their owners are the platform admins, the enabled users of `role-platform-admin`. OpenMetadata allows several owning users.
- **FR-7 No runs.**
  - The sync never writes `agentExecution` or `mcpExecution`.
  - It never copies conversations, questions, SQL or result rows.
  - It doesn't copy the agent's instructions (`promptPrefix`) as a prompt template either.
- **FR-8 Refresh.** A new task in the daily `platform-openmetadata_sync` DAG does the refresh. It doesn't change the other tasks' results.
  - When LibreChat isn't running, the task is skipped and says so, and the catalog keeps the last known state.
  - Stopping LibreChat deletes nothing.
- **FR-9 Removal.** An MCP server or model spec that is gone from `librechat.yaml` is soft-deleted from the catalog. So are the links to it.
- **FR-10 Status and docs.**
  - `openmetadata-status` shows a line for the agent catalog: what is cataloged, and when it was last refreshed or skipped.
  - The reference docs, the platform admin journey, `future-work.md` and `CHANGELOG.md` are updated.
- **FR-11 Failures.** If the task fails, it fails the DAG run after the other tasks, as the grants task does. The report names what failed and never includes a secret.

## Non-functional requirements
- **NFR-1 Least access.** The new task uses the existing sync bot token. The MCP servers are reached without a person's identity or credentials, and no new StarRocks or Keycloak account is created.
- **NFR-2 Memory and time.** The task works within the DAG's existing per-task container limit (1536 MiB), runs one task at a time, and adds at most a few minutes.
- **NFR-3 Idempotent.** A second run with nothing changed makes no changes in OpenMetadata.
- **NFR-4 Tests.** Host tests cover the pure mapping from `librechat.yaml` and the product files to the catalog entities. PBT Partial applies (PBT-02, 03, 07, 08, 09) to the pure functions and to any round-trip.

## Open points for a trial in Code Generation
1. Whether the MCP connector runs in the DAG's ingestion container against both servers, including:
   - whether the StarRocks server's FastMCP host or origin checks accept the ingestion container;
   - what the connector names the entities.
2. Whether an `llmService` for Anthropic can be created without any credential, and which `modelType` and `applicationType` values fit.
3. Whether `aiApplication.dataSources` accepts data product references, and how `mcpServers` and `usedByApplications` link once the connector has made the servers.
4. Whether the platform admins can own these entity types as several users.
5. How the task detects that LibreChat is running, so it can tell a skip from a failure.

## Out of scope
- OpenMetadata's own MCP server for the agent, which is a separate `future-work.md` row.
- AI governance policies and frameworks.
- Agent or MCP executions and usage metrics.
- Other AI applications.
