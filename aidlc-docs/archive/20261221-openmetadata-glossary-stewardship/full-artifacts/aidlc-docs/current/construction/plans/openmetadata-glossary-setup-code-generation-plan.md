# Code Generation Plan: unit 1 `openmetadata-glossary-setup`

Single source of truth for this unit's code generation. Design: `../openmetadata-glossary-setup/functional-design/` (approved 2026-12-21). Requirements: GR-1, GR-2, GR-3, GR-9, FR-14 (refined: access sync only). Branch `om-glossary`, one commit for the unit.

## Context
- Brownfield; module `infra/openmetadata/lakehouse_openmetadata/` (pure `*_model.py` + I/O module, as `access_model.py`/`access.py`, `grants_model.py`/`grants.py`).
- Depends on: the access sync (`AccessSync.run`, `plan`), the sync bot (OpenMetadata admin), the product files (`coreOf` values).
- Used by: unit 2 (reads the objects by name), unit 3 (agent writes tags and properties).
- Owns no database; writes OpenMetadata objects E1 to E3.

## Steps
- [x] **Step 1 Pure model**: create `infra/openmetadata/lakehouse_openmetadata/glossary_setup_model.py`: constants (relation types E1, properties E2, classifications E3, IRI base), `desired_setup(product_names)`, `merge_relation_types(current, desired)`, `plan_setup(desired, current, used_core_values) -> list[SetupChange]`, `apply_setup(current, changes, desired)` (model of the effect, for tests), report lines.
- [x] **Step 2 Model tests**: create `tests/openmetadata/test_glossary_setup_model.py`: examples (fresh install, already set up, conflicts, a removed product with and without terms using its value, changed managed definition) and Hypothesis properties of business-rules.md (idempotence, invariants for unmanaged objects and built-ins, inverses, values in use, round-trip of enum values); generators in `om_strategies.py` if shared.
- [x] **Step 3 I/O**: create `infra/openmetadata/lakehouse_openmetadata/glossary_setup.py`: `GlossarySetup(om, product_names)` with `current()` (settings, `glossaryTerm` type, classifications and tags, `coreOf` usage only when a value would go), `plan()`, `apply()` (one settings PUT; type PUTs to add or update properties; removal of an unused `coreOf` value by a type patch; classifications and tags by PUT).
- [x] **Step 4 Access sync wiring**: modify `access.py`: `run()` calls the setup right after `ensure_classifications`, report key `glossary_setup`; `plan()` adds `glossary_setup_changes` and `glossary_setup_notes`; `scripts/operations/openmetadata-product-sync.py` prints them (done).
- [x] **Step 5 Sync tests**: extend `FakeOpenMetadata` in `tests/openmetadata/test_access_sync.py` with `/v1/system/settings/...` and `/v1/metadata/types/...` (the ten built-in relation types, as 2.1.1 returns them); create `tests/openmetadata/test_glossary_setup_sync.py`: first run creates all, second run writes nothing, built-ins and a hand-made type kept, dry run writes nothing.
- [x] **Step 6 Status**: modify `scripts/operations/openmetadata-status.py`: a `Glossary setup:` line (relation types, properties, classifications present, conflicts), read only; test next to the existing status test.
- [x] **Step 7 Documentation**: modify `docs/reference/openmetadata.md` (the managed objects, where they come from, what owners do with them); create `aidlc-docs/current/construction/openmetadata-glossary-setup/code/summary.md`. The owner journey and the agent page are unit 3 (FR-15).
- [x] **Step 8 Run the tests**: `python -m pytest tests/openmetadata` (with seed printed, PBT-08) and the whole host suite; fix failures.
- [x] **Step 9 Commit**: one commit on `om-glossary` for unit 1 (no push).

Live apply on the running OpenMetadata waits for Build and Test.

## Traceability
| Step | Requirements |
|---|---|
| 1, 3, 4 | GR-1, GR-2, GR-3, GR-9, FR-14 |
| 2, 5 | NFR-5, PBT-02/03/07/08 |
| 6 | FR-14 (status) |
| 7 | FR-15 (partly) |

## Outcome (2026-12-21)
- Steps 1 to 8 done: `tests/openmetadata` 126 passed; host suite 1309 passed, 7 skipped. Files: `../openmetadata-glossary-setup/code/summary.md`.
- Additions during generation: a refused enum value removal (HTTP 400) is reported as `keep` and the run goes on (SR-4); `formula` uses the `string` field type (2.1.1 has no `text` type).
