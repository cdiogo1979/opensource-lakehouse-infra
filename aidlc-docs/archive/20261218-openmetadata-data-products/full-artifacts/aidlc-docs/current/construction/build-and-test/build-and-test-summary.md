# Build and Test Summary: openmetadata-data-products

Date: 2026-12-18. OpenMetadata 2.1.1. Run from the worktree `infra-dp-openmetadata` (branch `dp-openmetadata`) against the running platform.

## Build Status
- **Build**: not applicable (Python, shell, Markdown; no image changed). `bash -n` on both product scripts: pass.
- **Code analysis**: CI has only the image vulnerability scan (not applicable); no formatter or linter is configured.

## Unit tests
- `pytest tests` (JupyterHub token broker module left out, pre-existing): **1302 passed, 7 skipped, 0 failed**.

## Integration tests (live; integration-test-instructions.md)
| # | Result |
|---|---|
| I-1 Migration | Pass. 6 domain or data product changes, 152 assets assigned and added (audit 104, default 48); Department teams `audit` and `default` removed; six access groups under Organization, no domain. First run 2 min 48 s (asset patches). |
| I-2 Idempotency | Pass. Second run 1.7 s, 0 changes; dry run quiet. |
| I-3 Shared domain | **Failed first, fixed.** See B-1. After the fix: pass. |
| I-4 Move | Pass (create `bt-probe`, update `observability`, move). |
| I-5 Respelling | **Failed first, fixed.** See B-2. After the fix: pass (note, no change). |
| I-6 Removal | Pass. Data product, domain `bt-probe`, teams `btprobe-*` deleted; quiet afterwards. |
| I-7 OpenMetadata down | Pass. Notice, exit 0 (closed port used instead of stopping the service). |

Final state: `observability: audit`, `Sales & Supply Chain: default`; teams `Organization` and the six access groups. The probe file is deleted. One leftover: while testing PATCH on teams, the team `btprobe-owner` got a display name; the team was deleted with the probe.

## Defects found and fixed
- **B-1**: 2.1.1's PUT keeps an existing non-empty description, so a domain's description never followed its data products and every run planned the same update. Fix: after PUT the sync patches `/description` of domains and data products when it differs. Test: the fake now keeps descriptions on PUT; `test_moving_a_product_to_a_shared_domain` fails without the fix; new model test `test_a_second_product_in_a_domain_updates_its_description`.
- **B-2**: 2.1.1 ignores displayName changes on domains and data products (PUT and PATCH answer 200; teams accept them). Fix: the planner compares description and owners only; a new spelling is a `display` note. Dry runs list notes apart from changes, so `Nothing to change` holds while notes (use, conflict, keep, display) remain. Tests: `test_a_new_spelling_of_a_domain_is_a_note_not_an_update`, `test_a_new_domain_spelling_is_reported_and_the_run_stays_quiet`; the convergence property now draws earlier spellings.
- Recorded in `trial-results.md` (B-1, B-2), BR-D2.1 and BR-D2.2, `docs/reference/openmetadata.md`, `docs/reference/data-products.md`, knowledge `openmetadata-catalog.md`.

## Known limitation until merge
The daily DAG `platform-openmetadata_sync` (03:00 UTC) mounts `lakehouse_openmetadata` from the main checkout, which still has the old code and product files without `domain`. Its `access` task would recreate the domains `audit` and `default` and the Department teams, and try to move assets back; OpenMetadata refuses moves of assets that are in a data product of another domain. Running the new sync after the merge cleans that up (managed domains without data products and Department teams are removed).

## Other tests
Performance, contract, security, E2E: not applicable (Security and Resiliency extensions off; no API or service added).

## Overall Status
- **Build**: N/A (nothing to build)
- **All tests**: Pass
- **Ready for Deploy handoff**: Yes

## After deploy (PRs #28 and #29, 2026-12-18)
- Read-all role, audit domain "Platform Observability", one glossary per domain owned by the product owners (BR-D11), schemas in domains and data products (BR-D12), table read with a value deny rule and value roles per grant kind (BR-D13); defects B-3, B-4, G-1 to G-3, R-1, R-2 in `trial-results.md`.
- `pytest tests`: **1314 passed, 7 skipped, 0 failed**. Live after the deploy of main b69c5af: the dry run is quiet; peter-analyst is denied audit raw tables and allowed audit prod MVs, maria-owner sees default's values only and creates terms in the `sales-supply-chain` glossary, joe-developer sees all audit values.
