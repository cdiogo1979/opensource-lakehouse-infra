# Requirement Verification Questions — Polaris Audit Capture

Intent `20261126-polaris-audit-capture`. Scope is fixed by the paired intent (`opensource-lakehouse-audit-dp` `20261126-polaris-catalog-audit`: requirements FR-1, FR-2, FR-6.2; Application Design AD-1, P1–P7): capture on, three views in `audit_export`, read-only login over TLS, StarRocks JDBC catalog `polaris_audit` with a vendored driver, `platform_sources.polaris_audit`, a 30-day purge. These questions cover the platform-only choices. Findings: `aidlc-state.md`.

## Question 1
The paired intent's Functional Design waits for live checks (event types recorded, Spark reports sent, principal names). They need the event listener and metrics reporter on, which means restarting Polaris (about 1–2 minutes when Spark, StarRocks Iceberg reads and Jupyter can't reach the catalog). When?

A) Now, as this intent's first probe: add the two settings to the running platform's Polaris properties, restart Polaris, run a Spark read and write and a few catalog operations, inspect the three tables; leave them on (they are the target configuration), the proper change in `prepare-runtime.py` follows in Code Generation

B) Later, in Code Generation; the paired Functional Design proceeds on assumptions and is revised afterwards

C) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 2
How should rows older than 30 days be deleted from Polaris's database (P7)?

A) A small dedicated scheduled service (`polaris-audit-purge`, the digest-pinned Postgres image running `psql` once a day) with its own login that may only `DELETE` from the three tables, over TLS

B) A step in the existing scheduled reconciler (it doesn't connect to `polaris-db` today: it would get database credentials)

C) Run at `lakehouse.sh start` only (no schedule)

D) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 3
TLS on `polaris-db` (FR-2.5): what should require it?

A) Enable TLS on the server (certificate from a platform CA, as for StarRocks and LDAP) and require it (`hostssl`) for the new logins (reader, purge); Polaris's own connection stays as it is (enforce on new paths, per the paired intent's security decision)

B) Require TLS for every connection, including Polaris's own (`sslmode=verify-full` in its JDBC URL)

C) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 4
Extensions for this intent?

A) As the paired intent: Security Baseline yes (blocking; platform-wide gaps such as encryption at rest and auth-failure alerting recorded as exceptions), Resiliency Baseline yes with the same decisions adapted to this repository (hours, backup and restore; change process branch → PR to `main`; rollback by reverting the commit and restarting the affected services; direct deploy on a single host; lightweight incident runbook; resiliency tests deferred), PBT Partial

B) As the previous platform intent: Security yes, Resiliency no, PBT Partial

C) Other (please describe after [Answer]: tag below)

[Answer]: A
