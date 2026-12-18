# Intent Summary: OpenMetadata StarRocks grants

## Intent
OpenMetadata StarRocks grants (`20261218-openmetadata-starrocks-grants`)

## Objective
Show the live StarRocks access grants (hand-made ones included) on each product schema, table, view and MV in OpenMetadata, with the Keycloak group and team behind each role and whether the product files explain the grant.

## Date
2026-12-18

## Scope
Included: StarRocks service user srv-openmetadata-grants and role openmetadata_grants (SELECT on the three sys grant views) with its password file; pure grants model and the grants task (property accessGrants, table-cp, on table and databaseSchema); DAG task grants after access; openmetadata-status line; docs (OpenMetadata and StarRocks references, owner and admin journeys, future-work, CHANGELOG); tests. Excluded: grant scope (not readable with least privilege), catalogs (databases), refresh from the product scripts, Polaris and other systems, changing grants from OpenMetadata.

## Units / workstreams
openmetadata-starrocks-grants

## Major requirements
- Grants read from the running StarRocks, hand-made ones included, by a least-privilege user.
- Property on schemas and tables, views and MVs of prod and uat; databases excluded.
- Grantee with Keycloak group and OpenMetadata team; origin product, platform or manual; grantable.
- Daily refresh by the sync DAG only.

## Architecture and design decisions
- Origin from the StarRocks bootstrap's own role_grants over the product files (imported, not copied), with wide forms covering each object.
- No scope column: StarRocks lists wide grants per object, and SHOW GRANTS needs GRANT on SYSTEM (trial D-1); schemas show coverage counts instead.
- Inherited (role-to-role) rows are manual; role members (people) are never expanded.
- table-cp custom property written only by the sync bot; owners and editors have no EditCustomFields.

## Implementation decisions
- One read of the sys views per run; patches only for changed objects.
- The grants task mounts infra/starrocks and the infra/products directory to import the bootstrap model.
- The service user reuses Model.table_readers (USAGE plus SELECT ON TABLE).

## Deviations
- Scope dropped after the trial (requirements FR-3 changed, D-1).
- Deploy defect: duplicate host-path volume key dropped the runner's data_products.py bind; fixed in #32 with a test.

## Verification
construction/build-and-test/build-and-test-summary.md: 21 new tests; host suite 1335 passed, 7 skipped, 1 pre-existing unrelated failure (tests/workload_env/test_lakehouse_starrocks.py). Live from the branch: 124 objects written, second run no writes; user checked the UI. Deployed: first DAG run failed on a duplicate mount key, fixed in #32; the rerun succeeded (124 objects, 0 failed). The hand-made grant check was not run live (needs a StarRocks admin login); covered by tests.

## Canonical documents updated
- aidlc-docs/knowledge/opensource-lakehouse-infra/application-design.md
- aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/openmetadata-catalog.md
- aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/starrocks-sql-access.md
- aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/lakehouse-product-access.md

## Superseded decisions
- The future-work item 'StarRocks access grants' (agreed 2026-12-18) is delivered; the user_admin alternative was not needed.

## Archived artifacts
- aidlc-docs/archive/20261218-openmetadata-starrocks-grants/full-artifacts/aidlc-docs/current/construction/build-and-test/build-and-test-summary.md
- aidlc-docs/archive/20261218-openmetadata-starrocks-grants/full-artifacts/aidlc-docs/current/construction/build-and-test/build-instructions.md
- aidlc-docs/archive/20261218-openmetadata-starrocks-grants/full-artifacts/aidlc-docs/current/construction/build-and-test/integration-test-instructions.md
- aidlc-docs/archive/20261218-openmetadata-starrocks-grants/full-artifacts/aidlc-docs/current/construction/build-and-test/unit-test-instructions.md
- aidlc-docs/archive/20261218-openmetadata-starrocks-grants/full-artifacts/aidlc-docs/current/construction/openmetadata-starrocks-grants/functional-design/business-logic-model.md
- aidlc-docs/archive/20261218-openmetadata-starrocks-grants/full-artifacts/aidlc-docs/current/construction/openmetadata-starrocks-grants/functional-design/business-rules.md
- aidlc-docs/archive/20261218-openmetadata-starrocks-grants/full-artifacts/aidlc-docs/current/construction/openmetadata-starrocks-grants/functional-design/domain-entities.md
- aidlc-docs/archive/20261218-openmetadata-starrocks-grants/full-artifacts/aidlc-docs/current/construction/openmetadata-starrocks-grants/trial-results.md
- aidlc-docs/archive/20261218-openmetadata-starrocks-grants/full-artifacts/aidlc-docs/current/construction/plans/openmetadata-starrocks-grants-code-generation-plan.md
- aidlc-docs/archive/20261218-openmetadata-starrocks-grants/full-artifacts/aidlc-docs/current/construction/plans/openmetadata-starrocks-grants-functional-design-plan.md
- aidlc-docs/archive/20261218-openmetadata-starrocks-grants/full-artifacts/aidlc-docs/current/deploy/deploy_instructions.md
- aidlc-docs/archive/20261218-openmetadata-starrocks-grants/full-artifacts/aidlc-docs/current/deploy/pr_request.md
- aidlc-docs/archive/20261218-openmetadata-starrocks-grants/full-artifacts/aidlc-docs/current/inception/plans/execution-plan.md
- aidlc-docs/archive/20261218-openmetadata-starrocks-grants/full-artifacts/aidlc-docs/current/inception/requirements/requirement-verification-questions.md
- aidlc-docs/archive/20261218-openmetadata-starrocks-grants/full-artifacts/aidlc-docs/current/inception/requirements/requirements.md
- aidlc-docs/archive/20261218-openmetadata-starrocks-grants/full-artifacts/infra/openmetadata/lakehouse_openmetadata/grants_model.py
- aidlc-docs/archive/20261218-openmetadata-starrocks-grants/full-artifacts/infra/openmetadata/lakehouse_openmetadata/grants.py
- aidlc-docs/archive/20261218-openmetadata-starrocks-grants/full-artifacts/infra/openmetadata/lakehouse_openmetadata/__main__.py
- aidlc-docs/archive/20261218-openmetadata-starrocks-grants/full-artifacts/infra/airflow/platform_dags/openmetadata_sync.py
- aidlc-docs/archive/20261218-openmetadata-starrocks-grants/full-artifacts/infra/starrocks/starrocks_common.py
- aidlc-docs/archive/20261218-openmetadata-starrocks-grants/full-artifacts/scripts/setup/prepare-openmetadata.py
- aidlc-docs/archive/20261218-openmetadata-starrocks-grants/full-artifacts/scripts/operations/openmetadata-status.py
- aidlc-docs/archive/20261218-openmetadata-starrocks-grants/full-artifacts/scripts/lakehouse.sh
- aidlc-docs/archive/20261218-openmetadata-starrocks-grants/full-artifacts/docs/reference/openmetadata.md
- aidlc-docs/archive/20261218-openmetadata-starrocks-grants/full-artifacts/docs/reference/starrocks.md
- aidlc-docs/archive/20261218-openmetadata-starrocks-grants/full-artifacts/docs/journeys/data-product-owner.md
- aidlc-docs/archive/20261218-openmetadata-starrocks-grants/full-artifacts/docs/journeys/platform-admin.md
- aidlc-docs/archive/20261218-openmetadata-starrocks-grants/full-artifacts/docs/future-work.md
- aidlc-docs/archive/20261218-openmetadata-starrocks-grants/full-artifacts/CHANGELOG.md
- aidlc-docs/archive/20261218-openmetadata-starrocks-grants/full-artifacts/tests/openmetadata/test_grants_model.py
- aidlc-docs/archive/20261218-openmetadata-starrocks-grants/full-artifacts/tests/openmetadata/test_grants_sync.py
- aidlc-docs/archive/20261218-openmetadata-starrocks-grants/full-artifacts/tests/openmetadata/test_runtime.py
- aidlc-docs/archive/20261218-openmetadata-starrocks-grants/full-artifacts/tests/starrocks/test_product_access.py

## Archive
- Full artifacts and audit snapshot: `aidlc-docs/archive/20261218-openmetadata-starrocks-grants/full-artifacts/`
