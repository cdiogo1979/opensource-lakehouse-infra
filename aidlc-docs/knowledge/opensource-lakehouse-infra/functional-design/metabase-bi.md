# Functional Design — Metabase BI

Since 2026-12-09 (intent 20261209-metabase-bi, which superseded 20261130-metabase-semantic-model). Reference for users: `docs/reference/metabase.md`. The rules below were checked against a live Metabase 0.65.6 with the community StarRocks driver 1.2.0 before the code was written; the trial notes are in the intent's archive.

## Responsibility
BI on the data products' StarRocks tables: Metabase OSS reads each product's environments through one read-only service user per product and environment, and a sync service keeps Metabase's groups, permissions, collections, table and field metadata and metric cards matching the product files, Keycloak groups and the products' semantic models. It is an optional Compose module (`compose.metabase.yml`, profile `metabase`), started and stopped on demand with `lakehouse.sh start-metabase | metabase-status [--sync-now] | stop-metabase`; `stop` stops it before StarRocks, Keycloak and LDAP. It needs StarRocks.

## Components
| Service | Image | Networks | Memory |
|---|---|---|---|
| `metabase` | `local/lakehouse-metabase:v0.65.6` (upstream digest, `apk upgrade`, the vendored driver `infra/metabase/plugins/starrocks.metabase-driver-v1.2.0.jar` checked against `SHA256SUMS`, and `lakehouse-entrypoint.sh`, which adds the StarRocks and LDAP CAs to a copy of the JVM truststore) | metabase, starrocks-bi, metabase-identity, metabase-web; port `127.0.0.1:${METABASE_HOST_PORT:-3000}` | 1800m (heap 768m) |
| `metabase-db` | `postgres:17.11-alpine3.24` (digest) | metabase (internal) | 256m |
| `metabase-sync` | `local/lakehouse-metabase-sync:1.0.0` (`infra/metabase/sync/`, with `semantic_models_mcp` installed from `infra/semantic-models-mcp/`) | metabase, metabase-identity, metabase-egress | 192m |

- **Networks**: `metabase` and `metabase-identity` (LDAP and Keycloak join it) and `starrocks-bi` (`STARROCKS_BI_SUBNET`, the FE joins it) are internal; `metabase-egress` lets the sync reach GitHub. `metabase-web` carries only Metabase's published port, with outbound NAT off: Docker publishes no port of a container on internal networks only.
- **Volumes**: `metabase-db-data`; `metabase-models-cache` (model copies and `state.json`).
- **Setup**: `scripts/setup/prepare-metabase.py` (secrets, `metabase.env`), `infra/metabase/bootstrap-metabase.py` (BR-11), `reconcile-starrocks-users.py --create-bi` (BR-10), Keycloak client `metabase-sync` (`bootstrap-realm.py --metabase-sync-secret-file`), LDAP entry `cn=metabase,ou=services` (`ldap-entrypoint.sh`, password from `prepare-runtime.py`).

## 1. Domain entities

| Entity | Fields | Source |
|---|---|---|
| `Product` | name, namespace (`<ns>`), environments, access levels per role and environment (`none`, `read`, `write`, `manage`), repo (uat and prod branches) | `data_products.py` |
| `Environment` | `prod` (catalog `lakehouse`, database `<ns>`) or `uat` (catalog `lakehouse_uat`, database `<ns>uat`) | product file |
| `Connection` | product, environment, Metabase database ID, name `<product> (<env>)`, BI user | bootstrap |
| `BiUser` | `srv-<product>-bi` (prod) or `srv-<product>-bi-uat`, host `<bi subnet pattern>`, role `bi_<product>_<env>`, password file | C3 |
| `ManagedGroup` | name `<product>-<role>`, set of connections it may query | `access.derive()` |
| `Member` | Metabase user ID, email, Keycloak groups | Metabase and Keycloak |
| `ModelSet` | per product and environment: validated Ossie models after the environment rewrite, plus the errors of invalid files | `semantic_models_mcp` |
| `DesiredTable` | connection, table name, description | `mapping` |
| `DesiredField` | connection, table, column, display name, description, semantic type (`type/PK`, `type/FK` or unset), FK target (table, column), visibility (`normal` or `details-only`) | `mapping` |
| `DesiredMetric` | connection, key `<model>.<dataset>.<metric>`, name (display name), description, table, aggregation (MBQL) | `mapping` and `metric_compiler` |
| `Skip` | object key, reason | all stages |
| `SyncState` | metric key → card ID, managed collection IDs, last cycle (time, counts, skips, errors) | volume `metabase-models-cache` (`state.json`) |

## 2. Business rules

### BR-1 Access derivation (`access.derive`, pure)
1. For each product, role other than `writer`, and environment: if the access level is `read`, `write` or `manage`, then group `<product>-<role>` may query `<product> (<env>)`; otherwise it may not. Writers are service identities and never get a group.
2. A group is managed only if it may query at least one connection.
3. `role-platform-admin` members are Metabase admins (`is_superuser`); it is not a managed data group.
4. **Invariant**: a group's connections ⊆ the environments its role reads in the product file. No other input widens it. *(PBT-03)*
5. With today's files:
   - `default-owner` and `default-developer`: prod and uat;
   - `default-analyst`: prod;
   - `audit-owner` and `audit-developer`: prod and uat;
   - no group for `default-writer` or `audit-writer` (writers don't sign in to Metabase);
   - no group for `audit-analyst` (BR-1.2).

### BR-2 Metabase permissions
1. **Data**: for each managed group and connection, `create-queries` is `query-builder-and-native` if BR-1 allows it, and `no` otherwise. "All Users" gets `create-queries: no` on every managed connection. `view-data` stays `unrestricted` for everyone: `blocked` is a paid feature (402), so the closed collections (BR-2.2) are what keep saved results from other groups.
2. **Collections**: OSS can't block viewing data, so saved questions are the remaining path.
   - The root collection "Our analytics" gets no access for "All Users".
   - Each product gets a collection `<product>`: curate for its managed groups, none for others.
   - Each connection gets a managed sub-collection `<product>/<env> metrics`: view only for the groups that may query that connection.
   - Personal collections are Metabase's default (private).
3. **Admins**: the platform API key's group and `role-platform-admin` members are admins. The break-glass admin stays an admin.
4. **Managed scope**: the sync changes only managed groups, "All Users" on managed connections and collections, and the managed collections. Other groups and collections are left alone.

### BR-3 Membership (`membership.plan`, pure over inputs)
1. A Metabase user is matched to a Keycloak user by email, case-insensitive. Users without a match (for example the break-glass admin) are left alone, except that they never gain managed groups.
2. Desired managed groups are the derived groups (BR-1) of the user's Keycloak groups.
3. Add missing memberships and remove memberships of managed groups that aren't desired. Memberships of unmanaged groups are never changed.
4. `is_superuser` is set from `role-platform-admin`, for users created by LDAP sign-in only.
5. A new LDAP sign-in keeps memberships set through the API (group sync off).

### BR-4 Model selection
1. The uat connection takes the product's models from its uat branch, and prod from its prod branch, through `ModelStore` and `load_models`. The same validation as the agent applies; invalid files become `Skip`s.
2. The environment rewrite (`catalog.environment_mapping`) is applied before mapping. A dataset `source` must then be `<catalog>.<database>.<table>` of that connection; otherwise it becomes a `Skip` ("source outside the connection").
3. Two models naming the same dataset table: the first by file path wins, and the others are skipped with the reason.

### BR-5 Field mapping (`mapping`, pure)
1. **Table**: description = the dataset `description` (whitespace normalised). Display name is not set.
2. **Field**: the column is the field's `expression.sql` when it is a bare column name. Otherwise (a computed field) it becomes a `Skip`, because Metabase metadata attaches only to real columns.
3. Display name = `display_name`, description = `description`.
4. Semantic type:
   - `type/PK` for single-column primary keys;
   - `type/FK` for the `from` column of a single-column `ManyToOne` or `OneToOne` relationship, with the target being the `to` dataset's column;
   - otherwise unset, so Metabase's own inference stays.

   Composite primary keys get no `type/PK`.
5. Visibility: `details-only` if `extended_metadata.group_labels` contains `Details`, else `normal`.
6. Composite relationships (for example `task_attempt_run`) become a `Skip` ("composite relationship: not expressible in Metabase").
7. FK targets are applied (`fk_target_field_id`); implicit joins work through them in the API. Whether the query builder UI offers the joined columns, given the driver declares no `foreign-keys` feature, was not checked live.

### BR-6 Metric compilation (`metric_compiler`, pure)
1. Input: an Ossie metric's `expression.sql` (StarRocks SQL) and its dataset's columns. Output: an MBQL aggregation expression, or a `Skip` with the unsupported construct named.
2. Grammar (case-insensitive keywords):

   ```text
   metric   := aggterm (('+'|'-'|'*'|'/') aggterm)*        -- arithmetic between aggregates
   aggterm  := agg | number | '(' metric ')' | 'NULLIF' '(' metric ',' '0' ')'
   agg      := 'COUNT' '(' '*' ')'
             | ('SUM'|'AVG'|'MIN'|'MAX') '(' value ')'
             | 'COUNT' '(' ['DISTINCT'] value ')'
   value    := casewhen | expr
   casewhen := 'CASE' 'WHEN' cond 'THEN' expr 'END'          -- no ELSE
   expr     := term (('+'|'-'|'*'|'/') term)*
   term     := column | number | string | '(' expr ')' | 'CONCAT' '(' expr (',' expr)* ')'
             | 'COALESCE' '(' expr (',' expr)* ')'
   cond     := disj; disj := conj ('OR' conj)*; conj := neg ('AND' neg)*
   neg      := 'NOT' neg | atom
   atom     := column                                          -- boolean column
             | expr ('='|'!='|'<>'|'<'|'<='|'>'|'>=') expr
             | expr 'IN' '(' literal (',' literal)* ')'
             | expr 'IS' ['NOT'] 'NULL' | '(' cond ')'
   ```
3. Translation:

   | SQL | MBQL |
   |---|---|
   | `COUNT(*)` | `["count"]` |
   | `SUM(e)`, `AVG(e)`, `MIN(e)`, `MAX(e)` | `["sum", E]`, `["avg", E]`, `["min", E]`, `["max", E]` |
   | `COUNT(e)` | `["count-where", ["not-null", E]]` |
   | `COUNT(DISTINCT e)` | `["distinct", E]` |
   | `COUNT(CASE WHEN c THEN 1 END)` | `["count-where", C]` |
   | `SUM(CASE WHEN c THEN e END)` | `["sum-where", E, C]` |
   | `COUNT(DISTINCT CASE WHEN c THEN e END)` | `["distinct-where", E, C]` |
   | `AVG`, `MIN`, `MAX` of `CASE WHEN c THEN e END` | `["avg", ["case", [[C, E]]]]` (likewise) |
   | arithmetic between aggregates | `["/", A, B]` etc. |
   | `NULLIF(m, 0)` as a divisor | `m`: Metabase returns null for a zero divisor, the same result |
   | `x IN (a, b)` | `["=", X, a, b]` |
   | `x IS NULL`, `x IS NOT NULL` | `["is-null", X]`, `["not-null", X]` |
   | boolean column `b` as a condition | `["=", B, true]` |
   | `CONCAT`, `COALESCE` | `["concat", ...]`, `["coalesce", ...]` |
   | column `c` | `["field", <field id of c in the dataset's table>, null]` |
4. Anything else (functions, subqueries, `ELSE`, columns not in the dataset, `NULLIF` other than as a divisor) becomes a `Skip`. With today's models, every tpch and audit metric parses. The tests list them as fixtures, and a regression is caught in CI.
5. The parser never evaluates or executes SQL. It only tokenises and builds a tree. Identifiers must match `[A-Za-z_][A-Za-z0-9_]*`, and strings are single-quoted with `''` escapes.
6. **Round trip** *(PBT-02)*: `render(compile(parse(s)))` re-renders an equivalent normalised SQL. For any metric generated from the grammar, `parse(render(tree)) == tree`.

### BR-7 Metric objects
1. One Metabase metric card per `DesiredMetric`:
   - type `metric`, in the connection's managed collection;
   - dataset query: source table = the dataset's table, aggregation = the compiled expression;
   - name = `display_name`, description = `description`.

   Card type `metric` works in OSS with legacy MBQL; every BR-6 pattern ran and matched its SQL.
2. Identity: `SyncState` maps the metric key to the card ID and a fingerprint of the card body last sent; a card is updated when the fingerprint changes (Metabase may normalise the stored query, so its own copy isn't compared). A card that has disappeared is recreated. A card the state doesn't know is never touched.
3. A metric removed from the model has its card archived. If any model file of the connection's branch fails validation, or the copy couldn't be refreshed, no card of that connection is archived until it is valid again, so a broken commit doesn't wipe dashboards.
4. **No Metabase Models**: the sync creates no cards of type `model`, so Browse → Models is empty; the datasets reach Metabase only as table and field metadata (BR-5). Follow-up (`docs/future-work.md`, decided 2026-12-09): one Model per dataset in the connection's managed collection, plus joined (native SQL) Models for the composite relationships skipped today. Metrics stay on the source tables, so they don't depend on cards someone can edit in the UI.

### BR-8 Sync planning and apply (`planner`, pure; `apply`)
1. For each connection: desired (tables, fields, metrics, groups, permissions, memberships) against current (read from the API) gives actions, each tagged `create`, `update`, `archive` or `skip(reason)`.
2. An object counts as managed in these cases:
   - fields: in the model;
   - metrics: known to `SyncState`;
   - groups: derived names;
   - collections: those created by the sync and recorded in `SyncState`; when the state is lost, a collection with the same name and parent is adopted rather than duplicated.

   Unmanaged objects never produce actions. *(PBT-03 invariant)*
3. **Idempotence**: applying the planned actions to the current state and planning again gives no actions. *(PBT-04, advisory)* Metabase leaves defaults out of its permission graphs (a missing `create-queries` is `no`, a missing collection entry is `none`), so the plans read a missing entry as the default, and the tests' fakes store graphs the same way (found in Build and Test).
4. **Order**:
   1. groups;
   2. collections and permissions;
   3. memberships;
   4. schema re-sync and wait (bounded, 120 s);
   5. table metadata;
   6. field metadata, with FK targets last;
   7. metrics.
5. **Failure isolation**: a failed action is recorded with its error and the cycle continues with independent actions. A failed connection doesn't stop the others. Network errors to Metabase end the cycle early, recorded as such.
6. The `SyncState` write is atomic (temp file and rename).

### BR-9 Cycle and status
1. The first cycle starts when the container starts. Later cycles run every `METABASE_SYNC_SECONDS` (default 900, minimum 60). `python -m metabase_sync --once` runs one cycle (used by `start-metabase` and by `metabase-status --sync-now`).
2. The status, `state.json` → `last_cycle`, records:
   - the start and end times and the result (`ok`, `partial`, `failed`);
   - per connection, the counts of created, updated, archived and skipped objects;
   - the skips with their reasons (at most 200, then a count);
   - the errors.
3. **One cycle at a time**: every cycle holds an exclusive lock on `cycle.lock` in the state volume, so the service's cycle, `--once` from `metabase-status --sync-now` and `start-metabase`'s first cycle (another container on the same volume) run one after the other; together they broke the git refresh of the shared copies (found in Build and Test).
4. `metabase-status` prints the services, the last cycle's time and result, the counts, and the first skips and errors. It never prints secrets.

### BR-10 StarRocks BI users (reconciler)
1. Roles `bi_<product>_<env>` (from `bootstrap-starrocks.py`, like the product roles):
   - `USAGE` on the environment's catalog;
   - `SELECT` on `ALL TABLES IN DATABASE <db>`;
   - the `information_schema` grant the product roles use (`METADATA_DATABASE`).
2. Users `'srv-<product>-bi[-uat]'@'<pattern of STARROCKS_BI_SUBNET>'`, identified by a native password (`mysql_native_password`), with default role `bi_<product>_<env>` and no other role.
3. **Plan**:
   - create when the password file exists and the user doesn't;
   - re-grant when the role set differs;
   - drop when the product or environment is gone;
   - never change the password except through `--rotate-bi <product>`, which uses the file;
   - never touch people or agent logins.
4. A user on the BI host with another plugin is a conflict and is reported, not changed (as agent logins).
5. The scheduled reconciler (no password files, no `--create-bi`) keeps roles and grants and creates nothing. Only `start-metabase` (`--create-bi`) creates BI users. The SQL carries the `mysql_native_password` hash (`IDENTIFIED BY PASSWORD`), never the password.
6. `STARROCKS_BI_SUBNET` must be a /8, /16 or /24, and must not overlap `STARROCKS_AGENT_SUBNET`. A bad value is refused before any change.

### BR-11 Bootstrap (`bootstrap-metabase.py`)
1. **Setup**: if `GET /api/session/properties` shows `has-user-setup: false`, run `POST /api/setup` with the break-glass admin (`metabase-admin@lakehouse.local`, password from the file) and the site name "Lakehouse". Analytics are off.
2. **LDAP** (`PUT /api/ldap/settings`): `ldap-host` `ldap`, `ldap-port` 636, `ldap-security` `ssl`, `ldap-bind-dn` `cn=metabase,ou=services,dc=lakehouse,dc=local`, `ldap-password` from the file, `ldap-user-base` `ou=people,dc=lakehouse,dc=local`, `ldap-user-filter` `(&(objectClass=inetOrgPerson)(|(uid={login})(mail={login})))`, attributes `mail`, `givenName`, `sn`, `ldap-group-sync` false, `ldap-enabled` true. The CA is trusted through the JVM truststore built at container start.
3. **Password sign-in** stays on: turning it off is a paid feature. Only the break-glass admin has a local password; LDAP users have none, and no mail is configured, so there is no reset path. Documented as a limitation.
4. **API key**: if `.runtime/credentials/metabase-api-key` is missing or rejected, create the key "lakehouse-sync" in the admin group (or regenerate it when it exists) and write the file (0600). It is never printed.
5. **Connections**: create or update `<product> (<env>)` with:
   - engine `starrocks`;
   - host `starrocks-fe`, port 9030;
   - catalog and database per BR-1's environment;
   - the user and password from the BI files;
   - the additional options `useSSL=true&sslMode=verify-full&serverSslCert=/run/certs/starrocks-ca.crt`;
   - `schema-filters-type: inclusion`, `schema-filters-patterns: <db>`: the driver's `dbname` alone doesn't limit the sync, which otherwise lists other products' table names.

   A create is tried up to 4 times, 10 s apart, when Metabase answers 400 (its connection test failed): the first test failed transiently in Build and Test while Metabase began syncing the connection created just before.

   Schema sync and fingerprinting stay at Metabase's defaults, except daily scans. A connection for a product that no longer exists is reported, not deleted (its saved questions would be lost).
6. **Sample content**: `MB_LOAD_SAMPLE_CONTENT=false` keeps Metabase from adding its sample SQLite database (open to native SQL for every person) and its Examples collection; the bootstrap also deletes any database flagged `is_sample` and archives any such collection (an earlier start added them, and Metabase adds the database again at restart without the setting).
7. "All Users" permissions per BR-2.1 (no queries on managed connections) and BR-2.2 (no access to the root collection) are applied at once, so no window grants the default.
8. **Passwords**: a connection update sends Metabase's masked value, which keeps the stored password; `--rotate-bi` sends the passwords from the files (after `reconcile-starrocks-users.py --rotate-bi`). `--force-ldap` sends the LDAP settings and bind password again.
9. **Idempotent**: a second run changes nothing and prints "unchanged". Settings at Metabase's default read as `value: null` with the default beside it, and the LDAP drift check compares the default; missing permission entries are read as the default (BR-8.3).

10. **OpenMetadata ingestion account** (since 2026-12-17, only when `.runtime/credentials/openmetadata-db-password` exists, that is, after `prepare-openmetadata.py`): a group "OpenMetadata ingestion" with collection read on each product collection and its descendants and data access `view-data unrestricted`, `create-queries no` on the managed connections; an API key `openmetadata-ingest` in that group, written to `.runtime/credentials/openmetadata-metabase-api-key` (0600) and staged to `.runtime/container-mounts/openmetadata/metabase-api-key`. See `openmetadata-catalog.md`.

### BR-12 Secrets and logs
1. Every secret comes from a file. None is printed, put in Compose values, or logged. Request logs redact `X-API-Key` and `Authorization`.
2. Errors from Metabase or Keycloak are logged with status and path only, never with bodies that can echo credentials.

## 3. Business logic model (cycle)

```mermaid
flowchart TD
    S[Cycle start] --> F[Refresh model copies: uat and prod branches]
    F --> V[Validate and rewrite per environment]
    V --> A[Derive access: groups x connections]
    A --> G[Reconcile groups, collections, permissions]
    G --> M[Read Keycloak groups and Metabase users; reconcile memberships]
    M --> C{For each connection}
    C --> R[Re-sync schema, read metadata]
    R --> P[Map models, compile metrics, plan actions]
    P --> X[Apply actions, record skips and errors]
    X --> C
    C -->|done| W[Write state and status]
```

Text alternative: a cycle refreshes the model copies, then validates and rewrites the models per environment, and derives the access matrix. It reconciles groups, collections and permissions, then memberships from Keycloak. For each connection it re-syncs the schema, maps the models, compiles the metrics, plans and applies the actions. Last, it writes the state and the status.

## 4. Testable properties (PBT partial: PBT-02, -03, -07, -08, -09 enforced)
| Property | Kind | Target |
|---|---|---|
| A derived group's connections ⊆ the environments its role reads; writers and `none` never get a group | Invariant (PBT-03) | `access.derive` |
| `parse(render(tree)) == tree` for generated metric trees; compile never raises on grammar-valid input and always raises `Skip` outside it | Round trip (PBT-02), invariant | `metric_compiler` |
| Every column a compiled metric references is a dataset column; no field ID outside the table | Invariant | `metric_compiler` |
| Mapping never emits metadata for a column outside the model or a table outside the connection | Invariant | `mapping` |
| Plans never touch unmanaged objects; planning after applying gives no actions | Invariant, idempotence (advisory) | `planner` |
| Membership changes touch only managed groups | Invariant | `membership.plan` |

- **Generators** (PBT-07): product access matrices over all roles and levels; metric trees from the grammar with bounded depth; Ossie datasets with random columns, keys and relationships; current Metabase states with unmanaged objects mixed in.
- **Shrinking and seeds** (PBT-08): Hypothesis defaults, with the seed printed on failure.
- **Framework** (PBT-09): Hypothesis from `tests/requirements-pbt.txt`. The tests run in the sync image (like the model server's), plus the pure modules on the host.
- **Fixtures**: every tpch and audit metric of 2026-12-09 compiles (regression set).

## 5. Error and edge cases
| Case | Behaviour |
|---|---|
| Metabase not reachable at cycle start | The cycle is `failed`; the next cycle retries |
| Keycloak not reachable | Memberships skipped (`partial`); models still applied |
| Repo not reachable | The last good copy is used (`ModelStore`); a skip is recorded |
| Table not in Metabase after a re-sync (not loaded yet) | `Skip("table not found")`; applied later |
| Metric references an unknown column | `Skip` naming the column |
| A person signs in before the first membership cycle | Sees nothing until the next cycle (at most 15 minutes, or `--sync-now`) |
| A person leaves a product group | Membership removed at the next cycle; their personal collection stays (Metabase default) |
| Product removed | Groups and permissions removed, metrics archived; connection reported (BR-11.5); BI users dropped by the reconciler |
| Hand edit of a managed field or metric | Overwritten at the next cycle (the repository is the source of truth) |
