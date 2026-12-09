# AI-DLC State Tracking

## Project Information
- Project Type: Brownfield
- Start Date: 2026-12-09T08:33:23Z
- Lifecycle Phase: DEPLOY
- Current Stage: DEPLOY - Deploy handoff
- Intent: Metabase as the platform's BI tool, querying StarRocks directly, with each product's semantic model (the Apache Ossie files in the product repositories, as used by the LibreChat agent) pushed into Metabase by the platform, per environment.
- Intent ID: 20261209-metabase-bi
- Previous Intent: aidlc-docs/archive/20261208-librechat-semantic-agent (closed)
- Supersedes: 20261130-metabase-semantic-model (paused 2026-12-02 on branch `metabase-semantic-model`, never merged). Its requirements and trial findings are carried in as inputs (`inception/requirements/requirements-20261130-paused.md`, `inception/trial/trial-findings-20261130.md`).
- Paired intent: opensource-lakehouse-sample-dp `20261130-tpch-semantic-model` (the tpch Ossie model; merged to uat and main 2026-12-03, still open at its Deploy handoff).
- Depth: Standard

## Workspace State
- Worktree `../infra-metabase`, branch `metabase-bi` from main (de4e26b); the platform keeps running from the main checkout.
- Reverse engineering: not needed; canonical knowledge (`knowledge/opensource-lakehouse-infra/`) is current, including the LibreChat module and the semantic-models MCP server (Ossie parsing, uat rewriting).
- Changes since the paused intent:
  - The model contract is Apache Ossie 0.3.0.dev0 (`semantic_models/**/*.yml`), not `lakehouse.local/semantic-model/v1`. Ossie models exist for tpch (sample-dp, uat and main) and the audit sources (audit-dp).
  - The AI-readiness part (FR-6) was delivered by the LibreChat data agent (per-person OAuth2 logins).
  - Decided 2026-12-03, not built: audit read levels (unrestricted and restricted readers, sanitized MVs), one Metabase connection per level, and a `metabase_audit` platform source.
- Memory: Docker VM 15.6 GiB, containers in use 8.0 GiB (2026-12-09); Metabase measured about 1.4 GiB idle in the trial.

## Stage Progress
### INCEPTION PHASE
- [x] Workspace Detection
- [x] Reverse Engineering: SKIP (canonical knowledge current)
- [x] Requirements Analysis (`inception/requirements/requirements.md`; questions in `requirement-verification-questions.md`), approved 2026-12-09
- [x] User Stories: SKIP (personas in the analyst, owner and admin journeys)
- [x] Workflow Planning (`inception/plans/execution-plan.md`), approved 2026-12-09
- [x] Application Design (`inception/application-design/application-design.md`), approved 2026-12-09
- [x] Units Generation: SKIP (one unit `metabase-bi`)
### CONSTRUCTION PHASE
- [x] Functional Design (`construction/metabase-bi/functional-design/functional-design.md`), approved 2026-12-09
- [x] NFR Requirements, NFR Design, Infrastructure Design: SKIP (per execution plan)
- [x] Code Generation (`construction/plans/metabase-bi-code-generation-plan.md`), approved 2026-12-09
- [x] Build and Test (`construction/build-and-test/build-and-test-summary.md`), approved 2026-12-09; follow-up: Metabase Models (`docs/future-work.md`)
### DEPLOY PHASE
- [x] Deploy handoff (`deploy/pr_request.md`, `deploy/deploy_instructions.md`), approved 2026-12-09

## Extension Configuration
| Extension | Enabled | Decided At |
|---|---|---|
| Security Baseline | No | Requirements Analysis |
| Resiliency Baseline | No (PoC) | Requirements Analysis |
| Property-Based Testing | Partial (pure functions, round trips) | Requirements Analysis |

## Intent Lifecycle
<!-- intent-lifecycle:start -->
```json
{
  "archive": "aidlc-docs/archive/20261209-metabase-bi",
  "current_stage": "DEPLOY - Deploy handoff",
  "intent_id": "20261209-metabase-bi",
  "name": "Metabase BI",
  "previous_intent": "aidlc-docs/archive/20261208-librechat-semantic-agent",
  "status": "CLOSED",
  "summary": "aidlc-docs/archive/20261209-metabase-bi/intent-summary.md"
}
```
<!-- intent-lifecycle:end -->
