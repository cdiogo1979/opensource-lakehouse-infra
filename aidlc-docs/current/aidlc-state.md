# AI-DLC State Tracking

## Project Information
- Project Type: Brownfield
- Start Date: 2026-12-21T15:27:47Z
- Lifecycle Phase: DEPLOY
- Lifecycle Status: ACTIVE
- Current Stage: CLOSURE - Artifact compaction (PR #34 merged 2026-12-22; Build and Test approved with a verification waiver for the live LibreChat steps)
- Intent: A proof of concept for the data product owner's glossary work in OpenMetadata: an agent with skills that helps the owner build the glossary (terms with types, hierarchy and relations) and map every column of the product's tables to a term, propagating terms over the lineage, with coverage measured per table and a certification threshold.
- Intent ID: 20261221-openmetadata-glossary-stewardship
- Previous Intent: aidlc-docs/archive/20261218-openmetadata-starrocks-grants (closed). Intent 20261221-openmetadata-ai-agents is PAUSED on its own branch `om-ai-agents` (not merged, not deployed); this intent starts from main and does not depend on it.
- Depth: Standard

## Workspace State
- Existing Code: Yes (Python, shell, Compose; docs in Markdown)
- Worktree `../infra-om-glossary`, branch `om-glossary` from origin/main (449bab2); `.env` and `.runtime` linked from the main checkout, never committed (`.runtime` shows as untracked: do not add it). The platform keeps running from the main checkout.
- Reverse engineering: not needed; canonical knowledge (`knowledge/opensource-lakehouse-infra/`) is current after the grants closure.
- Facts found at intake (2026-12-21):
  - Decisions from the brainstorm (2026-12-21, recorded in audit.md): OpenMetadata is the working store and truth for meaning (terms, column-to-term mappings) for the PoC; Git versioning of the glossary is deferred. Rules: some terms are core; every column maps to a term; a column's description is its term's description; no two live columns of one table share a term unless one is obsolete; terms propagate upstream and downstream over the lineage; in doubt the agent uses the data profile to decide same versus derivative; a column with two or more upstream columns gets a proposal (the real upstream column or a new term); the owner may ask for a new term's description; the agent checks whether a table is itself a term. Unmapped columns are allowed but measured: a table is certified when at least 90% of its columns have a term or are marked not relevant or obsolete.
  - Out of this intent (later intents): the developer's model agent that builds and commits the Ossie model from OpenMetadata plus common queries, model drift measurement, Metabase, Git snapshots of the glossary, Semantica.
  - Glossaries today (`functional-design/openmetadata-catalog.md`): one per domain, created by the access sync, owned by the users of the domain's `<product>-owner` groups; role `lakehouse-glossary-owner` gives them `Create`/`EditAll` on the glossary and `Create`/`EditAll`/`Delete` on its terms. Developers edit description, tags, owners and glossary terms on their product's assets through `<product>-editor`; owners through `OrganizationPolicy-Owner-Rule`.
  - Data values: profiles and sample rows are denied to everyone except bots and holders of `<product>-values-<env>` (BR-4.4); an agent acting as a person sees only what that person sees. Profiler: 10% static sample, no median, quartiles or histogram on StarRocks; sample rows: 20 per table.
  - OpenMetadata 2.1.1 tables carry a `certification` field (the UI asks for it; mapped to `ViewAll`).
  - Lineage: the latest table and column lineage from Spark (OpenLineage), plus view and MV lineage from their definitions. Whether column edges keep OpenLineage transformation types is unverified.
  - Sample product `opensource-lakehouse-sample-dp`: tpch subproject, 8 silver tables, 77 modelled fields, 10 relationships, 20 metrics in `semantic_models/tpch/tpch.yml` (Ossie 0.3.0.dev0), Spark workflows and an `AGENTS.md`.

## Code Location Rules
- Application Code: workspace root (never in aidlc-docs/)
- Documentation: `README.md`, `docs/`, `CHANGELOG.md`; workflow records in `aidlc-docs/` only

## Stage Progress
### INCEPTION PHASE
- [x] Workspace Detection
- [x] Reverse Engineering: SKIP (canonical knowledge current)
- [x] Requirements Analysis (`inception/requirements/requirements.md`; answers in `requirement-verification-questions.md` and `requirement-clarification-questions.md`), approved 2026-12-21
- [x] User Stories: SKIP (one persona; acceptance in the requirements)
- [x] Workflow Planning (`inception/plans/execution-plan.md`), approved 2026-12-21
- [x] Probes T-1 to T-7 (`inception/probes/probe-findings.md`; decisions in `inception/probes/probe-decision-questions.md`), done 2026-12-21, gate approved 2026-12-21
- [x] Application Design (`inception/application-design/`; answers in `inception/plans/application-design-plan.md`), approved 2026-12-21
- [x] Units Generation (`inception/application-design/unit-of-work*.md`; approved 2026-12-21; one PR, a commit per unit)
### CONSTRUCTION PHASE
- [x] Functional Design (units 1, 2, 3 approved 2026-12-21; change requests approved 2026-12-22)
- [ ] NFR Requirements, NFR Design: SKIP (planned)
- [x] Infrastructure Design (unit 2 approved 2026-12-21; unit 3 approved 2026-12-21)
- [x] Code Generation (unit 1 approved 2026-12-21, commits 1651f86 and c0fc211 (Certified tag); unit 2 approved 2026-12-21, commit 1def201; unit 3 approved 2026-12-21, commit 5b949f7)
- [x] Build and Test (approved 2026-12-22; open: live steps 6, propagation, no-code reply, 10 to 13 through LibreChat, pending model credits)
### DEPLOY PHASE
- [x] Deploy handoff (`deploy/pr_request.md`, `deploy/deploy_instructions.md`; PR #34 opened and merged 2026-12-22)
- [ ] Closure (approved 2026-12-23: "merged, close the intent")

## Extension Configuration
| Extension | Enabled | Decided At |
|---|---|---|
| Workflow Conventions | Yes (always on) | Workflow start |
| Security Baseline | No | Requirements Analysis |
| Property-Based Testing | Partial (PBT-02, 03, 07, 08, 09 enforced) | Requirements Analysis |
| Resiliency Baseline | No | Requirements Analysis |

## Intent Lifecycle
<!-- intent-lifecycle:start -->
```json
{
  "archive": "aidlc-docs/archive/20261221-openmetadata-glossary-stewardship",
  "current_stage": "CLOSURE - Artifact compaction",
  "intent_id": "20261221-openmetadata-glossary-stewardship",
  "name": "OpenMetadata glossary stewardship",
  "previous_intent": "aidlc-docs/archive/20261218-openmetadata-starrocks-grants",
  "status": "CLOSED",
  "summary": "aidlc-docs/archive/20261221-openmetadata-glossary-stewardship/intent-summary.md",
  "verification_outcome": "waived",
  "verification_waiver": {
    "accepted_at": "2026-12-22 (Build and Test approval: \"i restarted the dags, approved and continue\"), confirmed 2026-12-23 (\"merged, close the intent\")",
    "accepted_by_user": true,
    "follow_up": "docs/future-work.md: the Glossary Steward's remaining live acceptance",
    "limitation": "Not run through LibreChat (no model credits): integration step 6 (batch onboarding), propagation, the reply without an approval code, steps 10 to 12, and step 13 (glossary management in conversation).",
    "verified_instead": "Host suite 1425 passed, 6 skipped; glossary-mcp in its image 83 passed, 1 skipped; live glossary setup (second plan empty); live Steward steps before credits ran out; acceptance 8 at tool level against OpenMetadata, 19 of 19."
  }
}
```
<!-- intent-lifecycle:end -->
