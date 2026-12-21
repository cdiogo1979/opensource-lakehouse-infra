# Business Logic Model: openmetadata-ai-agents

## Task `agents` (DAG `platform-openmetadata_sync`)
Position: after `access` with `NONE_FAILED`, like `grants`. The data products and the platform admins' `isAdmin` flags must exist first.

The DAG runs the container on `openmetadata-ingest`, plus the internal LibreChat network (`lakehouse-local_librechat`) for this task only. It mounts `librechat.yaml` and the product files read-only, and the secret `sync-bot-token`.

```text
read librechat.yaml + product files  ->  Desired (pure)
      |
probe each MCP server URL (short timeout)
      |-- none reachable  -> Skip("LibreChat isn't running; the agent catalog is left as it is")
      |-- some, not all   -> fail, naming the unreachable server(s); nothing written
      v
ensure MCP service librechat_mcp (connection from Desired.servers), owners
run the MCP connector workflow (metadata, service librechat_mcp)
      |-- workflow error or a server written with a connection error -> fail after the puts below are skipped
      v
ensure LLM service anthropic, owners; ensure each LLM model
ensure each AI application (links to servers, models, data products), owners
soft-delete what left librechat.yaml (servers, models, applications with the sourceCode marker)
      v
report (names and counts) -> task log; failed non-empty -> task fails
```

## Steps
1. **Desired.**
   - `agents_model.desired(librechat_config, products, admins)` is pure and deterministic, and returns sorted lists.
   - These problems are collected as failures, and the task stops before any write:
     - a spec names an unknown server;
     - a server's transport isn't HTTP;
     - a spec has no model.
2. **Probe.**
   - Each server URL gets a minimal MCP `initialize` POST with a timeout of a few seconds. Any HTTP answer, even an error status, counts as reachable; a connection refusal, DNS failure or timeout counts as unreachable. Trial T-5 fixes the exact check.
   - Unreachable everywhere means a skip; unreachable somewhere means a failure (Q1).
3. **MCP service.**
   - `PUT /v1/services/mcpServices` with the connection built from Desired.
   - Owners are set by PATCH when they differ from the platform admins.
4. **Connector.**
   - `run_workflows([configs.mcp_config(...)], "metadata")`, the same runner the `metabase` task uses.
   - Server descriptions are left to the PUT semantics: a non-empty description is kept.
   - After the run, the sync reads each server back. A server whose description holds the connector's connection-error text, or whose tools are empty while the server advertises tools, is a failure for that server.
5. **Descriptions.** For each server, model and application, the sync PATCHes `description` only when the current one is empty or a default (BR-5).
6. **LLM service and models.**
   - The service is PUT without a credential, and its owners are patched.
   - Each model is PUT with `service: anthropic`, `modelProvider` and `providerModelId`.
7. **Applications.**
   - Each application is PUT if missing.
   - Fields that differ are PATCHed:
     - `displayName`, `applicationType`, `primaryModel`, `modelConfigurations`;
     - `mcpServers`, `dataSources`, `framework`, `sourceCode`, `owners`.
   - References are compared by id, because `dataSources` and `modelConfigurations` come back as id and type only (trial T-3).
   - A data product that doesn't exist in OpenMetadata yet is left out and noted, not failed. The access sync creates it on its next run.
8. **Soft-deletes (BR-6).** These are soft-deleted (`DELETE` without `hardDelete`):
   - servers of `librechat_mcp` whose name is not in Desired;
   - models of `anthropic` that are not in Desired;
   - applications with `sourceCode` `infra/librechat/librechat.yaml` whose name is not in Desired.
9. **Report.** Logged as JSON. A non-empty `failed` raises at the end, so the DAG run fails after the other tasks.

## Idempotence
A second run with nothing changed does the following:
- the connector's PUTs produce no new versions;
- the sync PATCHes nothing, because it compares before it writes;
- nothing is deleted;
- the report's `changed` and `deleted` are empty.
