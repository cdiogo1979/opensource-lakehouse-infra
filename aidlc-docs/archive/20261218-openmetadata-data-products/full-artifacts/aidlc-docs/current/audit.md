# Audit Archive Pointer

The complete audit history through intent `20261217-openmetadata` is preserved at `aidlc-docs/archive/20261217-openmetadata/full-artifacts/aidlc-docs/current/audit.md`.

## Intent Closure: 20261217-openmetadata
**Archive**: `aidlc-docs/archive/20261217-openmetadata`
**Summary**: `aidlc-docs/archive/20261217-openmetadata/intent-summary.md`

## Intent Start: 20261218-openmetadata-data-products
**Timestamp**: 2026-12-18T12:42:47Z
**User Input**: "create an intent to nr 2"
**Context**: Item 2 of the queued next intents (docs/future-work.md): "the creation of the data product should also trigger the creation of the data product in openmetadata. The domain should be a parameter in the yaml file".

---

## Workspace Detection
**Timestamp**: 2026-12-18T12:42:47Z
**AI Response**: Brownfield; canonical knowledge current, reverse engineering skipped. Worktree ../infra-dp-openmetadata on branch dp-openmetadata from main 2dc0edb. Findings recorded in aidlc-state.md. Next: Requirements Analysis.
**User Input (mid-turn)**: "celan up the old worktree" -> removed ../infra-openmetadata (its .env and .runtime were symlinks to main; no container mounted it) and the merged branch openmetadata.

---

## Requirements Analysis: Answers
**Timestamp**: 2026-12-18T12:45:35Z
**User Input**: Wizard answers: domain optional, default product name; changeable; flat name only; OpenMetadata down -> skip with a notice; assets: all the product already owns; removal deletes data product and the domain if empty; Security No; PBT Partial, Resiliency No.
**AI Response**: Recorded in requirement-verification-questions.md; requirements.md written; approval requested.

---

## Requirements Analysis: Approval
**Timestamp**: 2026-12-18T12:47:02Z
**User Input**: "approve and continue"
**AI Response**: Requirements approved; User Stories skipped; proceeding to Workflow Planning.

---

## Workflow Planning
**Timestamp**: 2026-12-18T12:47:02Z
**AI Response**: execution-plan.md written. Execute: Functional Design, Code Generation (trial step first), Build and Test, Deploy. Skip: Application Design, Units Generation (one unit), NFR Requirements/Design, Infrastructure Design. Knowledge inventory: UPDATE openmetadata-catalog.md, lakehouse-product-access.md, application-design.md; others RETAIN. Approval requested.

---

## Workflow Planning: Approval
**Timestamp**: 2026-12-18T12:52:40Z
**User Input**: "approve and continue"
**AI Response**: Execution plan approved; starting Functional Design.

---

## Functional Design: Answers and Artifacts
**Timestamp**: 2026-12-18T12:52:40Z
**User Input**: Wizard answers: domain is a free display name; no domain description/type in the file (generated, Source-aligned); managed domains owned by platform admins; hand-made domain with the slug is used, not managed; name = slug; two spellings of one slug fail validation; characters: letters, digits, space, - & ' (2-64, starting with a letter).
**AI Response**: Plan with answers, domain-entities.md, business-rules.md (BR-D1 to BR-D8), business-logic-model.md (incl. PBT-01 properties) written. Design choice: the product scripts run the full access sync from the host (same code as the DAG task). Approval requested.

---

## Functional Design: Change Request
**Timestamp**: 2026-12-18T12:53:00Z
**User Input**: "for audit m the domain name should be observability"
**AI Response**: Added FR-6.2 (requirements.md) and BR-D9 (business-rules.md): audit.yaml gets domain: observability; the audit data product and assets move from domain audit, which is deleted once empty; default.yaml unchanged. Approval requested again.

---

## Functional Design: Change Request
**Timestamp**: 2026-12-18T12:56:05Z
**User Input**: "the current default as is mainly contains tcph , maybe \"Customer Order Management\" or provide another suggestion for a bsuiness domain for the model we have" -> wizard: "Sales & Supply Chain (Recommended)"
**AI Response**: Added FR-6.3 and BR-D9.2: default.yaml gets domain: Sales & Supply Chain (slug sales-supply-chain); the default data product moves; managed domain default deleted once empty. Approval requested again.

---

## Functional Design: Approval
**Timestamp**: 2026-12-18T12:58:49Z
**User Input**: "approve and continue"
**AI Response**: Functional design approved (with FR-6.2/6.3, BR-D9). NFR Requirements, NFR Design, Infrastructure Design skipped per plan. Code generation plan written (9 steps, step 1 trial with gate: construction/plans/openmetadata-data-products-code-generation-plan.md). Plan approval requested.

---

## Code Generation: Plan Approval
**Timestamp**: 2026-12-18T12:59:17Z
**User Input**: "approve and continue"
**AI Response**: Plan approved; starting Step 1 (trial T-1 to T-5).

---

## Code Generation Step 1: Trial
**Timestamp**: 2026-12-18T13:01:34Z
**AI Response**: Trials T-1 to T-5 run on OpenMetadata 2.1.1 (trial-results.md). Key finding: deleting a domain deletes its data products and clears assets' domain even without recursive; moving a data product moves its assets; assets join a data product only within its domain. BR-D5 order and BR-D6.4 updated. Trial entities removed; borrowed table bootstrap_smoke_test restored (domain default, no data product). Host access sync 1.6 s, 0 changes. Gate: results presented, go-ahead requested for step 2.

---

## Code Generation Gate: Design Change (teams)
**Timestamp**: 2026-12-18T13:06:57Z
**User Input**: "what is the significant of teams?" (explained: Department team per product, role teams mirror Keycloak groups for ownership, editor and value roles, and carry the domain) then "teams should be dissociated from the concept. the concept is centered about data products . a team works on \"some\" data products , but this relationship should be kept outside of the platform" -> wizard: "Keep role teams as access groups"
**AI Response**: Trial T-6 (Group under Organization; reparent + drop domain; Department delete keeps former children; trial teams deleted). FR-2.4 replaced; BR-D4.2 changed; BR-D10 added (role teams as access groups under Organization with no domain; Department teams removed by migration; hand-made teams never touched; owner group still owns data product and assets). Plan step 4 updated. Go-ahead for steps 2-9 requested again.

---

## Code Generation: Go-ahead after trial
**Timestamp**: 2026-12-18T13:07:23Z
**User Input**: "approve and continue"
**AI Response**: Starting steps 2-9.

---

## Code Generation: Steps 2-9
**Timestamp**: 2026-12-18T13:17:20Z
**AI Response**: Schema (domain field, domain_slug, collision check, template), access_model (products/team_products, Catalog, desired_catalog, plan_catalog, apply_catalog, data_product_asset_changes), access.py (access groups under Organization without domain, Department removal, domains, data products, moves, asset lists, guarded deletes, dry-run plan), scripts/operations/openmetadata-product-sync.py wired as last step of create/remove scripts, status lists data products, product files (audit: observability; default: Sales & Supply Chain), docs, CHANGELOG, future-work, knowledge. Tests: host suite 1299 passed, 7 skipped (JupyterHub module test excluded: jupyterhub not installed in the test venv, pre-existing). Live dry run (read-only): create domains observability and sales-supply-chain, data products audit and default, delete domains audit and default, remove Department teams audit and default. Worktree .env/.runtime symlinks added (untracked, never committed). Approval requested.

---

## Code Generation: Approval
**Timestamp**: 2026-12-18T16:35:08Z
**User Input**: "approve and continue"
**AI Response**: Code generation approved. Starting Build and Test: live sync (migration of default and audit, Department teams removed), idempotency rerun, throwaway product create/move/remove, OpenMetadata-down notice.

---

## Build and Test Stage
**Timestamp**: 2026-12-18T16:46:10Z
**Build Status**: N/A (no build; bash -n pass)
**Test Status**: Pass (1302 passed, 7 skipped; live I-1 to I-7 pass after fixes)
**AI Response**: Live sync migrated audit and default (domains observability and sales-supply-chain, 152 assets, Department teams removed); second run quiet. Probe product btprobe: shared domain, move, respelling, removal, OpenMetadata-down notice. Defects found and fixed: B-1 PUT keeps a non-empty description (now patched); B-2 displayName changes ignored on domains and data products (now a display note; dry run lists notes apart). Known limitation: the daily DAG runs the old code from the main checkout until merge.
**Files Generated**:
- build-instructions.md
- unit-test-instructions.md
- integration-test-instructions.md
- build-and-test-summary.md

---

## Build and Test: Approval
**Timestamp**: 2026-12-18T16:59:26Z
**User Input**: "approve and continue"
**AI Response**: Build and Test approved; lifecycle VERIFICATION_COMPLETE. The question on pausing platform-openmetadata_sync was not answered: the DAG is left running (no change made); the deploy instructions rerun the new sync after the merge. Starting Deploy handoff.

---

## Deploy handoff
**Timestamp**: 2026-12-18T17:00:02Z
**AI Response**: Created deploy/pr_request.md and deploy/deploy_instructions.md (pull merged main into the main checkout, run the sync once, watch the next daily run). CHANGELOG Added entry notes that a domain keeps its first display name. No PR opened, nothing pushed. Approval requested.

---

## Deploy handoff: mount check
**Timestamp**: 2026-12-18T17:01:49Z
**AI Response**: data_products.py is a single-file mount in airflow-scheduler, airflow-api-server, polaris-group-reconciler (running) and jupyterhub (not running). deploy_instructions.md step 1b restarts them after the pull; CHANGELOG Upgrade and pr_request.md updated. Tests 1302 passed, 7 skipped.

---

## Deploy handoff: request to run deployment steps
**Timestamp**: 2026-12-18T17:06:06Z
**User Input**: "can you do the necessary restarts and script execution"
**AI Response**: Not run: nothing is committed on dp-openmetadata and the main checkout is at 2dc0edb (origin/main), so the pull has nothing to bring and the restarts would reload the unchanged file. The catalog sync already ran from the worktree in Build and Test; a dry run now reports "Nothing to change" (observability: audit; Sales & Supply Chain: default). Asked whether to commit, push and open the PR.

---

## Deploy handoff: commit, push, PR
**Timestamp**: 2026-12-18T17:07:02Z
**User Input**: "yes, commit, push and open the PR"
**AI Response**: Commit 29eb3a2 on dp-openmetadata (45 files; .runtime and .env links excluded), pushed, PR #27 opened (https://github.com/cdiogo1979/opensource-lakehouse-infra/pull/27). Deployment steps (pull main, restart containers mounting data_products.py, sync) wait for the user's merge.

---

## Deployment executed
**Timestamp**: 2026-12-18T17:13:49Z
**AI Response**: PR #27 merged by the user (2026-12-18T17:08:52Z, 7e268d9). Waited for audit-main-lineage_audit run to finish (17:11). Main checkout: fast-forward pull to 7e268d9 at 17:13. Restarted lakehouse-local-airflow-scheduler-1, -airflow-api-server-1, -polaris-group-reconciler-1 (jupyterhub not running); all three read the new data_products.py (scheduler at /opt/lakehouse/python/data_products.py; the deploy instructions' scheduler path is wrong, fix at closure); api-server healthy; 37 DAGs, no import errors. Sync from the main checkout: 0 changes; dry run "Nothing to change"; status: observability: audit; Sales & Supply Chain: default.

---

## Post-deployment fix: read access and audit domain
**Timestamp**: 2026-12-18T17:19:37Z
**User Input**: "seems the product owner from default has no access to see the data products in OM" / "also the domain should be \"Platform Observability\"" / "genericaly all users should be able to \"read\" all content in OM"
**AI Response**: Cause: data product and domain pages request fields needing ViewAll (403 for maria-owner on GET dataProducts/name/default with assets, experts...); the narrowed default rules grant only ViewBasic and other views. Fix on branch dp-openmetadata-catalog-view: policy and role lakehouse-read-all (ViewAll on every resource without ViewSampleData/ViewDataProfile, minus profiles, test results, queries, audit logs, conversations, admin entities and services), a default role of Organization; dry run lists it. Data values stay with the value roles (interpretation of "read all content": metadata, not sample rows or profiles). audit.yaml domain: Platform Observability. Tests 1303 passed, 7 skipped. Applied live from the branch: domain platform-observability created, audit moved (104 assets), observability deleted, role added; dry run quiet; maria-owner ViewAll allow on dataProduct and domain, notAllow on tables and bots; ViewSampleData still allow on default prod tables via default-values-prod.

---

## Post-deployment fix: commit, push, PR
**Timestamp**: 2026-12-18T17:20:22Z
**User Input**: "yes, commit, push and open the PR"
**AI Response**: Commit 74b1a0d on dp-openmetadata-catalog-view (.runtime and .env excluded), pushed, PR #28 opened (https://github.com/cdiogo1979/opensource-lakehouse-infra/pull/28). After the merge: fast-forward pull of main in the main checkout and one sync; no restart.

---

## Post-deployment fix deployed
**Timestamp**: 2026-12-18T17:21:16Z
**AI Response**: PR #28 merged by the user (2026-12-18T17:20:38Z, 663b361). Main checkout fast-forwarded to 663b361 (only directory-mounted paths and host scripts changed; no restart). Sync from the main checkout: dry run "Nothing to change", run 0 changes; status: Platform Observability: audit; Sales & Supply Chain: default.

---

## Post-deployment question: glossaries
**Timestamp**: 2026-12-18T17:25:21Z
**User Input**: "why do the product owner is not able to manage glossary for the domain?" -> wizard: "One glossary per domain (Recommended)"
**AI Response**: Cause: no glossary exists; only admins may create glossaries (narrowed defaults); domains are owned by platform admins (BR-D2.3). maria-owner: glossary Create notAllow; domain edits notAllow; data product EditGlossaryTerms allow. Answer recorded in construction/plans/openmetadata-data-products-glossary-questions.md. Branch dp-openmetadata-glossaries from origin/main (663b361). Trial next: glossary and terms when a domain is deleted.

---

## Post-deployment change: domain glossaries
**Timestamp**: 2026-12-18T17:29:58Z
**AI Response**: Trials G-1 (domain delete keeps its glossary and terms; terms inherit owners; two user owners accepted) and G-2 (isOwner() policy: owner EditAll glossary, Create/EditAll/Delete terms; non-owners read only); trial entities removed, Organization roles restored. BR-D11 added. Code: GlossarySpec, desired_glossaries, plan_glossaries (model); ensure_glossary_owner_role, _organization_role, apply_glossaries, dry-run lines (sync); script prints glossary changes. Tests 1309 passed, 7 skipped (incl. a property test). Applied live from branch dp-openmetadata-glossaries: glossaries sales-supply-chain (owner maria-owner) and platform-observability (no owners: no audit owner user in OpenMetadata), role lakehouse-glossary-owner on Organization; dry run quiet. maria-owner: EditAll allow / Delete notAllow on sales-supply-chain; joe-developer read only. Term creation by an owner to be confirmed in the UI. Not committed.

---

## Post-deployment change: glossaries commit, push, PR
**Timestamp**: 2026-12-18T17:31:51Z
**User Input**: "yes, commit, push and open the PR"
**AI Response**: Commit e7d81b3 on dp-openmetadata-glossaries (.runtime and .env excluded), pushed, PR #29 opened (https://github.com/cdiogo1979/opensource-lakehouse-infra/pull/29). After the merge: fast-forward pull of main in the main checkout and one sync; no restart.

---

## Post-deployment change: schemas in data products
**Timestamp**: 2026-12-18T17:36:15Z
**User Input**: "the databases and pipelines seem not to be linked to domains and data products"
**AI Response**: Checked live: the 36 product pipelines were already in their domains and data products (platform-openmetadata_sync has none by design); databases and schemas had none. Databases are StarRocks catalogs shared by all products: left unassigned. Schemas are per product: the sync now assigns them like tables (domain, data product, owner, tags; MV databases tagged MaterializedView); databaseSchema added to the editor resources. BR-D12. Applied live from branch dp-openmetadata-glossaries (same branch as PR #29, not merged): 8 schemas assigned and added (default and audit 4 each); second run 0 changes; tables and pipelines unchanged. Not committed.

---

## Post-deployment question: schema table lists
**Timestamp**: 2026-12-18T17:46:37Z
**User Input**: "in the schema properties pages i see the number pf tables , but they dont show listed ..." / wizard answer "can the viewBasic not be adjusted to show tags, owners, domains, dataProducts, certification" / "build the ViewAll plus deny rule"
**AI Response**: Cause: GET /v1/tables?databaseSchema=...&fields=tags,owners,domains,dataProducts,certification answered 403; single-table GET without certification works. OpenMetadata 2.1.1 EntityResource lists owners,followers,votes,tags,extension,domains,dataProducts,experts,reviewers as ViewBasic; certification is not (inferred from the jar; a non-admin trial bot was blocked by the session's permission classifier, not created). Rule functions include hasAnyRole and isBotUser; a ViewAll rule matches every view operation. Decision A recorded in the glossary questions file. Next: trial, then build.

---

## Post-deployment change: table read with value deny; value role fix
**Timestamp**: 2026-12-18T17:52:28Z
**AI Response**: Trial R-1 (throwaway policy/role on Organization, built from the live value policies): ViewAll on tables for all; sample/profile identical to the baseline for maria-owner, joe-developer, peter-analyst, ingestion-bot on five tables; trial removed. Built lakehouse-table-read (allow ViewAll table; deny ViewSampleData/ViewDataProfile unless bot or matching value role via hasAnyRole) from the product files. First live apply (R-2) opened audit's prod raw table values to peter-analyst (audit analyst) and joe-developer: two grants shared the name audit-values-prod (pre-existing bug, live policy was the MV-only one). Role removed from Organization within about two minutes (both denied again); fixed: one value role per grant kind (-tables, -mvs); regression tests (real product files; fails without the fix). Reapplied: audit-analyst holds audit-values-prod-mvs only; peter-analyst denied audit raw tables, allowed audit prod MVs; maria-owner unchanged; joe-developer now sees audit prod raw-table values as audit.yaml grants (developer prod read), which the bug had withheld. Tests 1314 passed, 7 skipped. Docs, BR-D13, trial results R-1/R-2, CHANGELOG (Changed, Fixed) updated. Not committed.

---

## Interim safeguard until merge
**Timestamp**: 2026-12-18T17:52:43Z
**AI Response**: The daily sync from main (old code) would delete audit-values-prod-mvs and give audit analysts audit-values-prod again, which the table-read deny rule treats as unlocking prod raw tables. Removed lakehouse-table-read from Organization's default roles until the branch is merged and synced (schema table lists empty for non-admins meanwhile). The new value roles (-mvs) stay; developers keep audit prod raw-table values as audit.yaml grants until tonight's old-code run restores the old shared role.

---

## Post-deployment changes: commit, push, PR update
**Timestamp**: 2026-12-18T17:55:32Z
**User Input**: "yes, commit, push and update the PR"
**AI Response**: Commit 3a77aee on dp-openmetadata-glossaries (schemas, table read, value role fix; .runtime and .env excluded), pushed. PR #29 retitled "OpenMetadata: domain glossaries, schemas in data products, table read with value deny"; description covers all four changes, the R-2 exposure and the interim safeguard. The background watch on PR #29 is still running. After the merge: fast-forward pull of main in the main checkout and one sync (puts lakehouse-table-read back on Organization).

---

## Glossary terms could not be created
**Timestamp**: 2026-12-18T18:01:54Z
**User Input**: "dont seem to be able to create glossary terms"
**AI Response**: No create request reached the server (maria-owner signed in). The 2.1.1 UI shows "Add term" only with Create on the glossary itself, or Create on glossaryTerm in the general permission list, where it treats conditionalAllow as no (resourceLevelConditionalAllow "strict", found in the UI bundle). Added Create to the glossary rule of lakehouse-glossary-owner (isOwner()), patched live: maria-owner Create allow on sales-supply-chain, notAllow on platform-observability; joe-developer none. Code, test, BR-D11.3, trial G-3 and docs updated on dp-openmetadata-glossaries. Not committed. To confirm in the UI: adding a term; whether an owner can now also create a new glossary.

---

## Glossary term creation confirmed
**Timestamp**: 2026-12-18T18:08:56Z
**User Input**: "1 works , 2 i dont see any option to create a glossary"
**AI Response**: maria-owner adds terms to sales-supply-chain; the UI offers no glossary creation. Trial G-3 updated. Not tested: a direct API create of a glossary naming the caller as owner.

---

## Glossary Create fix: commit, push, PR update
**Timestamp**: 2026-12-18T18:09:35Z
**User Input**: "yes, commit, push and update the PR"
**AI Response**: Commit f4112fe on dp-openmetadata-glossaries, pushed; PR #29 description updated (glossary Create, UI confirmation, the untested API path).

---

## PR #29 deployed
**Timestamp**: 2026-12-18T18:10:50Z
**AI Response**: PR #29 merged by the user (2026-12-18T18:10:13Z, b69c5af; e7d81b3, 3a77aee, f4112fe in main). Main checkout fast-forwarded (only the directory-mounted sync package and a host script changed; no restart). Sync from the main checkout put lakehouse-table-read back on Organization (dry run then quiet). Checked: audit-analyst holds audit-values-prod-mvs only; peter-analyst denied audit prod and uat raw tables, allowed audit prod MVs; maria-owner values on default only; joe-developer audit values as audit.yaml grants; everyone ViewAll on tables; maria-owner Create/EditAll on her glossary, no Delete.

---

## Closure - user addition
**Timestamp**: 2026-12-18
**User Input**: "you also meayneed to update the user journey documentation for the product owner to refect the governance topic"
**AI Response**: Added section 4 "Govern your product in the catalog" to `docs/journeys/data-product-owner.md` (domain choice, data product contents, editing, domain glossary and terms, who sees metadata vs values, platform-kept entities), an OpenMetadata row in "What you own" and a Govern step in the journey diagram; added to the closure manifest.

---

## Closure - Artifact compaction
**Timestamp**: 2026-12-18
**AI Response**: Knowledge updated (application design, openmetadata-catalog BR-D1 and BR-D6, glossary-owner role row, lakehouse-product-access); deploy instructions' scheduler path fixed to `/opt/lakehouse/python/data_products.py` (checked live: 4 matches); post-deploy PRs #28, #29 recorded in the build-and-test summary and PR request. Manifest `compaction/20261218-openmetadata-data-products/manifest.json`; `aidlc_intent.py compact --dry-run` then `--apply`. Status: CLOSED.

---
