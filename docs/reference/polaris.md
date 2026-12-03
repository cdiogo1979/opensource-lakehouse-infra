# Polaris

Reference: the Iceberg catalog and its permissions. Back to the [README](../../README.md).

- **Catalogs**: three shared catalogs, one per environment. Each allows every product's bucket, and each product's namespace lives in its own bucket (this needs the Polaris feature `ALLOW_NAMESPACE_CUSTOM_LOCATION`, set in `infra/polaris/oidc.properties`).
- **Roles**: Polaris accepts Keycloak tokens and maps any product group (`role-<token>-<role>`) to the principal role of the same name.
- **Grants**: per product role and catalog, a catalog role with `NAMESPACE_LIST` and `CATALOG_READ_PROPERTIES`, plus the [level's privileges](data-products.md#access-levels) on the product's namespace only. Grants that no product file describes are revoked and reported.
- **Principals**: Polaris needs a principal for every Keycloak user. The scheduled reconciler (`polaris-group-reconciler`, every `POLARIS_GROUP_RECONCILE_INTERVAL_SECONDS`, default 300) creates them and keeps their roles in sync with Keycloak groups. It runs the repository's current code (mounted read-only) and shows as `reconciler` in `./scripts/lakehouse.sh status`.
- **Storage credentials**: for each table it serves, Polaris issues short-lived RustFS credentials scoped to the table (one hour, cached for 10 minutes); workloads never receive root keys.
- **Audit capture**: see [Audit capture](#audit-capture) below.
- **Management endpoint**: it stays inside the container (port 8182 is not published). Check readiness with `docker compose -f compose.core.yml exec polaris curl --fail --silent http://127.0.0.1:8182/q/health/ready`.

## Audit capture

All the platform's audit and lineage signals, how they connect and how to use them: [Observability](observability.md).

Polaris records catalog activity in its own database, and the audit data product reads it through the StarRocks catalog `polaris_audit` (intent `20261126-polaris-audit-capture`).

- **What is recorded** (settings written by `scripts/setup/prepare-runtime.py`, from `infra/polaris/polaris_audit_events.py`):
  - **catalog events** (listener `persistence-in-memory-buffer`, table `polaris_schema.events`): a `BEFORE_` and an `AFTER_` row per catalog call (create, load, update, rename and drop of tables, views and namespaces; config, grants, principals and roles), with the principal, the request id and the resource. Every event type of Polaris 1.8.0 is recorded except `CHECK_EXISTS_TABLE` (StarRocks calls it constantly). The config call's full response (`config_response`) is left out. A failed or denied call has only its `BEFORE_` row;
  - **Iceberg scan and commit reports** (reporter `persisting`, tables `scan_metrics_report` and `commit_metrics_report`): what Spark sends after every scan (table, snapshot, filter, projected columns, files and bytes) and every commit (operation, files and records added and removed). Spark sends them by default; `lakehouse_spark` doesn't turn them off.
- **Buffer**: events are written every 5 seconds or 5 events; events not yet written are lost if Polaris stops abruptly.
- **Volume**: about 1,500 rows an hour with the current platform activity; rows older than **30 days** are deleted hourly by the service `polaris-audit-purge` (`audit-purge` in `status`).
- **Export**: `polaris-audit-export-init` (run by `start` after Polaris) creates the logins `polaris_audit_reader` (reads only the three views) and `polaris_audit_purge` (deletes only from the three tables), and the schema `audit_export` with the views `polaris_events`, `polaris_scan_reports` and `polaris_commit_reports` (realm `lakehouse`, catalog, namespace and table names resolved). Both logins may connect only over TLS ([Security](../security.md#5-transport-and-network)). A failure prints a warning and the start continues.
- **Who reads it**: product roles whose product file declares `platform_sources.polaris_audit: read` ([Data products](data-products.md#platform-sources)) get `USAGE` on the StarRocks catalog `polaris_audit` and `SELECT` on its `audit_export` views ([StarRocks](starrocks.md#audit-catalogs)).
- **Upgrading Polaris**: the views depend on Polaris's tables, so a schema migration fails while they exist. Before the upgrade, drop them: `docker compose -f compose.core.yml exec polaris-db psql -U polaris -d polaris -c 'DROP SCHEMA audit_export CASCADE'`; after it, `./scripts/lakehouse.sh start` re-creates them (a view that no longer matches the tables fails with a warning). Refresh `POLARIS_EVENT_TYPES` in `infra/polaris/polaris_audit_events.py` from the new image: event types not listed are not recorded.
