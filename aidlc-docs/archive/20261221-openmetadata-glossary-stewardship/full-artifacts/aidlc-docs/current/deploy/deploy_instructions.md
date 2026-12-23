# Deployment Instructions: OpenMetadata glossary stewardship

All steps are manual and run on the platform host, after PR #34 is merged. During Build and Test, glossary-mcp and LibreChat were started from the worktree `../infra-om-glossary` and the glossary setup was applied to OpenMetadata from it; these steps move them to the main checkout. The steps are idempotent.

## 1. Bring the merged code into the main checkout
- **Prerequisites**: PR merged; no other work in progress in the main checkout.
- **Execution**: in the main checkout, a fast-forward `git pull` on `main`. Do not switch branches or stash there while the platform runs.
- **Validation**: `git log -1` shows the merge of #34; `infra/glossary-mcp/` exists.
- **Failure handling**: if the pull is not a fast-forward, stop and resolve it before continuing.

## 2. Start LibreChat from the main checkout
- **Prerequisites**: OpenMetadata running (`openmetadata-status`), so the two sign-in clients exist or get registered; Python 3.10 or later with PyYAML for `lakehouse.sh` (the venv shim).
- **Execution**: `./scripts/lakehouse.sh start-librechat` from the main checkout. It builds `local/lakehouse-glossary-mcp:1.0.0`, keeps the registered clients, renders the runtime files and recreates `glossary-mcp` and `librechat` with the main checkout's mounts.
- **Validation**: `./scripts/lakehouse.sh librechat-status` shows both containers healthy and two `glossary-steward sign-in` lines; in LibreChat the model menu has the Glossary Steward with four starters.
- **Failure handling**: an error "could not be rendered" means the Python without PyYAML ran; fix the shim and rerun. Without OpenMetadata the clients stay `not-registered`: start OpenMetadata and rerun.

## 3. Glossary setup through the access sync
- **Execution**: `./scripts/lakehouse.sh openmetadata-status --sync-now`, or wait for the daily run.
- **Validation**: task `access` of `platform-openmetadata_sync` succeeded; `openmetadata-status` shows `Glossary setup: ok (relation types, term properties, column status, layer, lifecycle and certified tags, deprecation step)`.
- **Failure handling**: a `conflicts:` line names an object made by hand with a managed name, or a `GlossaryTermApprovalWorkflow` whose start event no longer has exactly one edge; the sync leaves it alone. Resolve in OpenMetadata and rerun.

## 4. After deployment
- Remove the worktrees `../infra-om-glossary` and `../infra-om-glossary-closure` once the closure PR is merged (`git worktree remove`), after step 2, so no container mounts them.
- Open live checks (waived): with model credits, run integration steps 6, propagation, the reply without a code, 10 to 13 from the archived `integration-test-instructions.md`.
