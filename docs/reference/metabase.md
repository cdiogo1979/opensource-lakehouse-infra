# Metabase BI

Reference: dashboards and questions on the data products' StarRocks tables, with the products' semantic models as metrics and field descriptions. Back to the [README](../../README.md).

The module is Metabase OSS 0.65.6 with the community StarRocks driver, its own Postgres database, and a sync service:

| Service | What it does | Reaches |
|---|---|---|
| `metabase` | The BI application, on `127.0.0.1` only (network `metabase-web` carries the published port; it has no outbound NAT, so Metabase can't reach the internet). No sample database or example content. People sign in with their LDAP username (or email) and password. | StarRocks (from the BI subnet, TLS verified), LDAP (LDAPS) |
| `metabase-db` | Metabase's own data: users, questions, dashboards, collections, settings. | Nothing (internal network) |
| `metabase-sync` | Every 15 minutes: Metabase groups and permissions from the product files and Keycloak, and the products' semantic models as table and field metadata and metric cards. | Metabase, Keycloak (read users and groups), the product repositories on GitHub (read only) |

It is a separate module: `start` never starts it, and it uses about 2.2 GiB of limits while running (Metabase 1800m).

## Start, use, stop

1. **Start it** on a running platform with StarRocks enabled:

   ```sh
   ./scripts/lakehouse.sh start-metabase    # builds the images the first time; about 3 minutes
   ./scripts/lakehouse.sh metabase-status   # services and the last sync cycle
   ```

   `start-metabase` creates the module's secrets, the Keycloak client `metabase-sync`, the StarRocks BI roles and users, then starts Metabase, sets it up (`infra/metabase/bootstrap-metabase.py`), and runs the first sync cycle in the foreground. The first start after an upgrade recreates LDAP, Keycloak and the StarRocks FE once, so that they join the module's networks (and LDAP gets the `cn=metabase` entry). Sign-ins and StarRocks queries pause for about a minute while this happens.

2. **Use it.** Open <http://127.0.0.1:3000> and sign in with your usual username (or email) and password.
   - **Connections**: one per product and environment, `<product> (prod)` and `<product> (uat)`. You can query the ones your role reads ([access levels](data-products.md#access-levels)); analysts get prod only by default.
   - **Metrics**: each product's metrics (revenue, orders, failed runs, ...) are in the collection `<product>` / `<env> metrics`. Start a question from a metric, then break it out by any column, including columns of joined tables (the foreign keys come from the models).
   - **Your work**: save questions and dashboards in your personal collection, or in the product's collection (owners and developers may write there).

3. **Stop it** when you don't need it:

   ```sh
   ./scripts/lakehouse.sh stop-metabase     # its database and model copies are kept
   ```

   `./scripts/lakehouse.sh stop` stops it too, before StarRocks, Keycloak and LDAP.

To run a sync cycle now (after merging a model change, for example): `./scripts/lakehouse.sh metabase-status --sync-now`. It waits for a running cycle to finish first. A person who signs in for the first time gets their groups at the next cycle.

## How access works

- **Sign-in**: LDAP (`ldaps://ldap:636`). Metabase finds you with the service entry `cn=metabase,ou=services`, which may read only the lookup attributes of `ou=people` (uid, mail, names), then checks your password by binding as you. Your Metabase account is created at your first sign-in.
- **Groups** come from the product files, not from Metabase's admin screens: `<product>-<role>` for each role (owner, developer, analyst) that reads at least one environment. The sync sets each person's memberships from their Keycloak groups, matched by email, every cycle. Writers are service identities and get no group. Groups you create by hand are left alone.
- **What a group may query**: `query-builder-and-native` on the connections its role reads, nothing on the others. "All Users" may query no managed connection (Metabase's default would let everyone query a new connection).
- **Collections**: the product collection is writable by the product's groups; each `<env> metrics` collection is readable by the groups that may query that connection; "All Users" has no access to them or to the root collection "Our analytics". In Metabase OSS, a group that can't query a connection can still open questions saved in a collection it can see, so the collections are what keep one product's saved results from another's.
- **Admins**: members of `role-platform-admin` are Metabase admins (for accounts created by LDAP sign-in). The break-glass admin `metabase-admin@lakehouse.local` (password in `.runtime/credentials/metabase-admin-password`) is for setup and recovery only.
- **The database login**: Metabase never queries as you. Each connection uses a service user, `'srv-<product>-bi'@'10.250.251.%'` (prod) or `srv-<product>-bi-uat` (uat), with one role, `bi_<product>_<env>`: read on that environment's namespace and nothing else. These users exist only on network `starrocks-bi` (subnet `STARROCKS_BI_SUBNET`, default `10.250.251.0/24`), which only Metabase joins. Every statement starts with `-- Metabase:: userID: <n> ...`, which the StarRocks audit log keeps, so a query can be traced to the Metabase user.

## The semantic models

The sync reads each product's `semantic_models/` from its uat and prod branches (the same copies and environment rewrite as the [LibreChat data agent](librechat-agent.md#the-semantic-models)) and applies them to the matching connection:

| Model | Metabase |
|---|---|
| Dataset `description` | Table description |
| Field `display_name`, `description` (bare column fields) | Column display name and description |
| Single-column `primary_key` | Entity key |
| Single-column `ManyToOne` or `OneToOne` relationship | Foreign key, so questions can use the joined table's columns |
| Field group label `Details` | Shown on the record detail view only |
| Metric (`SUM`, `AVG`, `MIN`, `MAX`, `COUNT`, `COUNT(DISTINCT ...)`, `CASE WHEN ... THEN ... END` inside them, arithmetic between aggregates, `NULLIF(m, 0)` as a divisor) | A metric card in `<product>` / `<env> metrics` |

- **Skipped, with the reason** (see `metabase-status`): computed fields, composite keys and relationships, metrics with other functions (for example `YEAR()`), `ELSE`, or columns not in the dataset, datasets whose source isn't in the connection, and a table described by two models (the first by file path wins).
- **Removals**: a metric removed from the model is archived in Metabase. While any model file on that branch is invalid, or the copy can't be refreshed, nothing is archived.
- **No Metabase Models**: the sync sets the tables' own metadata and creates metric cards, but no Models (cards of type model), so Browse → Models stays empty. Models per dataset, and joined Models for composite relationships, are a [follow-up](../future-work.md#platform-improvements-already-identified).
- **Changes you make by hand** to synced descriptions and metric cards are overwritten when the model changes; questions and dashboards built on them stay.

## Configuration

| What | Where |
|---|---|
| Port, subnet, sync interval | `.env`: `METABASE_HOST_PORT` (3000), `STARROCKS_BI_SUBNET` (a /8, /16 or /24 not overlapping `STARROCKS_AGENT_SUBNET`), `METABASE_SYNC_SECONDS` (900, minimum 60) |
| Memory | `METABASE_MEMORY_LIMIT` 1800m, `METABASE_JAVA_HEAP` 768m, `METABASE_DB_MEMORY_LIMIT` 256m, `METABASE_SYNC_MEMORY_LIMIT` 192m |
| Secrets | `.runtime/credentials/` (0600): `metabase-encryption-key`, `metabase-db-password`, `metabase-admin-password`, `metabase-sync-client-secret`, `metabase-api-key` (the sync's admin API key, made by the bootstrap), `starrocks-<product>-bi[-uat]-password`, and `ldap-metabase-password` (core). The encryption key reaches Metabase only through `.runtime/container-mounts/metabase.env` (0600). Never printed |
| Images | `local/lakehouse-metabase:v0.65.6` (upstream, pinned, plus the vendored driver `infra/metabase/plugins/starrocks.metabase-driver-v1.2.0.jar`, checked against `SHA256SUMS`, and a truststore of the platform's StarRocks and LDAP CAs), `local/lakehouse-metabase-sync:1.0.0`, `postgres:17.11-alpine3.24` |

**Rotating a BI password**: replace `.runtime/credentials/starrocks-<product>-bi[-uat]-password`, then run `python3 infra/starrocks/reconcile-starrocks-users.py --rotate-bi <product>` and `python3 infra/metabase/bootstrap-metabase.py --rotate-bi`.

**Data**: Metabase's data is in volume `metabase-db-data`, the model copies and the sync state in `metabase-models-cache`. `./scripts/lakehouse.sh reset` deletes the module's volumes and networks with the rest.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `start-metabase` says `ldap`, `keycloak` or `starrocks-fe` is not healthy | Start the platform first: `./scripts/lakehouse.sh start`. |
| Sign-in fails for everyone | LDAP settings or the `cn=metabase` bind: run `python3 infra/metabase/bootstrap-metabase.py --force-ldap`, and check `docker logs lakehouse-local-metabase-1`. |
| You see no connection, or can't query one | Memberships are set by the sync: wait for the next cycle or run `metabase-status --sync-now`. Your role may not read that environment (analysts: prod only). |
| A connection fails to sync with an authentication error | The BI user is missing: run `./scripts/lakehouse.sh start-metabase` again (it creates them), or `reconcile-starrocks-users.py --create-bi`. |
| A metric or field isn't in Metabase | `./scripts/lakehouse.sh metabase-status` lists skips with the reason (for example an unsupported function in the metric). |
| `metabase-status` shows "connection missing" | Run `./scripts/lakehouse.sh start-metabase` again after adding a product; the bootstrap creates its connections. |
| Tests | `scripts/verify/metabase-sync-tests.sh` runs the sync's tests in its image; `tests/metabase/` and `tests/metabase_sync/` hold the module's contracts and the sync's tests. |
