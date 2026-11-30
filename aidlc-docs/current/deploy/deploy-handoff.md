# Deploy Handoff — Polaris Audit Capture

Intent `20261126-polaris-audit-capture`. Branch `polaris-audit-capture` → PR to `main` (change process: branch → PR to `main`). Already running on this platform since 2026-11-26 (Build and Test deployed it).

## PR description (draft)
**Polaris audit capture for the audit data product**

- Polaris persists catalog events (every 1.8.0 event type except `CHECK_EXISTS_TABLE`; `config_response` dropped) and Iceberg scan and commit reports; `lakehouse_spark` no longer disables Iceberg's REST metrics reporting (Spark runtime and Jupyter images rebuilt by `start`).
- `polaris-db` serves TLS (own CA); `pg_hba.conf` admits the new logins `polaris_audit_reader` and `polaris_audit_purge` only over TLS.
- One-shot `polaris-audit-export-init`: schema `audit_export` with three read-only views (realm filtered, names resolved); hourly `polaris-audit-purge` deletes rows older than 30 days.
- StarRocks JDBC catalog `polaris_audit` over the views (vendored PostgreSQL JDBC 42.7.14, SHA-256 locked, `verify-full`), granted through the new platform source `platform_sources.polaris_audit` (`audit.yaml`: owners, developers, writer).
- Internal network `polaris-audit` (polaris-db, StarRocks FE and BE).
- Docs: Polaris, StarRocks, data products, operations, security, limitations (incl. stale credentials after sleep), workload Python.
- Also carries two post-closure doc commits of the previous intent (single-file mount caveat, incident record).
- Tests: 764 passed; live checks in `aidlc-docs/current/construction/build-and-test/build-and-test-summary.md`.

## Deploy steps (another machine, or a reset)
1. `git pull` on `main`; nothing may run that replaces mounted files while containers run (no `git stash`/`checkout` of other versions; see limitations).
2. `./scripts/lakehouse.sh start` — prepares passwords, certificates and Polaris properties; rebuilds images; restarts `polaris-db` (TLS) and Polaris; export bootstrap; purge; StarRocks catalog and grants.
3. `./scripts/lakehouse.sh start-airflow` — Airflow runs pick up the rebuilt Spark runtime image.
4. `./scripts/lakehouse.sh status` — `audit-purge … healthy`, `polaris-audit    catalog polaris_audit present`.
5. Before a future Polaris upgrade: `DROP SCHEMA audit_export CASCADE` first (docs/reference/polaris.md).

## Rollback
Revert the PR's commits and run `start`: Polaris loses the capture keys (recreated), `lakehouse_spark` disables reporting again. The views, logins, purge container and catalog are additive; remove them by hand if wanted (`DROP SCHEMA audit_export CASCADE; DROP ROLE …`, `DROP CATALOG polaris_audit`, `docker rm -f lakehouse-local-polaris-audit-purge-1`).

## Runbook (lightweight)
| Symptom | Check | Action |
|---|---|---|
| `audit-purge` unhealthy | `docker logs lakehouse-local-polaris-audit-purge-1` | fix the cause (TLS, login), `start` |
| Audit bronze fails in `loadTable` with expired/unknown access key | smoke check works? | `docker restart lakehouse-local-polaris-1` (stale credential cache after sleep) |
| `catalog polaris_audit missing` | StarRocks bootstrap output | `python3 infra/starrocks/bootstrap-starrocks.py --runtime-only` |
| Polaris won't start after a config change | `docker logs lakehouse-local-polaris-1` (`SRCFG`) | fix the property in `infra/polaris/polaris_audit_events.py`, `start` |
