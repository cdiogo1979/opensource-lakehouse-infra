# Trial Findings — Metabase Semantic Model (2026-11-30, in progress)

Setup:
- **Metabase:** a throwaway container `mb-spike`: `metabase/metabase:v0.65.4@sha256:a562492b…`, H2, `-Xmx1g`, on `lakehouse-local_core`, UI at `127.0.0.1:3300`, StarRocks and LDAP CAs mounted read-only.
- **StarRocks user:** a temporary native-password user `srv-spike-bi`. Its grants:
  - `USAGE` on catalog `lakehouse_uat`;
  - `SELECT` on tables in `lakehouse_uat.default_lhuat` and in its `information_schema`;
  - `SELECT` on tables and MVs in `default_catalog.default_lhuat`.

| # | Question | Finding |
|---|---|---|
| T-1 | TLS through the built-in MySQL driver (MariaDB Connector/J) | **Works.** `ssl=true` and `sslMode=verify-full&serverSslCert=/run/certs/starrocks-ca.crt` are accepted. The wrong CA is rejected (`PKIX path building failed`), and plaintext is refused by StarRocks (`insecure transport are prohibited`) |
| T-2 | `catalog.database` as the database name (StarRocks' own guidance) | **No tables.** StarRocks reports `DATABASE()` = `default_lhuat` (catalog `def`), so the driver's result never matches `lakehouse_uat.default_lhuat`; sync finds nothing |
| T-3 | Plain database plus `sessionVariables=catalog=lakehouse_uat` | Connects (needs read on the same-named MV database in `default_catalog`, where the connection first lands); `SHOW TABLES` returns 18 and the column query 160 rows. **But sync aborts in `sync-fields`**: `java.lang.Boolean cannot be cast to java.lang.Number`. The MySQL driver's column query computes flags such as `c.extra = 'auto_increment'`, which StarRocks returns as BOOLEAN where MySQL returns 0/1. **The built-in MySQL driver cannot sync StarRocks 4.1.7 in Metabase 0.65** |
| T-4 | Memory | About 1.4 GiB resident at idle with `-Xmx1g` |
| T-5 | Audit remark | The StarRocks audit log records every Metabase statement as `srv-spike-bi` (metadata queries seen). The `-- Metabase:: userID` remark is not yet checked: no user query has run |
| T-6 | Community driver `Carbon-Arc/metabase-starrocks-driver` | Apache-2.0, 30 stars, release v1.2.0 (2026-09-30), claims Metabase 0.50–0.63+ (load-time capability probes). It exists because of T-2 and T-3 (it bypasses the MySQL-specific code; catalog as a connection property). The jar (SHA-256 `e8215f93…`, 10 MB) bundles its own Clojure runtime, MariaDB client 3.3.2, waffle, slf4j and others. Its own source (927 lines) has no network, file or exec calls. TLS can be forced through additional options (default `useSSL=false`). **It declares `:foreign-keys false`**, so implicit joins along FKs may not be available, which matters for a star schema. **Not run**: running third-party code in Metabase needs the user's decision |

Not yet tested:
- Metabase 0.65 API calls for field metadata and metrics.
- LDAP group mapping.
- The audit remark on user queries.

## Community driver run (2026-11-30, approved by the user)
| # | Question | Finding |
|---|---|---|
| T-7 | Driver load | `metabase-starrocks-driver` v1.2.0 (SHA-256 `e8215f93…`) loads in Metabase 0.65.4 and registers as `:starrocks` (parent `:sql-jdbc`) |
| T-8 | TLS | The driver hard-codes `useSSL=false`, which wins over `sslMode`, so a plaintext attempt is refused by StarRocks. With the additional options `useSSL=true&sslMode=verify-full&serverSslCert=/run/certs/starrocks-ca.crt`, TLS is verified (the wrong CA fails with `PKIX path building failed`) |
| T-9 | Sync | **Works**: catalog `lakehouse_uat` and database `default_lhuat` as separate properties. All 18 tables and their fields synced (`initial_sync_status: complete`; no `Boolean cannot be cast` failure); types mapped (`BigInteger`, `Decimal`, …) |
| T-10 | Foreign-key joins (`:foreign-keys false` in the driver) | **Not tested.** The user stopped the trial to do Spark lineage first |

Still open when resumed:
- T-10 foreign-key joins;
- the Metabase API calls for metadata and metrics;
- LDAP group mapping;
- the `userID` remark.

Clean-up done: `mb-spike` removed; StarRocks user `srv-spike-bi` dropped (with its grants); trial secrets deleted.
