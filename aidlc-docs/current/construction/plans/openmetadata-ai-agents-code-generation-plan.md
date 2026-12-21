# Code Generation Plan: openmetadata-ai-agents

This plan is the single source of truth for Code Generation of this unit. The code goes in the worktree `../infra-om-ai-agents`, branch `om-ai-agents`, never under `aidlc-docs/`. Design: `construction/openmetadata-ai-agents/functional-design/` (BR-A1 to BR-A9, trial points T-1 to T-5).

## Unit context
- **Requirements**: FR-1 to FR-11, NFR-1 to NFR-4. There are no user stories (skipped).
- **Dependencies**:
  - the access sync, which must have run first (data products, `isAdmin`);
  - the LibreChat module (its MCP servers, read only);
  - the ingestion image 2.1.1 (MCP connector).
- **Interfaces**:
  - OpenMetadata REST through `om_client.OpenMetadata`, with the sync bot;
  - `workflows.run_workflows`;
  - the DAG's `run_task` contract (exit 3 = skip).

## Steps

- [x] **Step 1: Trial (gate).** Done 2026-12-21; results and decisions D-1, D-2 in `code/trial-results.md`. The trial starts LibreChat (`start-librechat`) and runs throwaway scripts from the scratchpad. It writes to OpenMetadata only under the trial names `trial_mcp`, `trial_anthropic` and `trial-agent`, and deletes them afterwards (hard delete).
  - **T-1:** run the ingestion image on `openmetadata-ingest` plus `lakehouse-local_librechat`, using an MCP workflow with `DirectConnection` to both servers. Check:
    - the tools, resources and prompts that arrive;
    - the StarRocks server without the header;
    - the host checks.
  - **T-2:** PUT an `llmService` of type Anthropic with no credential, then PUT a model under it.
  - **T-3:** PUT an `aiApplication` with:
    - `dataSources` pointing at the `audit` and `default` data products;
    - `mcpServers` and `primaryModel`;
    - two `modelConfigurations`;
    - `framework` set to LibreChat.

    Then read it back, and check `usedByApplications` and `usedByAgents` on the servers and models.
  - **T-4:** set several admin users as owners on the services and the application.
  - **T-5:** probe each server with an MCP `initialize` POST, once running and once with LibreChat stopped. Then stop LibreChat again.
  - **Gate:** the results are written to `construction/openmetadata-ai-agents/code/trial-results.md`. Any finding that changes the design is presented for a decision before Step 2.
- [x] **Step 2: Pure model** in `infra/openmetadata/lakehouse_openmetadata/agents_model.py` (new). It holds:
  - the specs and `Desired`;
  - the functions `server_name`, `desired` (with the config errors of BR-A7) and `mcp_connection`;
  - `description_patch` with the defaults of BR-A5;
  - `application_body` and `application_patch`;
  - `owners_patch` and `to_delete`.

  It does no I/O.
- [x] **Step 3: Model tests** in `tests/openmetadata/test_agents_model.py` (new). These are examples plus Hypothesis properties:
  - every property of business-rules.md;
  - generators for `librechat.yaml`-shaped configs and current states (PBT-02, 03, 07, 08, 09);
  - a test on the real `infra/librechat/librechat.yaml`.
- [x] **Step 4: Task.**
  - `infra/openmetadata/lakehouse_openmetadata/agents.py` (new): `probe`, and `AgentsSync`, which:
    - ensures the services and owners;
    - runs the connector;
    - checks the servers;
    - ensures the models and applications;
    - writes the descriptions;
    - soft-deletes;
    - builds the report.
  - `configs.py`: `mcp_config(servers, secrets, endpoints)`, plus the `librechat.yaml` path setting.
  - `__main__.py`: the task `agents`, which raises `Skip` when no server is reachable and raises when `failed` is not empty.
  - `tests/openmetadata/test_agents_sync.py` (new) uses a fake OpenMetadata and a fake connector. It covers:
    - skip;
    - partial failure with no writes;
    - first run;
    - second run with no writes;
    - soft-deletes;
    - people's descriptions kept;
    - no secrets or instructions in the report.
- [x] **Step 5: DAG and status.**
  - `infra/airflow/platform_dags/openmetadata_sync.py`:
    - `TASK_SECRETS["agents"] = ("sync-bot-token",)`;
    - a read-only mount of `infra/librechat/librechat.yaml`, at a host path no other bind uses;
    - `networks("agents")` adds `lakehouse-local_librechat`, but only when that network exists, so the task can still skip;
    - the task `agents` after `access` with `NONE_FAILED`;
    - the description updated.
  - `tests/openmetadata/test_runtime.py`: the task order, the mounts with no duplicate host paths, and the networks per task.
  - `scripts/operations/openmetadata-status.py`: a line "Agent catalog: ..." with the servers and tools, agents and models from OpenMetadata.
- [x] **Step 6: Docs.**
  - `docs/reference/openmetadata.md`: a section "AI agents and MCP servers", the task row, the mermaid diagram, and configuration.
  - `docs/reference/librechat-agent.md`: what is cataloged and what never is.
  - `docs/journeys/platform-admin.md`: a row for it.
  - `docs/future-work.md`: the row removed and "what exists today" updated.
  - `CHANGELOG.md`: Unreleased, Added, plus an Upgrade step to recreate Airflow.
  - Then run the OpenMetadata and Airflow test suites and the host suite.

## Not changed (unless the trial says otherwise)
`infra/librechat/librechat.yaml` and `compose.librechat.yml` stay unchanged, and so do the StarRocks and Keycloak accounts and the other DAG tasks.
