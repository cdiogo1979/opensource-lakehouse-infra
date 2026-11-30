# Intent Summary: Polaris Audit Capture

## Intent
Polaris Audit Capture (`20261126-polaris-audit-capture`)

## Objective
Platform support for the audit data product's Polaris source: Polaris persists catalog events and Iceberg scan and commit reports; read-only export views over TLS through the StarRocks JDBC catalog polaris_audit; platform_sources.polaris_audit grants; 30-day purge.

## Date
2026-11-30

## Scope
Polaris properties, lakehouse_spark reporting (image rebuilds), polaris-db TLS and pg_hba, export bootstrap and logins, purge service, vendored JDBC driver and catalog, product model, docs. Paired with opensource-lakehouse-audit-dp 20261126-polaris-catalog-audit. Closure also adds the polaris-audit network to reset.

## Units / workstreams
U1 polaris-capture, U2 polaris-db-export, U3 starrocks-polaris-catalog

## Major requirements
- Capture events (all but CHECK_EXISTS_TABLE) and scan/commit reports; Spark reporting on.
- TLS on polaris-db for the new logins only; read-only login on three views; StarRocks JDBC catalog with a vendored, locked driver; platform_sources.polaris_audit.
- Hourly purge of rows older than 30 days by a dedicated service.
- Security Baseline on; PBT Partial; Resiliency turned off (PoC).

## Architecture and design decisions
- PD-1 network: internal polaris-audit defined in compose.core.yml (revised).
- PD-2 views re-created every start; drop audit_export before Polaris upgrades.
- PD-3 one-shot export bootstrap with psql variables for secrets.
- PD-5 pg_hba hostssl + scram for the two logins, reject otherwise, Polaris's rule unchanged.
- PD-6 driver vendored, file:// on FE and BE.
- PD-7 catalog password tracked by a fingerprint.
- PD-8 Polaris recreated when its properties change.
- Failures of export or catalog warn; start continues.

## Implementation decisions
- Event types in infra/polaris/polaris_audit_events.py (149, 147 recorded); config_response denylisted.
- Catalog property render/parse moved to starrocks_common.
- Runtime bootstrap applies grants after creating the catalog.
- PostgreSQL JDBC 42.7.14 (42.7.15 too recent).

## Deviations
- Allowlist key fixed after Polaris refused to start (outage 2026-11-26 14:29-14:36Z).
- polaris-db network moved from compose.starrocks.yml to a core-defined network after a core-only Compose command recreated it.
- SELECT on audit_export added to USAGE.
- git stash broke single-file mounts (Airflow runs failed 15:20, 16:20Z); restarted the containers.
- Stale storage credentials after the host slept; Polaris restarted; documented in limitations.md.
- Closure: reset gains the polaris-audit network.

## Verification
construction/build-and-test/build-and-test-summary.md: pytest 764 passed; live checks I-1 to I-10 passed after three fixes; the audit product's uat and production loads (2026-11-30).

## Canonical documents updated
- aidlc-docs/knowledge/opensource-lakehouse-infra/application-design.md
- aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/starrocks-sql-access.md
- aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/lakehouse-product-access.md
- aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/workload-python-environment.md
- aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/polaris-audit-export.md

## Superseded decisions
- polaris-db on network starrocks via compose.starrocks.yml -> polaris-audit network in core.
- USAGE only -> USAGE + SELECT on audit_export.
- polaris.event-listener.type and listener-config. key -> types and <listener>.enabled-event-types.
- Resiliency Baseline decisions -> baseline off; NFR stages skipped.

## Archived artifacts
- aidlc-docs/archive/20261126-polaris-audit-capture/full-artifacts/aidlc-docs/current/construction/build-and-test/build-and-test-summary.md
- aidlc-docs/archive/20261126-polaris-audit-capture/full-artifacts/aidlc-docs/current/construction/build-and-test/build-instructions.md
- aidlc-docs/archive/20261126-polaris-audit-capture/full-artifacts/aidlc-docs/current/construction/build-and-test/integration-test-instructions.md
- aidlc-docs/archive/20261126-polaris-audit-capture/full-artifacts/aidlc-docs/current/construction/build-and-test/performance-test-instructions.md
- aidlc-docs/archive/20261126-polaris-audit-capture/full-artifacts/aidlc-docs/current/construction/build-and-test/security-test-instructions.md
- aidlc-docs/archive/20261126-polaris-audit-capture/full-artifacts/aidlc-docs/current/construction/build-and-test/unit-test-instructions.md
- aidlc-docs/archive/20261126-polaris-audit-capture/full-artifacts/aidlc-docs/current/construction/plans/polaris-audit-capture-code-generation-plan.md
- aidlc-docs/archive/20261126-polaris-audit-capture/full-artifacts/aidlc-docs/current/construction/plans/polaris-audit-capture-functional-design-plan.md
- aidlc-docs/archive/20261126-polaris-audit-capture/full-artifacts/aidlc-docs/current/construction/plans/polaris-audit-capture-nfr-requirements-plan.md
- aidlc-docs/archive/20261126-polaris-audit-capture/full-artifacts/aidlc-docs/current/construction/polaris-audit-capture/code/summary.md
- aidlc-docs/archive/20261126-polaris-audit-capture/full-artifacts/aidlc-docs/current/construction/polaris-audit-capture/functional-design/business-logic-model.md
- aidlc-docs/archive/20261126-polaris-audit-capture/full-artifacts/aidlc-docs/current/construction/polaris-audit-capture/functional-design/business-rules.md
- aidlc-docs/archive/20261126-polaris-audit-capture/full-artifacts/aidlc-docs/current/construction/polaris-audit-capture/functional-design/domain-entities.md
- aidlc-docs/archive/20261126-polaris-audit-capture/full-artifacts/aidlc-docs/current/deploy/deploy-handoff.md
- aidlc-docs/archive/20261126-polaris-audit-capture/full-artifacts/aidlc-docs/current/inception/application-design/application-design.md
- aidlc-docs/archive/20261126-polaris-audit-capture/full-artifacts/aidlc-docs/current/inception/application-design/component-dependency.md
- aidlc-docs/archive/20261126-polaris-audit-capture/full-artifacts/aidlc-docs/current/inception/application-design/component-methods.md
- aidlc-docs/archive/20261126-polaris-audit-capture/full-artifacts/aidlc-docs/current/inception/application-design/components.md
- aidlc-docs/archive/20261126-polaris-audit-capture/full-artifacts/aidlc-docs/current/inception/application-design/services.md
- aidlc-docs/archive/20261126-polaris-audit-capture/full-artifacts/aidlc-docs/current/inception/plans/application-design-plan.md
- aidlc-docs/archive/20261126-polaris-audit-capture/full-artifacts/aidlc-docs/current/inception/plans/execution-plan.md
- aidlc-docs/archive/20261126-polaris-audit-capture/full-artifacts/aidlc-docs/current/inception/requirements/requirement-verification-questions.md
- aidlc-docs/archive/20261126-polaris-audit-capture/full-artifacts/aidlc-docs/current/inception/requirements/requirements.md

## Archive
- Full artifacts and audit snapshot: `aidlc-docs/archive/20261126-polaris-audit-capture/full-artifacts/`
