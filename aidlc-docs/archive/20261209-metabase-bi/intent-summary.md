# Intent Summary: Metabase BI

## Intent
Metabase BI (`20261209-metabase-bi`)

## Objective
Metabase as the platform's BI tool, querying StarRocks directly, with each product's semantic model (the Apache Ossie files used by the LibreChat agent) pushed into Metabase by the platform, per environment.

## Date
2026-12-09

## Scope
Included: compose.metabase.yml (metabase, metabase-db, metabase-sync); Metabase OSS 0.65.6 image with the vendored community StarRocks driver 1.2.0; LDAP sign-in (cn=metabase); bootstrap (admin, API key, LDAP, connections, sample content removal); the metabase-sync service (groups, permissions, collections, memberships from Keycloak, table and field metadata, foreign keys, metric cards from the Ossie models); StarRocks BI users and roles per product and environment on network starrocks-bi; Keycloak client metabase-sync; lakehouse.sh start-metabase, stop-metabase, metabase-status [--sync-now]; docs and tests. Excluded: Metabase Models (follow-up), dashboards as code, Keycloak SSO and per-person StarRocks identity (paid), audit read levels and restricted models, the metabase_audit source, semantic-model benchmarking.

## Units / workstreams
metabase-bi

## Major requirements
- Optional module with its own start, stop and status commands; plain start never starts it, stop stops it first.
- One Metabase connection per product and environment; each role queries the environments its access level reads (analysts prod only); All Users query nothing managed.
- People sign in with their LDAP username or email; role-platform-admin members are Metabase admins.
- The products' Ossie models (uat and prod branches) become table and field metadata, foreign keys and metric cards every 15 minutes; unsupported items are skipped with reasons in metabase-status.

## Architecture and design decisions
- Shared read-only BI users 'srv-<product>-bi[-uat]'@'<BI subnet>' with roles bi_<product>_<env>, since per-person identity is a paid feature; the person appears only in the SQL comment.
- Closed collections per product and environment, because OSS cannot block viewing data (view-data blocked is paid).
- The sync reuses semantic_models_mcp (fetch, validation, uat rewrite) as a shared package.
- Ossie metric SQL compiled to legacy MBQL by a parser that never executes SQL; metrics stay on source tables.
- Metabase Models not created; recorded as a follow-up.

## Implementation decisions
- Metabase 0.65.6 image with the driver jar checked against SHA256SUMS and LDAP/StarRocks CAs added to a JVM truststore copy.
- Networks: metabase, metabase-identity and starrocks-bi internal; metabase-egress for the sync's GitHub reads; metabase-web carries only the published port with outbound NAT off.
- SyncState (state.json) maps metric keys to card IDs and fingerprints; cycles hold a flock on cycle.lock.
- MB_LOAD_SAMPLE_CONTENT=false plus bootstrap removal of is_sample databases and collections.
- Connection creates retried up to 4 times, 10 s apart, on HTTP 400.

## Deviations
- Build and Test found five defects (no published port on internal-only networks, transient connection-create 400, permission graphs and LDAP settings re-sent because Metabase omits defaults, overlapping cycles, sample database exposed), fixed before merge.
- Test fakes now store permission graphs and settings as Metabase does.

## Verification
construction/build-and-test/build-and-test-summary.md: live 2026-12-09 on branch metabase-bi: LDAP sign-in for four personas, wrong password refused; per-role connections queried as srv-<product>-bi[-uat]; 92 metric cards per environment (20 tpch, 72 audit), five tpch cards equal to direct SQL; 8 skips (composite relationships); repeated sync and bootstrap idempotent; module stop/start keeps core and data; memory within limits (Metabase 1.27/1.76 GiB). Five live-found defects fixed (metabase-web port network, connection-create retry, default-aware permission and LDAP checks, cycle lock, sample content removed). Tests: host 1150 passed, 6 skipped, 2 failures outside the intent (Airflow case collision on macOS; lakehouse_starrocks '¹' port); in-image 135 and 49 passed; docs links clean. Not checked live: the '-- Metabase:: userID' comment in the StarRocks audit log; the query builder offering joined columns. Approved by the user with the Metabase Models follow-up.

## Canonical documents updated
- aidlc-docs/knowledge/opensource-lakehouse-infra/application-design.md
- aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/metabase-bi.md
- aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/starrocks-sql-access.md
- aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/lakehouse-product-access.md
- aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/librechat-data-agent.md

## Superseded decisions
- Paused intent 20261130-metabase-semantic-model (lakehouse.local/semantic-model/v1 contract) replaced by the Ossie-based design; see archive requirements-20261130-paused.md.
- Metabase on internal networks only replaced by the added metabase-web port network (Build and Test).

## Archived artifacts
- aidlc-docs/archive/20261209-metabase-bi/full-artifacts/aidlc-docs/current/construction/build-and-test/build-and-test-summary.md
- aidlc-docs/archive/20261209-metabase-bi/full-artifacts/aidlc-docs/current/construction/build-and-test/build-instructions.md
- aidlc-docs/archive/20261209-metabase-bi/full-artifacts/aidlc-docs/current/construction/build-and-test/integration-test-instructions.md
- aidlc-docs/archive/20261209-metabase-bi/full-artifacts/aidlc-docs/current/construction/build-and-test/unit-test-instructions.md
- aidlc-docs/archive/20261209-metabase-bi/full-artifacts/aidlc-docs/current/construction/metabase-bi/functional-design/functional-design.md
- aidlc-docs/archive/20261209-metabase-bi/full-artifacts/aidlc-docs/current/construction/plans/metabase-bi-code-generation-plan.md
- aidlc-docs/archive/20261209-metabase-bi/full-artifacts/aidlc-docs/current/deploy/deploy_instructions.md
- aidlc-docs/archive/20261209-metabase-bi/full-artifacts/aidlc-docs/current/deploy/pr_request.md
- aidlc-docs/archive/20261209-metabase-bi/full-artifacts/aidlc-docs/current/inception/application-design/application-design.md
- aidlc-docs/archive/20261209-metabase-bi/full-artifacts/aidlc-docs/current/inception/plans/execution-plan.md
- aidlc-docs/archive/20261209-metabase-bi/full-artifacts/aidlc-docs/current/inception/requirements/requirement-verification-questions.md
- aidlc-docs/archive/20261209-metabase-bi/full-artifacts/aidlc-docs/current/inception/requirements/requirements-20261130-paused.md
- aidlc-docs/archive/20261209-metabase-bi/full-artifacts/aidlc-docs/current/inception/requirements/requirements.md
- aidlc-docs/archive/20261209-metabase-bi/full-artifacts/aidlc-docs/current/inception/trial/trial-findings-20261130.md
- aidlc-docs/archive/20261209-metabase-bi/full-artifacts/aidlc-docs/current/inception/trial/trial-findings.md
- aidlc-docs/archive/20261209-metabase-bi/full-artifacts/compose.metabase.yml
- aidlc-docs/archive/20261209-metabase-bi/full-artifacts/infra/metabase/Dockerfile
- aidlc-docs/archive/20261209-metabase-bi/full-artifacts/infra/metabase/bootstrap-metabase.py
- aidlc-docs/archive/20261209-metabase-bi/full-artifacts/infra/metabase/lakehouse-entrypoint.sh
- aidlc-docs/archive/20261209-metabase-bi/full-artifacts/infra/metabase/plugins/README.md
- aidlc-docs/archive/20261209-metabase-bi/full-artifacts/infra/metabase/plugins/SHA256SUMS
- aidlc-docs/archive/20261209-metabase-bi/full-artifacts/infra/metabase/sync
- aidlc-docs/archive/20261209-metabase-bi/full-artifacts/scripts/setup/prepare-metabase.py
- aidlc-docs/archive/20261209-metabase-bi/full-artifacts/scripts/operations/metabase-sync-status.py
- aidlc-docs/archive/20261209-metabase-bi/full-artifacts/scripts/verify/metabase-sync-tests.sh
- aidlc-docs/archive/20261209-metabase-bi/full-artifacts/docs/reference/metabase.md
- aidlc-docs/archive/20261209-metabase-bi/full-artifacts/tests/metabase
- aidlc-docs/archive/20261209-metabase-bi/full-artifacts/tests/metabase_sync
- aidlc-docs/archive/20261209-metabase-bi/full-artifacts/tests/keycloak/test_metabase_sync_client_contract.py
- aidlc-docs/archive/20261209-metabase-bi/full-artifacts/tests/starrocks/test_starrocks_bi_users.py

## Archive
- Full artifacts and audit snapshot: `aidlc-docs/archive/20261209-metabase-bi/full-artifacts/`
