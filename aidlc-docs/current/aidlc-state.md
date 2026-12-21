# AI-DLC State Tracking

## Project Information
- Project Type: Brownfield
- Start Date: 2026-12-21T09:58:40Z
- Lifecycle Phase: CONSTRUCTION
- Lifecycle Status: PAUSED (2026-12-21, user decision; not deployed)
- Current Stage: CONSTRUCTION - Build and Test (paused before approval)
- Intent: Catalog the LibreChat data agent and its two MCP servers in OpenMetadata, in the platform's governance (no agent or MCP runs).
- Intent ID: 20261221-openmetadata-ai-agents
- Previous Intent: aidlc-docs/archive/20261218-openmetadata-starrocks-grants (closed)
- Depth: Standard

## Workspace State
- Existing Code: Yes (Python, shell, Compose; docs in Markdown)
- Worktree `../infra-om-ai-agents`, branch `om-ai-agents` from main (449bab2); the platform keeps running from the main checkout.
- Reverse engineering: not needed; canonical knowledge (`knowledge/opensource-lakehouse-infra/`) is current after the grants closure.
- Facts found at intake (2026-12-21):
  - `docs/future-work.md` row agreed 2026-12-18: an `mcp` sync task with OpenMetadata's MCP connector (streamable HTTP; skipped when LibreChat isn't running), and a push of `aiApplication` and `llmModel` entities from `librechat.yaml`, in the platform domain; agent and MCP runs stay out (people's questions and SQL).
  - OpenMetadata 2.1.1 (live server): entity types `aiApplication`, `llmModel`, `mcpServer`, `promptTemplate`, `aiGovernancePolicy`, `aiGovernanceFramework`, `aiFrameworkControl`, `agentExecution`, `mcpExecution`; services `mcpServices` and `llmServices`. All are empty today.
  - Ingestion image 2.1.1: source `mcp` (`McpConnection`: discovery `DirectConnection|ConfigFile|Registry`, `servers[]` with `name, transport (SSE|StreamableHTTP; Stdio unsupported), url, apiKey`, `fetchTools|Resources|Prompts`, filter pattern). No custom headers, only a bearer `apiKey`. No LLM ingestion source (the Anthropic connection exists as a schema only).
  - `AIApplication` fields include `applicationType` (Chatbot, Agent, Assistant, DataAnalyst, ...), `primaryModel`, `modelConfigurations`, `promptTemplates`, `mcpServers`, `dataSources` (entity references), `owners`, `domains`. `McpServer` has `tools`, `resources`, `prompts`, `dataAccessSummary`, `usedByApplications`. `LlmModel` has `modelProvider`, `providerModelId`, `usedByAgents`.
  - LibreChat (`infra/librechat/librechat.yaml`): one model spec `lakehouse-data-agent` (endpoint anthropic, model `claude-sonnet-5-5`, title model `claude-haiku-5-5`, `promptPrefix` instructions), MCP servers `semantic-models` (`http://semantic-models-mcp:8000/mcp`) and `starrocks` (`http://starrocks-mcp:8000/mcp`, header `X-Lakehouse-User`). LibreChat is an optional module and is not running now.
  - The StarRocks MCP server needs the user header only in `oauth2_login`; `tools/list` works without it. The semantic-model server accepts Host `semantic-models-mcp:8000` (DNS-rebinding guard). Both are on the internal network `lakehouse-local_librechat`; the sync DAG's containers use `lakehouse-local_openmetadata-ingest` (plus identity for `access`).

## Code Location Rules
- Application Code: workspace root (never in aidlc-docs/)
- Documentation: `README.md`, `docs/`, `CHANGELOG.md`; workflow records in `aidlc-docs/` only

## Stage Progress
### INCEPTION PHASE
- [x] Workspace Detection
- [x] Reverse Engineering: SKIP (canonical knowledge current)
- [x] Requirements Analysis (`inception/requirements/requirements.md`; answers in `requirement-verification-questions.md`), approved 2026-12-21
- [x] User Stories: SKIP
- [x] Workflow Planning (`inception/plans/execution-plan.md`), approved 2026-12-21
- [ ] Application Design: SKIP (planned)
- [ ] Units Generation: SKIP (planned; one unit `openmetadata-ai-agents`)
### CONSTRUCTION PHASE
- [ ] Functional Design (`construction/openmetadata-ai-agents/functional-design/`; answers in `construction/plans/openmetadata-ai-agents-functional-design-plan.md`), approved 2026-12-21
- [ ] NFR Requirements, NFR Design, Infrastructure Design: SKIP (planned)
- [ ] Code Generation (`construction/plans/openmetadata-ai-agents-code-generation-plan.md`, 6 steps; step 1 trial with a gate), plan approved 2026-12-21; steps 1-6 done (gate decisions D-1, D-2), approved 2026-12-21
- [ ] Build and Test (`construction/build-and-test/build-and-test-summary.md`), done; approval not given: intent paused
### DEPLOY PHASE
- [ ] Deploy handoff

## Extension Configuration
| Extension | Enabled | Decided At |
|---|---|---|
| Security Baseline | No | Requirements Analysis |
| Property-Based Testing | Partial (PBT-02, 03, 07, 08, 09 enforced) | Requirements Analysis |
| Resiliency Baseline | No | Requirements Analysis |

## Intent Lifecycle
<!-- intent-lifecycle:start -->
```json
{
  "current_stage": "CONSTRUCTION - Build and Test",
  "intent_id": "20261221-openmetadata-ai-agents",
  "name": "OpenMetadata AI agents and MCP servers",
  "previous_intent": "aidlc-docs/archive/20261218-openmetadata-starrocks-grants",
  "status": "PAUSED",
  "paused_reason": "OpenMetadata 2.1.1 open-source UI cannot list or open aiApplication, llmModel or mcpServer (not in the dataAsset index that Explore and search use; no entity pages). Resume with an OpenMetadata release whose UI shows them."
}
```
<!-- intent-lifecycle:end -->

## Pause (2026-12-21)
- **Why:** the entities are written correctly, and the REST API and the `all` search index hold them. But the 2.1.1 UI's Explore and search use the `dataAsset` index, which doesn't include `aiApplication`, `llmModel` or `mcpServer`, and the UI has no pages for them. Neither admins nor owners can see them.
- **Decision (user):** pause the intent and keep the work on branch `om-ai-agents`, undeployed.
- **To resume:** check an OpenMetadata release whose UI lists AI applications. Rerun the trial (connector, references), Build and Test, then Deploy. Alternative not chosen: also show the agent on the data products.
- **Live state:** the Build and Test entities (`lakehouse-data-agent`, and the `librechat_mcp` and `anthropic` services with their servers and models) were permanently deleted on 2026-12-21, so the catalog holds no AI entities from this intent. Resuming recreates them in one run.
- **Branch:** `om-ai-agents` is pushed to GitHub with no PR.
