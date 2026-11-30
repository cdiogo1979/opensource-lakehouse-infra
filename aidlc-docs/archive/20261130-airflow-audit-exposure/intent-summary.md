# Intent Summary: Airflow Audit Exposure

## Intent
Airflow Audit Exposure (`20261130-airflow-audit-exposure`)

## Objective
Platform support for the audit data product's Airflow source: read-only views over Airflow's DAG runs, task instances, task history and audit log, a TLS-only reader, the StarRocks JDBC catalog airflow_audit and platform_sources.airflow_audit grants.

## Date
2026-11-30

## Scope
Airflow module (airflow-postgres TLS and pg_hba, export one-shot, start-airflow drop/migrate/apply), core network airflow-audit and certificates, StarRocks catalog and grants (generalized audit_catalogs.py, postgres_tls.py), product model, reset, docs. Paired with opensource-lakehouse-audit-dp 20261130-airflow-job-audit. PR #6.

## Units / workstreams
airflow-audit-exposure (one unit), paired product intent 20261130-airflow-job-audit

## Major requirements
- Four views in schema audit_export of Airflow's database (AD-1 of the product intent), every row, UTC timestamps, jsonb/uuid as text, ms watermark columns.
- Reader airflow_audit_reader: four views only, read-only, TLS only (hostssl, scram); catalog airflow_audit (verify-full, locked driver); platform_sources.airflow_audit for owner, developer, writer.
- Security Baseline on; Resiliency off (PoC); PBT Partial.

## Architecture and design decisions
- AD-1 internal network airflow-audit defined in compose.core.yml; members airflow-postgres, starrocks-fe, starrocks-be (RA Q1:A).
- AD-2 start-airflow: airflow-postgres first, drop audit_export, airflow-init migrates, apply (RA Q2:A); failures warn.
- AD-3 one-shot airflow-audit-export-init {drop|apply} with run --rm (fresh mounts).
- AD-4 separate airflow-postgres entrypoint and pg_hba (polaris-db untouched).
- AD-5/AD-6 audit_catalogs.py (CatalogSpec) and postgres_tls.py (TlsTarget) shared with Polaris; Polaris properties, fingerprint and files unchanged.
- AD-7 reader password at start; catalog created whether or not Airflow runs.

## Implementation decisions
- client_min_messages = warning in the export SQL (no 'does not exist, skipping' noise).
- Model.catalog_readers keyed by source replaces polaris_audit_readers; missing catalogs skip only their own grants.
- Owner pgpass rewritten by provision-airflow-secrets.sh on every run.

## Deviations
- Incident: branch switches in this repository at 09:27-09:56Z while the platform ran broke single-file mounts; audit runs failed 09:50-13:20Z and the Polaris purge failed; containers recreated (start-airflow; restart of polaris-db, polaris-audit-purge, jupyterhub). Working rule: no branch switches while the platform runs (worktrees).
- Knowledge documents updated after live Build and Test, in the feature PR, rather than at compaction.
- Follow-ups: seven idle airflow-spark-run containers; Airflow task logs not persisted; lakehouse_starrocks port-digit PBT finding; starrocks_audit failures 2026-11-27 to 2026-11-30 seen in the new gold views.

## Verification
construction/build-and-test/build-and-test-summary.md: pytest 808 passed, 3 skipped (one unrelated existing PBT case deselected); SQL on a schema copy; live checks I-1 to I-16 (TLS-only reader, verify-full, read-only, network members, StarRocks types and counts, grants, status, polaris_audit unchanged); the audit product's uat and production loads (2026-11-30).

## Canonical documents updated
- aidlc-docs/knowledge/opensource-lakehouse-infra/application-design.md
- aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/airflow-audit-export.md
- aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/starrocks-sql-access.md
- aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/lakehouse-product-access.md
- aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/polaris-audit-export.md

## Superseded decisions
- polaris_audit_catalog.py and the standalone polaris-db certificate logic superseded by audit_catalogs.py and postgres_tls.py (behavior unchanged).

## Archived artifacts
- aidlc-docs/archive/20261130-airflow-audit-exposure/full-artifacts/aidlc-docs/current/inception/application-design/application-design.md
- aidlc-docs/archive/20261130-airflow-audit-exposure/full-artifacts/aidlc-docs/current/inception/application-design/component-dependency.md
- aidlc-docs/archive/20261130-airflow-audit-exposure/full-artifacts/aidlc-docs/current/inception/application-design/component-methods.md
- aidlc-docs/archive/20261130-airflow-audit-exposure/full-artifacts/aidlc-docs/current/inception/application-design/components.md
- aidlc-docs/archive/20261130-airflow-audit-exposure/full-artifacts/aidlc-docs/current/inception/application-design/services.md
- aidlc-docs/archive/20261130-airflow-audit-exposure/full-artifacts/aidlc-docs/current/inception/plans/application-design-plan.md
- aidlc-docs/archive/20261130-airflow-audit-exposure/full-artifacts/aidlc-docs/current/inception/plans/execution-plan.md
- aidlc-docs/archive/20261130-airflow-audit-exposure/full-artifacts/aidlc-docs/current/inception/requirements/requirement-verification-questions.md
- aidlc-docs/archive/20261130-airflow-audit-exposure/full-artifacts/aidlc-docs/current/inception/requirements/requirements.md
- aidlc-docs/archive/20261130-airflow-audit-exposure/full-artifacts/aidlc-docs/current/construction/airflow-audit-exposure/code/summary.md
- aidlc-docs/archive/20261130-airflow-audit-exposure/full-artifacts/aidlc-docs/current/construction/airflow-audit-exposure/functional-design/business-logic-model.md
- aidlc-docs/archive/20261130-airflow-audit-exposure/full-artifacts/aidlc-docs/current/construction/airflow-audit-exposure/functional-design/business-rules.md
- aidlc-docs/archive/20261130-airflow-audit-exposure/full-artifacts/aidlc-docs/current/construction/airflow-audit-exposure/functional-design/domain-entities.md
- aidlc-docs/archive/20261130-airflow-audit-exposure/full-artifacts/aidlc-docs/current/construction/build-and-test/build-and-test-summary.md
- aidlc-docs/archive/20261130-airflow-audit-exposure/full-artifacts/aidlc-docs/current/construction/plans/airflow-audit-exposure-code-generation-plan.md
- aidlc-docs/archive/20261130-airflow-audit-exposure/full-artifacts/aidlc-docs/current/construction/plans/airflow-audit-exposure-functional-design-plan.md

## Archive
- Full artifacts and audit snapshot: `aidlc-docs/archive/20261130-airflow-audit-exposure/full-artifacts/`
