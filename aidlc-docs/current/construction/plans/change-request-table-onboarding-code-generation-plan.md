# Code Generation Plan: change request 2026-12-22 (table onboarding, active focus, process in skill files, sign-in per server)

Requirements: GR-9 (changed), GR-10, FR-1, FR-6, FR-12, FR-14, FR-17 to FR-20, acceptance 1 and 7 (`../../inception/requirements/requirements.md`). Designs: unit 1 E3/SR-6, unit 2 BR-7a/7b, BR-11, BR-13, BR-14, BR-18, BR-20 to BR-22, unit 3 AR-7, AR-14 to AR-20 (amendments in the three functional design plans).

Delivery: one local commit per unit on `om-glossary`, after the existing ones (a change-request commit, like the fix `86b4fc6`). Nothing is pushed before the deploy handoff.

## Unit 1: OpenMetadata glossary setup (commit 1)
- [x] 1. `infra/openmetadata/lakehouse_openmetadata/glossary_setup_model.py`: `LIFECYCLE = "LakehouseLifecycle"` with tags `Active`, `EOL`, `Obsolete` and their meanings (E3), mutually exclusive (SR-6); module docstring.
- [x] 2. Tests `tests/openmetadata/test_glossary_setup_model.py`, `test_glossary_setup_sync.py`: the classification and its tags are planned, created once, kept on a second run (fake OpenMetadata).

## Unit 2: glossary-mcp and glossary-certify (commit 2)
- [x] 3. `catalog.py`: `LIFECYCLE_CLASSIFICATION`, `LIFECYCLES`; `Table.lifecycle`, `Table.description`; `Onboarding` (layer, layer proposal BR-7, lifecycle, description, `onboarded`, `missing`, `retired`) and `Table.onboarding()` (BR-7a, BR-7b).
- [x] 4. `changes.py`: kinds `set_table_lifecycle`, `set_table_description`; BR-13 checks (layer and lifecycle values, blank description blocks, > 600 characters warns); BR-14 one table patch (tag replace per classification, description); before/after for verification (BR-17); BR-18 copies lifecycle and table description.
- [x] 5. `scoring.py`: `TableScore` with lifecycle and onboarded; BR-20 eligibility needs onboarded and `Active`; BR-21 queue items `onboard` (by FQN) before `improve`; a `split_retired` helper (BR-7b) used by every product-wide tool.
- [x] 6. `service.py`, `server.py`: `table_overview` onboarding block and the retired note; `include_retired=false` on `validate_product`, `propagation_candidates` (targets), `plan_copy_to_uat` (product), `score`, `work_queue`, with "left out, retired: …" in `notes`; tool descriptions name onboarding, lifecycle and the flag; `set_table_*` kinds in the `plan_changes` description.
- [x] 7. `scripts/operations/glossary-certify.py` and `lakehouse.sh` usage: `--include-retired`; retired tables left as they are and reported (BR-22).
- [x] 8. Tests (`tests/glossary_mcp/`, strategies extended with lifecycle and description): unit tests for each rule above; property tests from the unit 2 design: `onboarded` oracle; no retired table in totals or queue without the flag; every `onboard` before every `improve`; not onboarded or not `Active` never eligible; blank description always blocks; lifecycle change applied then planned again is `applied`; certify with and without `--include-retired`; server tool signatures.
- [x] 9. `aidlc-docs/current/construction/glossary-mcp/code/` summary updated.

## Unit 3: Glossary Steward agent (commit 3)
- [x] 10. Skill files (`infra/librechat/skills/glossary-steward/`), every step in its file (FR-19, AR-20):
  - new `01-table-onboarding.md`: when it applies (AR-15), the steps one question at a time (AR-16), batch on request (AR-17), description wording, change set, apply, verify, next table or column mapping, enhance later (AR-19), answer parts;
  - `00-contract.md`: the skill list with onboarding first, "first step on any table", active focus and `include_retired` (AR-18), greeting with onboard items (AR-7), "the steps live in the skill files";
  - `column-mapping.md`: check onboarding first, the description as context, layer step removed (moved to onboarding);
  - `glossary-health.md`: `onboard` items first, eligibility needs onboarded and `Active`, retired left out unless asked, certify `--include-retired`;
  - `lineage-propagation.md`: retired targets in notes, onboarding check for the start table;
  - working glossary (FR-21, AR-21, added during generation): the confirm step in `00-contract.md` and `glossary-terms.md`, and in `column-mapping.md` before proposing a new term;
  - `assemble-agent-instructions.py` run; `--check` current.
- [x] 11. `infra/librechat/librechat.yaml`: `oauth` written out per server with its own `client_id` (`${OPENMETADATA_MCP_CLIENT_ID}`, `${GLOSSARY_MCP_CLIENT_ID}`), shared anchor removed; starter "Onboard a table: layer, lifecycle and description".
- [x] 12. Sign-in per server (FR-20, AR-14): `register-openmetadata-mcp-client.py` record `{"clients": {"openmetadata": …, "glossary": …}}`, reads the earlier one-client format as the `openmetadata` client, registers each missing client with only its own redirect URI, status line per server; `prepare-librechat.py` writes `GLOSSARY_MCP_CLIENT_ID`.
- [x] 13. Tests (`tests/librechat/`): onboarding skill present and second in the assembly; skills name only real tools (new kinds, `include_retired`); per-server `client_id`; env keys; registration property (any starting record → exactly one client per server with its own URI; a second run registers nothing) and the old-format migration; status lines; contract test env keys.
- [x] 14. Docs: `docs/reference/glossary-steward.md` (onboarding, lifecycle, active focus, `include_retired`, two sign-in clients, troubleshooting), `docs/journeys/data-product-owner.md`, `docs/reference/scripts.md` (`glossary-certify --include-retired`), `docs/reference/limitations.md` (onboarding order kept by the skills only; OpenMetadata cannot delete a replaced client); unit 3 code summary.

## Checks and Build and Test
- [x] 15. Offline: host suite; assembler `--check`; glossary-mcp image build and in-image tests; compose config; LibreChat config schema.
- [x] 16. Commits: one per unit, ending with the Co-Authored-By line.
- [ ] 17. Build and Test instructions updated: integration steps for onboarding (one at a time and a batch), an `EOL` table left out and then named (acceptance 7), the refresh check for both servers after 10 minutes.
- [ ] 18. Live (with the owner): glossary setup sync (`LakehouseLifecycle` created, then "Nothing to change"), the second sign-in client registered, LibreChat recreated (with the temporary DNS override, outside the repo, until Rancher Desktop's DNS is fixed), then the acceptance run from step 1.
