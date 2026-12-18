# PR Request: OpenMetadata StarRocks access grants

**Branch**: `om-grants` -> `main`. **Intent**: `20261218-openmetadata-starrocks-grants`.

## Summary
- Each product schema, table and MV in OpenMetadata (prod and uat) gets an "Access grants" property read daily from StarRocks, hand-made grants included: grantee, Keycloak group and team, privileges, origin (`product` / `platform` / `manual`), grantable. Schemas show catalog and schema privileges and table coverage (`SELECT (all 18 tables)`).
- New StarRocks service user `srv-openmetadata-grants` (role `openmetadata_grants`, `SELECT` on the three `sys` grant views only) and its password file.
- New DAG task `grants` after `access`; `openmetadata-status` counts the property and `manual` rows.
- No scope column: StarRocks lists schema- and catalog-wide grants per table (trial), and reading their form needs `GRANT` on `SYSTEM`.

## Tests
- 21 new tests (model properties and a fake OpenMetadata); host suite 1335 passed, 7 skipped, 1 pre-existing unrelated failure (`tests/workload_env/test_lakehouse_starrocks.py`).
- Live from the branch: 124 objects written, second run writes nothing, 0 manual rows; checked in the OpenMetadata UI.

## Deploy
`aidlc-docs/current/deploy/deploy_instructions.md`: pull, restart `polaris-group-reconciler`, `start-openmetadata`, first run.

## Follow-up (merged and deployed 2026-12-18)
- #31 merged; the first DAG run failed in `grants` (`No module named 'data_products'`: a second bind of the same host file replaced the first).
- #32: mount the `infra/products` directory; test that every task keeps its `data_products.py` bind. Deployed: the cleared `grants` task succeeded (124 objects, 0 failed).
