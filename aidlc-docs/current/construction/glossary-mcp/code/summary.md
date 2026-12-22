# Code Summary: unit 2 `glossary-mcp`

## Created
- `infra/glossary-mcp/`: `Dockerfile` (python 3.12 slim by digest, uid 65532, health `/healthz`), `requirements.txt` (mcp 2.3.0 pins), package `glossary_mcp`:
  - `catalog.py` (OpenMetadata JSON → Table, Column, Term, Profile, Sample, Edge, Caller; column state; Iceberg columns),
  - `rules.py` (GR-2 to GR-6 findings, layer proposal, `check_entity`),
  - `evidence.py` (edge verdicts from Spark functions and view SQL, profile comparison, propagation, multi-source columns),
  - `scoring.py` (coverage, eligibility, queue, certify plan),
  - `changes.py` (change sets: validation, OpenMetadata MCP `create_entity`/`patch_entity` calls, description refresh, blocking, digest, verification, uat copy, a JSON patch helper),
  - `envelope.py`, `om_client.py` (REST as the caller), `service.py` (the twelve tools' reads and logic; shared with glossary-certify),
  - `server.py` (MCP server: tools, OAuth resource server through the SDK with a token verifier that asks OpenMetadata whose token it is, Host guard, one log line per call).
- `scripts/operations/glossary-certify.py` and the `glossary-certify` command in `scripts/lakehouse.sh`.
- `scripts/verify/glossary-mcp-tests.sh` (tests in the image).
- `tests/glossary_mcp/`: strategies and fake OpenMetadata, rules/scoring, changes/evidence/tools, server (skips without `mcp`), certify, compose; fixture `openmetadata-mcp-tools.json` (OpenMetadata's MCP `tools/list`, read in step 1).

## Modified
- `compose.librechat.yml`: service `glossary-mcp`; network `openmetadata-web` declared as in `compose.openmetadata.yml`.
- `scripts/lakehouse.sh`: `glossary-mcp` in `LIBRECHAT_SERVICES` (start, stop, status, readiness); usage line.
- Contract tests: `tests/librechat/test_librechat_module_contract.py`, `tests/operations/test_compose_modules_contract.py`, `tests/operations/test_vulnerability_scan.py`.
- Docs: `docs/reference/openmetadata.md` (glossary-certify), `docs/reference/scripts.md`, `docs/reference/vulnerability-alerts.md`.

## Decisions made during generation
- Step 1 trial passed (see the plan): the MCP OAuth token works on `/api/v1`; tokens last 600 s.
- OpenMetadata MCP `patch_entity` takes the RFC 6902 patch as a JSON string; `create_entity` takes the glossary under `attributes` (from the saved schemas).
- A term is created plainly, then typed relations are added by `add /relatedTerms/-` with the other term's id (T-3); a relation to a term created in the same set is refused ("second change set").
- Column changes replace the column's tag list and set its description with `add` (re-runnable, NFR-2).
- Propagation passes over the edges OpenMetadata's lineage read returns (it already limits direction and depth) until nothing new is proposed; a derivative through an aggregate is proposed as a `measure`.
- Tables mapped to a term are found by listing the prod and uat tables (no search), so OpenSearch outages do not stop description refreshes.
- `glossary-certify` renews by remove then add (whether OpenMetadata resets the dates on a plain re-add is checked in Build and Test).

## Open for Build and Test
- The certification JSON shape (`certification.tagLabel`, `expiryDate`) and renewal dates on the live server.
- `add /relatedTerms/-` with a typed relation through OpenMetadata's MCP `patch_entity`.
- LibreChat's token refresh (600 s tokens), with unit 3.

## Change request 2026-12-22 (table onboarding, active focus)
- `catalog`: `LIFECYCLE_CLASSIFICATION` (`LakehouseLifecycle`), `LIFECYCLES`, `RETIRED`; `Table.description`, `lifecycle`, `retired`, `onboarded`, `onboarding_missing` (BR-7a, BR-7b).
- `changes`: kinds `set_table_lifecycle` and `set_table_description` (BR-13: values checked, blank description blocks, longer than 600 characters warns); one table patch replaces the layer and lifecycle tags and sets the description (BR-14); table summaries carry lifecycle and description for `verify_changes`; the uat copy adds lifecycle and description (BR-18).
- `scoring`: `TableScore.lifecycle`, `missing`, `onboarded`; eligibility needs an onboarded, Active table (BR-20); queue items `onboard` (by name) before `improve`, a table to onboard gets only its onboard item (BR-21); `split_retired` (BR-7b).
- `service`, `server`: `table_overview` returns an `onboarding` block (the layer and its proposal moved there); `include_retired` on `validate_product`, `propagation_candidates` (retired targets and multi-source columns go to `retired_targets` and notes), `plan_copy_to_uat` (product), `score`, `work_queue`; single-table tools note a retired table's lifecycle; tool descriptions say "start every table here" and when to set the flag.
- `glossary-certify --include-retired`; without it retired tables are left as they are and named (BR-22); `lakehouse.sh` usage.
- Tests: `tests/glossary_mcp/test_glossary_onboarding.py` (properties: onboarded oracle, no retired table in focus without the flag, onboard before improve, not onboarded or not Active never eligible, blank description blocks, onboarding round trip with one lifecycle tag; examples: value checks, tags kept, overview, queue and score, propagation, uat copy, MCP schemas, certify); the test table helper builds onboarded Active Silver tables by default.
