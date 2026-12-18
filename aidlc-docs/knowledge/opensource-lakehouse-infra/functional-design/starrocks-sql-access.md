# Functional Design — StarRocks SQL Access

This is the current functional design of the StarRocks component. For architecture, see [`../application-design.md`](../application-design.md); for the product access model, see [`lakehouse-product-access.md`](lakehouse-product-access.md). History is in the [StarRocks Integration](../../../archive/20261109-starrocks-integration/intent-summary.md) [Data Product and User Scripts](../../../archive/20261109-data-product-and-user-scripts/intent-summary.md), [StarRocks LDAP Login](../../../archive/20261109-starrocks-ldap-login/intent-summary.md), and [StarRocks Metadata Access](../../../archive/20261111-starrocks-metadata-access/intent-summary.md) intent archives.

## Responsibility
StarRocks 4.1.7 gives people and tools interactive SQL over every data product's Iceberg tables in Polaris, with access identical to each product's roles. It also hosts materialized views in internal databases. It owns no source data: tables live in Polaris and RustFS.

## Catalogs and databases
The three external catalogs are shared by all products. Each product's namespaces appear as databases in them, and each product has its own MV databases in `default_catalog`. For `default`:

| Environment | External catalog (Iceberg REST, Polaris warehouse) | Database (namespace) | Internal MV database (`default_catalog`) |
|---|---|---|---|
| prod | `lakehouse` | `default_lh` | `default_lh` |
| uat | `lakehouse_uat` | `default_lhuat` | `default_lhuat` |
| dev | `lakehouse_dev` | `default_lhdev` | `default_lhdev` |

Catalog properties:
- `type=iceberg`, `iceberg.catalog.type=rest`, and `iceberg.catalog.uri=http://polaris:8181/api/catalog`, with the warehouse set to the catalog name.
- `iceberg.catalog.security=oauth2`, with `oauth2.credential=srv-starrocks:<secret>`, `oauth2.server-uri` set to the Keycloak token endpoint at `keycloak:8080`, `oauth2.scope=openid`, and `oauth2.token-refresh-enabled=true`.
- `iceberg.catalog.vended-credentials-enabled=true`.
- `aws.s3.endpoint=http://rustfs:9000`, path-style access, and region `us-east-1`. No storage keys.

## Access model (mirrors Polaris)
- **Roles**: each product group maps to the role with underscores (`role-sales-owner` → `role_sales_owner`). Its levels come from the product file's `access` (catalog databases) and `materialized_views` (MV databases), on that product's databases only.
- **Default matrix** (`data-products/default.yaml`, also the template):

  | Role | prod | uat | dev | MV databases (prod / uat / dev) |
  |---|---|---|---|---|
  | `role_default_owner` | manage | manage | manage | manage / manage / manage |
  | `role_default_developer` | read | read | write | read / read / author |
  | `role_default_analyst` | read | none | none | read / none / none |
  | `role_default_writer` | write | write | write | author / author / author |
  | `role_platform_admin` | manage (catalog-wide) | manage (catalog-wide) | manage (catalog-wide) | manage in every product |

- **Levels**, in catalog `c` for the product database `d`:
  - **every level but `none`** also gets `SELECT ON ALL TABLES IN DATABASE information_schema` in `c` (see "Catalog metadata" below)
  - **read**: `USAGE ON CATALOG c`, `SELECT ON ALL TABLES IN DATABASE d`
  - **write**: read, plus `INSERT ON ALL TABLES IN DATABASE d` and `CREATE TABLE ON DATABASE d`. No drop, delete, alter, or `CREATE DATABASE`.
  - **manage**: `USAGE ON CATALOG c`, `ALL ON DATABASE d`, `ALL ON ALL TABLES IN DATABASE d`
  - **platform admin**: `ALL` on the catalog, all databases, and all tables
- **MV levels**:
  - **MV read**: `SELECT ON ALL MATERIALIZED VIEWS IN DATABASE d`
  - **MV author**: MV read plus `CREATE MATERIALIZED VIEW ON DATABASE d`, and `ALTER`, `REFRESH`, and `DROP` on its materialized views
  - **MV manage**: `ALL` on the database and its materialized views
- **Built-ins**: platform admins also get `user_admin`, `db_admin`, and `cluster_admin`.
- **Visibility**: a user sees only the databases they have privileges on.
- **Catalog metadata** (since 2026-11-11): StarRocks 4.1.7 checks `SELECT` on an external catalog's `information_schema` tables, which SQL clients (DBeaver's MySQL driver) query to list tables and columns; without it, product users got error 5203 ("SELECT privilege(s) on TABLE tables") although `SHOW TABLES` and queries worked. Every product role with `USAGE` on a catalog therefore holds `SELECT ON ALL TABLES IN DATABASE information_schema` there (`METADATA_DATABASE` in the bootstrap). The rows are filtered by the user's own privileges: a role with only this grant sees no table of any product (probed, and verified in Build and Test), so the shared catalogs reveal nothing across products. Platform admins already hold `ALL` on the catalogs.
- **Polaris is the outer bound.** The shared catalog identity `srv-starrocks` is in every product's writer group, so drops through StarRocks are refused by Polaris, even for manage-level roles. Polaris's read set includes `NAMESPACE_READ_PROPERTIES`, because StarRocks loads namespace metadata when it opens a database.
- **2026-11-09 migration of `default`**: catalog-wide grants were replaced by database-scoped ones. Writers and owners lost `CREATE DATABASE` on the catalogs, and developers gained MV authoring in dev (CR-2).

## Role enforcement (`infra/starrocks/bootstrap-starrocks.py`)
- It creates missing managed roles and every product's MV databases, and grants every privilege of the product files again. `GRANT` is idempotent, and StarRocks reports `ALL` as individual privileges, so some grants are reissued on each run (27 for `default`).
- Additions run before revocations.
- **Database-scoped forms**: `ALL TABLES IN DATABASE d` is parsed and rendered alongside the existing forms.
- **Options**: `--product FILE` validates a file (the roles always follow every file). `--inventory` prints a product's MV-database object counts. `--remove [--purge-data]` drops a product's MV databases (`FORCE`; refused while they hold objects without purge) and roles, then converges the platform admin over the remaining products.
- It revokes, and reports by name, managed-role privileges the matrix does not cover. A privilege is covered when it is desired, or when `ALL` is desired on the same object.
- A grant form it cannot parse is reported for manual review and never revoked. Roles and users it does not manage are never changed.
- Catalogs: a missing catalog is created. An existing one is compared without its masked credential: equal means no change, and a difference stops the run with nothing changed, naming only the catalog. `--recreate-catalogs` drops and recreates all three, for secret rotation or repair, with no data loss.
- `--runtime-only` (core start):
  - **Root password**: kept if root logs in with the file password. Set from the file if root logs in with an empty one (a fresh FE). Otherwise it refuses.
  - **Backend**: registers `starrocks-be:9050` and waits until it is alive. In 4.1.7 the host is read from the `IP` column.

## Users (`infra/starrocks/reconcile-starrocks-users.py`)
- **Desired users**: every enabled Keycloak user in at least one group of any product file, except `service-account-*` users. Roles are the union of their groups' roles, plus the built-ins for platform admins.
- **Managed users and login methods**: people log in with LDAP (`IDENTIFIED WITH authentication_ldap_simple`); each product's writer user (`writer_user.username`) logs in with its Keycloak access token (`IDENTIFIED WITH authentication_jwt AS '{"jwks_url": "http://keycloak:8080/realms/lakehouse/protocol/openid-connect/certs", "principal_field": "preferred_username", "required_issuer": "http://keycloak.localhost:8080/realms/lakehouse"}'`; `STARROCKS_JWT_JWKS_URL`, `KEYCLOAK_ISSUER` override). A user on the wrong method is **switched in place** with `ALTER USER … IDENTIFIED WITH …`, which keeps its grants and the materialized views it owns. Both plugins count as managed for drops.
- **Apply order**: create, switch, grant, revoke, `SET DEFAULT ROLE ALL`, then drop managed users who left every product group. A native-password user with a desired name is a conflict: it is reported and left unchanged. `root` and built-in users are never managed.
- **Bind pattern**: after its safety checks, every run re-applies the LDAP bind pattern if the FE lost it (an FE restart resets this runtime setting). `--bind-pattern-only` does only that, with the root login and no Keycloak read or product validation; the scheduled cycle runs it first (since 2026-11-11), so logins recover even while the user sync is refused.
- **Safety**:
  - If Keycloak is unreadable or returns no product-group members, nothing changes and the exit code is non-zero.
  - If any managed role is missing, nothing changes. This happens when the scheduled run precedes the product bootstrap.
  - **Except** for products being removed: a product group missing from Keycloak counts as empty, and its roles are no longer required.
  - If a product file is invalid, nothing changes.
  - The scheduled image provides Python, pinned PyYAML and the MariaDB client; the product model, both reconcile scripts, `starrocks_common.py` and `run.sh` are mounted read-only from the repository (since 2026-11-11: a baked-in copy of an older model had refused every cycle with `unknown keys: repo`), and `data-products/` likewise.
- **When it runs**: in the product bootstrap; on demand with `lakehouse.sh reconcile-starrocks` (the `docker exec` transport); and on the scheduled `polaris-group-reconciler` cycle (network transport: the MariaDB client connects with `--ssl --ssl-verify-server-cert` and the StarRocks CA mounted at `/run/certs/starrocks-ca.crt`; skipped when StarRocks is disabled).
- **Agent logins (since 2026-12-08)**: every desired person except the product writers also gets `'<name>'@'<pattern>'` `IDENTIFIED WITH authentication_oauth2` (no `AS` clause), with the same roles and default roles, for the LibreChat data agent. `<pattern>` comes from `STARROCKS_AGENT_SUBNET` (environment, then `.env`, default `10.250.250.0/24` gives `10.250.250.%`); only /8, /16 and /24 without host bits are accepted, else the run refuses before any change. The same planner runs per host: users are read host-aware, the `'%'` users and the agent logins are planned separately, and users on any other host are ignored. A user on the agent host with another login method is a conflict, reported and left alone. `--dry-run` prints the agent statements.
- **BI users (since 2026-12-09)**: for each product and environment (`prod`, `uat`), `'srv-<product>-bi'@'<BI pattern>'` (prod) or `srv-<product>-bi-uat`, `IDENTIFIED WITH mysql_native_password`, created as `IDENTIFIED BY PASSWORD '<hash>'` so the SQL never carries the password, holding exactly the role `bi_<product>_<env>` (level `read` on that environment's namespace, a managed role like the product roles). `<BI pattern>` comes from `STARROCKS_BI_SUBNET` (default `10.250.251.0/24`, network `starrocks-bi`, which only Metabase joins), by the same subnet rule as the agent logins, and is refused when it overlaps the agent subnet. Users are created only with `--create-bi` (`start-metabase`), from `.runtime/credentials/starrocks-<product>-bi[-uat]-password`; passwords change only with `--rotate-bi <product>`. Every run keeps each BI user to its one role and drops the BI users of products or environments that are gone; a user on the BI host with another login method is reported and left unchanged. See `metabase-bi.md`.
- **MV authorship**: a dropped user's materialized views may stop refreshing; an owner or platform admin must re-create them.

## Login
- **Method**: people log in with their own username and LDAP password; product writers only with a Keycloak token (the materialized-view deploy; see `materialized-view-promotion.md`). People use the same password as for Keycloak. One StarRocks user has exactly one login method (probed), so the former token login was retired: the `starrocks` Keycloak client and `scripts/clients/starrocks-token.sh` are gone.
- **Agent login (OAuth2)**: the data agent's StarRocks MCP server connects from network `starrocks-agent` and signs each person in with the FE's OAuth2 flow: the FE returns a Keycloak link, the person signs in, Keycloak redirects to `http://127.0.0.1:${STARROCKS_HTTP_PORT}/api/oauth2`, and the FE maps the ID token's `preferred_username` to the user, checking issuer and audience (`starrocks-oauth2`). The settings are FE-wide `oauth2_*` entries that `fe-entrypoint.sh` adds to `fe.conf` when the client secret is mounted (they are read only at start, and a per-user `AS` clause would expose the secret in `SHOW AUTHENTICATION`). Password logins from other hosts still reach the LDAP user.
- **OpenMetadata users (since 2026-12-17)**: `'srv-openmetadata'@'<ingest pattern>'` with the role `openmetadata_reader` (catalog `USAGE` and `SELECT` on every table of each product's prod and uat namespaces and MV databases, re-granted by `bootstrap-starrocks.py` `role_grants` for `Model.table_readers`), and `'srv-openmetadata-lineage'@'<ingest pattern>'` with `openmetadata_lineage` (`SELECT` on the audit product's prod `lineage_table_latest` and `lineage_column_latest` only), and since 2026-12-18 `'srv-openmetadata-grants'@'<ingest pattern>'` with `openmetadata_grants` (`USAGE` on `default_catalog` and `SELECT` on `sys.grants_to_roles`, `sys.grants_to_users`, `sys.role_edges` only; enough to read every role's and user's grants on 4.1.7, while `SHOW GRANTS` would need `GRANT` on `SYSTEM`). Native passwords from `.runtime/credentials/starrocks-openmetadata[-lineage|-grants]-password`; `<ingest pattern>` from `OPENMETADATA_INGEST_SUBNET` (default `10.250.252.0/24`, network `openmetadata-ingest`), refused when it overlaps the agent or BI subnets (`openmetadata_host`). Created only with `--create-openmetadata` (`start-openmetadata`); every run keeps their roles and never drops them. See `openmetadata-catalog.md`.
- **BI login (native password)**: Metabase connects from network `starrocks-bi` over TLS, verifying the StarRocks CA, as the connection's BI user. Each statement starts with Metabase's comment (`-- Metabase:: userID: <n> ...`), which the audit log keeps.
- **TLS**: the FE serves the SQL port with a certificate from a local CA (SAN `starrocks-fe`, `localhost`, `127.0.0.1`), made by `scripts/setup/prepare-starrocks-certificates.py`. `ssl_force_secure_transport = true` refuses every plain-text connection, root included. This matters because the client sends the password in clear text inside the TLS session (`mysql_clear_password`).
- **Password check**: the FE binds to LDAP over LDAPS (`ldap:636`, `ssl_conn_allow_insecure = false`, trust store `/run/certs/ldap-ca.crt`) as `uid=${USER},ou=people,dc=lakehouse,dc=local`, so StarRocks holds no LDAP credential.
  - **Where the pattern is set**: it is a runtime setting. `fe.conf` would expand `${USER}` as an environment variable ("no such env variable: USER") and the FE would refuse to start, so `bootstrap-starrocks.py --runtime-only` sets it at every start and the user sync re-applies it.
- **Command line**: `scripts/clients/starrocks-login.sh [--password-file FILE] <user>` uses a `mysql:9.7.2` container with `--enable-cleartext-plugin` and `--ssl-mode=VERIFY_IDENTITY` against the StarRocks CA. Service users use their password file under `.runtime/credentials/`.
- **JDBC, DBeaver, and BI tools**: username and password with `sslMode=REQUIRED`, or `VERIFY_IDENTITY` with a truststore of the StarRocks CA. Connector/J 9.3.0 was verified with both; `DISABLED` is refused.
- **Browsing in SQL clients**: leave the connection's default database empty (the session starts in `default_catalog`, whose `default_lh`, `default_lhuat` and `default_lhdev` are the materialized-view databases, not the Iceberg namespaces; DBeaver may draw them under whichever node is open). Iceberg tables are browsed in the catalogs or named `catalog.database.table`. Users reconnect after a grant change, because roles are read at login.
- **Secret handling**: the password is read without echo or from a file, and reaches the client container only through `MYSQL_PWD` (copied by `docker run -e`). Nothing secret is printed or put in arguments. Host-side SQL passes the root password through `MYSQL_PWD`, copied by `docker exec -e`, never as an argument.

## Audit capture (`infra/starrocks/audit_capture.py`)

Current since 2026-11-26 ([StarRocks Audit Capture intent archive](../../../archive/20261125-starrocks-audit-capture/intent-summary.md)).
- **Staging table** `starrocks_audit_db__.starrocks_audit_tbl__`: `DUPLICATE KEY (queryId, timestamp, queryType)`, `PARTITION BY date_trunc('day', timestamp)`, `partition_live_number` 7, replication 1; columns of the 4.1 AuditLoader DDL plus `ScanStats JSON NULL`. Created if missing; an existing table is compared by column name and normalized type (extras allowed, missing or retyped columns reported), never altered.
- **Loader** `srv-auditloader`: native password (32 URL-safe characters, `.runtime/credentials/srv-auditloader-password`, 0600, generated once); every run sets it (`CREATE` or `ALTER USER ... IDENTIFIED BY`) and grants `INSERT ON TABLE` the staging table only; a same-named LDAP or JWT user is a reported conflict. The user reconciler manages only LDAP and JWT users, so it leaves the loader alone. Rotation: delete the file and rerun.
- **Plugin**: the vendored package must match `auditloader.lock`'s SHA-256; `plugin.conf` keeps every shipped key and sets `frontend_host_port=127.0.0.1:8030` (the FE's own HTTP port inside its container), `database`, `table`, `user`, `password`, `secret_key=` (AuditLoader's encryption is unused: its key would sit next to the password); the built package (deterministic zip) goes to `.runtime/starrocks-audit/` (0700, file 0600), mounted read-only at `/opt/lakehouse/starrocks-audit/`. Install decision: missing → install; not `INSTALLED` or a different digest from `installed.sha256` → uninstall and install; else keep. A failed install records no digest.
- **Grants for readers**: `platform_sources.starrocks_audit: read` gives the product role `SELECT ON TABLE starrocks_audit_db__.starrocks_audit_tbl__` in `default_catalog` (grant object `TABLE <db>.<table>`, rendered with quoted parts, parsed from `SHOW GRANTS`); undeclared, it is revoked.
- **Order and failure**: after the root password, BE and LDAP login, before the role grants; a failure prints `ERROR: StarRocks audit capture not set up: ...` and the bootstrap continues; nothing is installed from an unverified package. `audit_capture.py --status` (used by `lakehouse.sh status`) prints the plugin state and the newest row's age.
- **Masking**: StarRocks itself masks `IDENTIFIED BY` values in its audit log (`'***'`), so the loader's password never reaches the table (verified 2026-11-26).

## Audit catalogs (`infra/starrocks/audit_catalogs.py`)

Current since 2026-11-30 ([Polaris Audit Capture intent archive](../../../archive/20261126-polaris-audit-capture/intent-summary.md); generalized by the [Airflow Audit Exposure intent](../../../archive/20261130-airflow-audit-exposure/intent-summary.md)). One `CatalogSpec` per catalog (`POLARIS`, `AIRFLOW`); the bootstrap ensures each in turn, and one's failure never stops the other. `airflow_audit` is the same with user `airflow_audit_reader`, `jdbc_uri=jdbc:postgresql://airflow-postgres:5432/airflow?sslmode=verify-full&sslrootcert=/run/certs/airflow-db-ca.crt`, network `airflow-audit`, state `.runtime/state/airflow-audit-catalog.sha256`, grants from `platform_sources.airflow_audit`, and is created whether or not Airflow runs. The `polaris_audit` details:
- **Catalog** `polaris_audit` (`type=jdbc`): user `polaris_audit_reader`, `jdbc_uri=jdbc:postgresql://polaris-db:5432/polaris?sslmode=verify-full&sslrootcert=/run/certs/polaris-db-ca.crt`, `driver_url=file:///opt/lakehouse/drivers/postgresql-42.7.14.jar`, `driver_class=org.postgresql.Driver`. The driver directory and the `polaris-db` CA are mounted read-only at the same paths in the FE and the BE (the BE runs the scans); both reach `polaris-db` on the internal network `polaris-audit`.
- **Lifecycle**: the jar's SHA-256 must equal `drivers/postgresql.lock` before any change; the catalog is created when missing and recreated when a non-secret property or the fingerprint `sha256(catalog, password, driver hash)` in `.runtime/state/polaris-audit-catalog.sha256` changes (`SHOW CREATE CATALOG` omits the password). Runs in runtime and full bootstraps after the audit capture; a failure prints `ERROR: StarRocks catalog polaris_audit not set up: …` and the bootstrap continues. After a create or recreate in a runtime run, the role grants are applied right away when the product files load.
- **Grants**: `platform_sources.polaris_audit: read` gives the product role `USAGE ON CATALOG polaris_audit` and `SELECT ON ALL TABLES IN DATABASE audit_export` (a JDBC catalog needs both); grants on a missing catalog are skipped with a warning. Polaris's own schema stays unreadable (the login has no grant there).
- **Status**: `audit_catalogs.py --status` prints one line per catalog; grants on each missing catalog are skipped with a warning, the other's kept.

## Opt-out and failure behavior
- **`STARROCKS_ENABLED=false`** (environment or `.env`; case-insensitive): start, status, and stop leave out the StarRocks file. Both scripts print a notice and exit 0. The scheduled cycle skips StarRocks.
- **Enabled but unreachable**: the product bootstrap and on-demand reconcile fail with exit 1. The scheduled cycle logs the failure and retries.
- **LDAP unavailable**: new password logins fail (LDAP bind); open sessions continue.
- **Keycloak unavailable**: SQL logins keep working (they depend on LDAP only), but catalog token renewal to Polaris fails until Keycloak returns.
- **FE restarted outside `lakehouse.sh start`**: password logins fail ("empty password is not allowed for simple authentication") until the next scheduled cycle's bind-pattern step (at most one interval, 300 s by default), or `reconcile-starrocks-users.py --bind-pattern-only` on the host at once.

## Testable properties (Hypothesis; partial PBT mode)
- P1: catalog properties round-trip through render and parse.
- P2: JWT users are switched in place, never recreated or dropped while desired.
- P3: grants equal the matrix for each role and environment.
- P4: applying a grant plan covers the matrix and leaves unmanaged roles alone.
- P5: desired users follow groups and exclude service accounts.
- P6: applying a user plan leaves every desired user with its login method (token for writers, LDAP for people) and exactly its roles; native-password users are never changed (P2b re-plans to no switch).
- P7: the catalog plan ignores the credential.
- P8 (advisory): planning against the desired state is empty.
- P9: a role holds the `information_schema` metadata grant on a catalog exactly when it holds `USAGE` there, only as `SELECT`, never on the database itself.

The tests are in `tests/starrocks/`.

## Known limits and follow-ups
- **Writers have no password login** (one login method per user, probe P1 of mv-promotion): use an owner account to inspect deployed views.
- **Verified 2026-11-11 (MV promotion)**: the reconciler switched `srv-default-writer` to token login in place; the deploy logged in as it with a broker token over TLS.
- **Verified 2026-11-11 (metadata access)**: 10 metadata grants applied for `default`, then converged; a developer lists tables in all three catalogs, an analyst in prod only (uat and dev refused); a role with only the metadata grant sees nothing of `default`; the user confirmed DBeaver.
- **Resolved 2026-11-11**: a password login stayed broken after an FE restart because the scheduled reconciler refused every cycle (stale baked-in product model). The reconciler now runs mounted current code, restores the bind pattern first, and its container healthcheck reports unhealthy when no cycle fully succeeded within two intervals plus a minute (`lakehouse.sh status` shows `reconciler`).
- A new product becomes readable through StarRocks within about five minutes. The catalogs cache the `srv-starrocks` token, and its new writer-group role arrives at the next token renewal (Keycloak access tokens last 300 s).
- Owner and platform-admin cannot drop Iceberg tables through StarRocks (accepted).
- Reporting tools such as Power BI can now connect with a username and password over TLS (ODBC or JDBC). The user confirmed DBeaver and BI-tool logins on 2026-11-09.
- Probe data files from Build and Test (`sr_bt_*`) were left in the buckets because Polaris refuses purge; they were deleted directly from RustFS on 2026-11-09.
- **Pre-existing (seen 2026-11-26)**: the bootstrap re-applies many existing grants on every run (also before audit capture); the table grants are recognised as current.
