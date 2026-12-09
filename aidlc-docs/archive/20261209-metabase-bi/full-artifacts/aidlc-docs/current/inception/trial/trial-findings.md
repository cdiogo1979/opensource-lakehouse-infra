# Trial Findings: Metabase BI (2026-12-09, Code Generation step 1)

## Setup
- **Container**: a throwaway `mb-trial` from `metabase/metabase:v0.65.6@sha256:21a0c25c12a9d6334c9efb3d74db9973707baaf543ae6abb43bd6d42818e01af` (OSS, every token feature off).
  - H2, `-Xmx1g`, on `lakehouse-local_core`, UI at `127.0.0.1:3300`.
  - Driver `starrocks.metabase-driver-v1.2.0.jar` in `/plugins`, SHA-256 `e8215f937abc235320a4d391e30b064c4d4778dae28de5953f3caf13c7862759`, the same as on 2026-11-30.
  - The StarRocks and LDAP CAs were imported into a copy of the JRE's `cacerts`, passed with `-Djavax.net.ssl.trustStore`.
- **StarRocks connection**:
  - logged in as the bootstrap person `joe-developer` (LDAP password over TLS); no StarRocks root login and no temporary user;
  - catalog `lakehouse_uat`, database `default_lhuat`;
  - additional options `useSSL=true&sslMode=verify-full&serverSslCert=...`.
- **LDAP sign-in**: bound with Keycloak's LDAP account only inside the throwaway container (deleted with it).

## Results
| # | Question | Finding |
|---|---|---|
| M-1 | API keys in OSS | **Yes.** `POST /api/api-key` with `group_id` of Administrators returns `unmasked_key` once; the `X-API-Key` header works |
| M-2 | Setup | `GET /api/session/properties` gives `setup-token`; `POST /api/setup` with `token`, `user`, `prefs` |
| M-3 | Driver properties | `host`, `port` (9030), `catalog`, `dbname`, `user`, `password`, `schema-filters`, `additional-options` (from the jar's `metabase-plugin.yaml`); engine `starrocks` |
| M-4 | LDAP login through the driver | **Works**: a person's LDAP password over TLS (MariaDB Connector/J sends the clear-text password only inside TLS). Not needed by the design (BI users have native passwords), but useful for trials |
| M-5 | Sync scope | **The `dbname` setting doesn't limit sync**: tables of `audit_lhuat` (visible names) were synced too, 40 tables in all. `schema-filters-type: inclusion` with `schema-filters-patterns: <db>` limits it to the 18 tables of that database. **Design change**: every connection sets the inclusion filter (BR-11.5) |
| M-6 | T-10 foreign keys | **Works.** `PUT /api/field/:id` with `semantic_type: type/FK`, `fk_target_field_id`; an MBQL breakout `["field", <o_orderpriority>, {"source-field": <l_orderkey>}]` produces a LEFT JOIN and correct counts. The driver's feature list has no `foreign-keys`; whether the query builder UI offers the joined columns is checked live in Build and Test |
| M-7 | Field metadata | `PUT /api/field/:id` accepts `display_name`, `description`, `semantic_type`, `visibility_type`, `fk_target_field_id` |
| M-8 | Metric cards | **Work in OSS**: `POST /api/card` with `type: metric`, legacy MBQL `dataset_query`, `collection_id`. All seven translation patterns of BR-6 created and ran: `sum` of arithmetic, `sum-where`, `count-where` (field-to-field comparison), `distinct`, `distinct-where` (`=` with several values = IN), `avg` of `case`, and a ratio of two aggregations. Results equal to the equivalent SQL (revenue 2045134942.0939, late lines 37897, returned revenue 507996454.4067) |
| M-9 | Data permissions | `GET`/`PUT /api/permissions/graph` (with `revision`). A new connection gives **All Users** `view-data: unrestricted`, `create-queries: query-builder-and-native` (D-8 confirmed). `view-data: blocked` is refused (402, premium); `create-queries: no` is accepted. Per-group `query-builder-and-native` works |
| M-10 | Collection permissions | `GET`/`PUT /api/collection/graph`. New collections and root default to `write` for All Users; setting `none` for root and a collection, and `read` for a group, works |
| M-11 | LDAP settings | `PUT /api/ldap/settings` with `ldap-host`, `ldap-port`, `ldap-security: ssl`, `ldap-bind-dn`, `ldap-password`, `ldap-user-base`, `ldap-user-filter`, `ldap-attribute-email/firstname/lastname`, `ldap-group-sync`, `ldap-enabled`. LDAPS works with the CA in the JVM truststore. Users are created at first sign-in with `sso_source: ldap` and email from `mail` (`joe-developer@lakehouse.local`) |
| M-12 | Memberships | `POST /api/permissions/membership` (`group_id`, `user_id`), read with `GET /api/permissions/membership`. **A new LDAP sign-in keeps them** (group sync off). `PUT /api/user/:id` with `is_superuser` works |
| M-13 | Password sign-in off | **Not available in OSS** (`enable-password-login` needs `:disable-password-login`, 402). Password sign-in stays on. Only the break-glass admin has a local password: LDAP users have none, and no mail is set up, so there is no reset path. **Design change**: BR-11.3 |
| M-14 | Audit remark | **Reaches the StarRocks audit log**: each Metabase statement starts with `-- Metabase:: userID: <n> queryType: MBQL|native queryHash: <sha256>` (seen in `starrocks_audit_tbl__`), under the connection's login. A query can be traced to the Metabase user ID, and so to the person through Metabase's user list |
| M-15 | `_FILE` secrets | The image's `run_metabase.sh` supports `_FILE` for `MB_DB_USER`, `MB_DB_PASS`, `MB_DB_CONNECTION_URI`, `MB_LDAP_PASSWORD`, `MB_LDAP_BIND_DN` (and SMTP). **Not** `MB_ENCRYPTION_SECRET_KEY`, which goes in an env file (0600). The LDAP bind password is set through the API by the bootstrap anyway |
| M-16 | User | The entrypoint starts as root and runs Java as user `metabase` (uid 2000, `MUID`/`MGID`); the plugins directory must be writable by it |
| M-17 | Memory | **1.53 GiB of a 1.56 GiB limit** with `-Xmx1g` and H2, after sync, fingerprinting and queries. **Design change**: `METABASE_JAVA_HEAP` 768m and `mem_limit` 1800m; measured again with Postgres in Build and Test |
| M-18 | Fingerprinting | The first sync scans table data (seen as `SELECT ... tpch_lineitem_db_brz` in the audit log, before the schema filter). With the filter, scans stay on the connection's own tables |

## Gate
**Passes.** API keys (M-1), metric cards (M-8) and foreign-key joins (M-6) all work in OSS. Design changes, applied to the design documents (DOC-01):
1. the schema inclusion filter on every connection (M-5);
2. password sign-in stays on, with only the break-glass admin holding a local password (M-13);
3. the memory settings (M-17);
4. the LDAP and StarRocks CAs in a JVM truststore built at image build (M-11);
5. `PUT /api/ldap/settings` for LDAP (M-11);
6. the encryption key in the env file (M-15).

## Clean-up
- The container `mb-trial` was removed; it had no named volume (H2 inside the container).
- The trial files (admin password, API key, truststore, driver copy) were deleted from the scratch directory.
- StarRocks: nothing created. The trial's queries remain in the audit log, as `joe-developer` and through Metabase.
