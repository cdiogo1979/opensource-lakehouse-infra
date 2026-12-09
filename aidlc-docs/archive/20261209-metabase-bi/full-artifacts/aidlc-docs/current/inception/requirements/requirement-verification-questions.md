# Requirement Verification Questions: Metabase BI (`20261209-metabase-bi`)

These questions build on the paused intent's requirements (`requirements-20261130-paused.md`) and trial findings (`../trial/trial-findings-20261130.md`). They cover only what changed or is still open. Decisions carried over unless you say otherwise:
- Metabase OSS `v0.65.x`, pinned by digest;
- LDAP sign-in with Metabase groups mapped from the product groups;
- one connection per product and environment, each with a read-only native-password StarRocks service user;
- shared connections mean StarRocks audits the service user, not the person (Metabase OSS can't impersonate);
- dashboards as code are out of scope.

## Question 1: Module lifecycle
How should the Metabase module run?

A) On demand, like LibreChat: `start-metabase`, `stop-metabase`, `metabase-status`; plain `start` never starts it (recommended: about 1.5 GiB while running)

B) With the platform: `METABASE_ENABLED` in `.env`, started by `start` like Jupyter and Jenkins (the paused requirement)

X) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 2: StarRocks driver
Metabase's built-in MySQL driver can't sync StarRocks 4.1.7 (T-2, T-3). The community `metabase-starrocks-driver` v1.2.0 (Apache-2.0) synced all tables over verified TLS (T-7 to T-9). It declares no foreign-key support; that is untested (T-10).

A) Use the community driver: vendored, checked against its SHA-256 at build, and added to the vulnerability scan. T-10 is tested first (recommended)

B) Write a small platform-owned StarRocks driver (more work, no third-party code)

X) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 3: How models reach Metabase
The Ossie models live on each product's uat and main branches. The agent's model server already reads them every 15 minutes.

A) A platform sync reads the same branches (reusing the model server's Ossie parsing and uat rewrite) and applies them to Metabase, at `start-metabase` and then every 15 minutes. No Airflow needed (recommended)

B) An Airflow task per bundle, beside `deploy_materialized_views` (the paused requirement); needs Airflow running

C) Only a manual command, `scripts/lakehouse.sh deploy-semantic-models`

X) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 4: Products in scope
A) The `default` product (tpch) only, uat and prod. The audit product, with its read levels and the `metabase_audit` source, follows in its own intent (recommended: smaller and faster to verify)

B) `default` and `audit`, with the audit product's current roles (no read levels yet)

C) `default` and `audit`, including the audit read levels (unrestricted and restricted connections, sanitized MVs) and the `metabase_audit` source (largest)

X) Other (please describe after [Answer]: tag below)

[Answer]: B

## Question 5: Metabase application database
A) A dedicated small Postgres 17 (`metabase-db`) on an internal network, the image already used, never H2 (recommended)

B) A new database on an existing Postgres (fewer containers, shared failure and upgrades)

X) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question: Security Extensions
Should security extension rules be enforced for this project?

A) Yes — enforce all SECURITY rules as blocking constraints (recommended for production-grade applications)

B) No — skip all SECURITY rules (suitable for PoCs, prototypes, and experimental projects)

X) Other (please describe after [Answer]: tag below)

[Answer]: B

## Question: Resiliency Extensions
Should the resiliency baseline be applied to this project?

A) Yes — apply the resiliency baseline as directional best practices and design-time guidance

B) No — skip the resiliency baseline (suitable for PoCs, prototypes, and experimental projects)

X) Other (please describe after [Answer]: tag below)

[Answer]: B

## Question: Property-Based Testing Extension
Should property-based testing (PBT) rules be enforced for this project?

A) Yes — enforce all PBT rules as blocking constraints

B) Partial — enforce PBT rules only for pure functions and serialization round-trips

C) No — skip all PBT rules

X) Other (please describe after [Answer]: tag below)

[Answer]: B

## Follow-up (2026-12-09, after Q4 = B)

### Question 6: Who gets which connection
A) Derived from each product's access levels: read or more on an environment gives that environment's connection; never wider than StarRocks

B) A separate per-role `apps.metabase` block, validated against the access levels

[Answer]: A

### Question 7: Audit analysts (masked prod MVs only)
A) Nothing in Metabase in this intent; the audit read-levels intent adds MV connections and restricted models

B) A connection to the prod MV database, without a semantic model

[Answer]: A
