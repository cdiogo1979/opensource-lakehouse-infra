# Intent Summary: OpenMetadata Catalog

## Intent
OpenMetadata Catalog (`20261217-openmetadata`)

## Objective
OpenMetadata as an optional platform module: a catalog of the products' StarRocks tables, views and MVs (prod and uat) with profiles, sample rows and view and MV lineage, the Metabase dashboards of the product collections, every Airflow DAG with its runs, the latest table and column lineage from the audit product's gold lineage tables, and domains, teams, owners and data-value access from the product files and Keycloak.

## Date
2026-12-18

## Scope
Included: compose.openmetadata.yml (OpenMetadata 2.1.1 server, migrate, Postgres, OpenSearch) with Keycloak sign-in; token key and bootstrap (bots, default rules, admin token); Keycloak clients openmetadata and openmetadata-sync; StarRocks service users srv-openmetadata and srv-openmetadata-lineage; Airflow Viewer openmetadata-ingest; Metabase ingestion API key; the runner package infra/openmetadata/lakehouse_openmetadata (configurations, access sync, lineage publish, incremental selection, view lineage); the platform DAG bundle and DAG platform-openmetadata_sync; lakehouse.sh start-openmetadata, stop-openmetadata, openmetadata-status [--sync-now]; docs and canonical knowledge. Excluded (queued as next intents in docs/future-work.md): the LibreChat agent and MCP servers in the catalog; data product creation in OpenMetadata with a domain parameter in the product YAML; live StarRocks access grants as a table property. Not changed: the StarRocks FE memory limit (OOM kills found during Build and Test are a platform finding).

## Units / workstreams
openmetadata

## Major requirements
- Optional module with start, stop and status commands; needs StarRocks and Airflow; plain start never starts it.
- Catalog of the products' prod and uat StarRocks tables, views and MVs, Metabase dashboards of product collections, every Airflow DAG, profiles (10% sample) and 20 sample rows, latest Spark lineage.
- Domains, teams, admins, owners and who sees data values follow the product files and Keycloak groups.
- Secrets never in logs or configurations on disk; each task container mounts only its own secrets.

## Architecture and design decisions
- The platform DAG platform-openmetadata_sync, not OpenMetadata's pipeline service, fills the catalog; one ingestion container at a time (1536 MiB).
- One StarRocks database service per environment, one OpenMetadata database per StarRocks catalog (SET CATALOG in init_command).
- Data values gated by per product and environment value roles matching LakehouseEnvironment and LakehouseProduct tags.
- Latest lineage from the audit gold tables, published with a platform marker; only marked edges are ever removed.
- View and MV lineage by OpenMetadata's incremental view-lineage workflow (added in Build and Test at the user's request).
- Incremental samples and profiles: tables written after their latest profile, never profiled, or older than 7 days (added in Build and Test at the user's request).

## Implementation decisions
- Each workflow in its own spawned process (engine cache by URL); exact databaseFilterPattern per catalog.
- Profiler threadCount 1 and an explicit metric list without median, quartiles and histogram.
- Owner team owns assets; developers edit through <product>-editor (single owning team rule).
- Leftover sync containers removed at task start and on SIGTERM; any failed record fails the task.

## Deviations
- BR-8.7: DAG max_active_tasks=1 instead of a pool.
- Owners: one owner team plus an editor role instead of owner and developer teams as owners (OpenMetadata 2.1 ownership rule).
- Two features added during Build and Test (view lineage, incremental data values); the profiler is single-threaded after StarRocks FE OOM kills.

## Verification
construction/build-and-test/build-and-test-summary.md: unit and property tests 51 passed; host suite 1251 passed, 7 skipped (one JupyterHub test file not collectable in the test environment). Live on the platform: runs manual__2026-12-17T23:45:19, scheduled__2026-12-18T03:00 and manual__2026-12-18T10:07 succeeded (58 tables per environment, 37 DAGs, access and value roles, 25 Spark lineage edges, 18 MVs per environment with view lineage, incremental profiling 28 min -> 6.5 min). Not verified live and accepted by the user ('approve and close the intent'): Metabase ingestion (Metabase not running; skipped at the user's request; connector passed trial T-5), browser sign-in (OIDC passed trial T-3), and stop-openmetadata.

## Canonical documents updated
- aidlc-docs/knowledge/opensource-lakehouse-infra/application-design.md
- aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/openmetadata-catalog.md
- aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/airflow-workflows.md
- aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/lakehouse-product-access.md
- aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/metabase-bi.md
- aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/starrocks-sql-access.md

## Superseded decisions
- Owner and developer teams both owning assets -> owner team only plus <product>-editor role; see archived build-and-test-summary.md.
- Profiler threadCount 5 -> 1; full re-profile every run -> incremental selection; see archived build-and-test-summary.md.

## Archived artifacts
- aidlc-docs/archive/20261217-openmetadata/full-artifacts/aidlc-docs/current/construction/build-and-test/build-and-test-summary.md
- aidlc-docs/archive/20261217-openmetadata/full-artifacts/aidlc-docs/current/construction/build-and-test/build-instructions.md
- aidlc-docs/archive/20261217-openmetadata/full-artifacts/aidlc-docs/current/construction/build-and-test/integration-test-instructions.md
- aidlc-docs/archive/20261217-openmetadata/full-artifacts/aidlc-docs/current/construction/build-and-test/unit-test-instructions.md
- aidlc-docs/archive/20261217-openmetadata/full-artifacts/aidlc-docs/current/construction/openmetadata/code/code-summary.md
- aidlc-docs/archive/20261217-openmetadata/full-artifacts/aidlc-docs/current/construction/openmetadata/functional-design/business-logic-model.md
- aidlc-docs/archive/20261217-openmetadata/full-artifacts/aidlc-docs/current/construction/openmetadata/functional-design/business-rules.md
- aidlc-docs/archive/20261217-openmetadata/full-artifacts/aidlc-docs/current/construction/openmetadata/functional-design/domain-entities.md
- aidlc-docs/archive/20261217-openmetadata/full-artifacts/aidlc-docs/current/construction/openmetadata/trial/trial-findings.md
- aidlc-docs/archive/20261217-openmetadata/full-artifacts/aidlc-docs/current/construction/plans/openmetadata-code-generation-plan.md
- aidlc-docs/archive/20261217-openmetadata/full-artifacts/aidlc-docs/current/construction/plans/openmetadata-functional-design-plan.md
- aidlc-docs/archive/20261217-openmetadata/full-artifacts/aidlc-docs/current/inception/application-design/application-design.md
- aidlc-docs/archive/20261217-openmetadata/full-artifacts/aidlc-docs/current/inception/application-design/component-dependency.md
- aidlc-docs/archive/20261217-openmetadata/full-artifacts/aidlc-docs/current/inception/application-design/component-methods.md
- aidlc-docs/archive/20261217-openmetadata/full-artifacts/aidlc-docs/current/inception/application-design/components.md
- aidlc-docs/archive/20261217-openmetadata/full-artifacts/aidlc-docs/current/inception/application-design/services.md
- aidlc-docs/archive/20261217-openmetadata/full-artifacts/aidlc-docs/current/inception/plans/application-design-plan.md
- aidlc-docs/archive/20261217-openmetadata/full-artifacts/aidlc-docs/current/inception/plans/execution-plan.md
- aidlc-docs/archive/20261217-openmetadata/full-artifacts/aidlc-docs/current/inception/requirements/requirement-verification-questions.md
- aidlc-docs/archive/20261217-openmetadata/full-artifacts/aidlc-docs/current/inception/requirements/requirements.md
- aidlc-docs/archive/20261217-openmetadata/full-artifacts/compose.openmetadata.yml
- aidlc-docs/archive/20261217-openmetadata/full-artifacts/infra/openmetadata
- aidlc-docs/archive/20261217-openmetadata/full-artifacts/infra/airflow/platform_dags
- aidlc-docs/archive/20261217-openmetadata/full-artifacts/infra/airflow/ensure-broker-viewer.py
- aidlc-docs/archive/20261217-openmetadata/full-artifacts/scripts/operations/openmetadata-status.py
- aidlc-docs/archive/20261217-openmetadata/full-artifacts/scripts/setup/prepare-openmetadata.py
- aidlc-docs/archive/20261217-openmetadata/full-artifacts/docs/reference/openmetadata.md
- aidlc-docs/archive/20261217-openmetadata/full-artifacts/docs/future-work.md
- aidlc-docs/archive/20261217-openmetadata/full-artifacts/CHANGELOG.md
- aidlc-docs/archive/20261217-openmetadata/full-artifacts/tests/openmetadata

## Archive
- Full artifacts and audit snapshot: `aidlc-docs/archive/20261217-openmetadata/full-artifacts/`
