# Requirements: Metabase BI (`20261209-metabase-bi`)

## Intent analysis
- **Request**: "for now lets add a new intent to add the metabase component as planned before".
- **Type**: a new platform component (BI), started on demand.
- **Scope** (this repository):
  - the Metabase module;
  - a model sync from the products' Apache Ossie files to Metabase;
  - StarRocks service users and their grants;
  - Metabase groups and permissions derived from the products.

  The products in scope are `default` (tpch) and `audit`. Their models already exist (sample-dp and audit-dp, on the uat and main branches).
- **Complexity**: moderate to high.
  - New: a service, a third-party driver, a sync, and identities.
  - Patterns reused: the LibreChat module lifecycle, the agent model server's Ossie code, the native-password service users (`srv-auditloader`) and the group reconciler.
- **Inputs**:
  - `requirements-20261130-paused.md` (superseded where this document differs);
  - `../trial/trial-findings-20261130.md` (T-1 to T-9).
- **Answers** (`requirement-verification-questions.md`):
  - Q1: on demand;
  - Q2: community driver;
  - Q3: platform sync;
  - Q4: `default` and `audit` with their current roles;
  - Q5: dedicated Postgres;
  - Q6: access derived from the access levels;
  - Q7: no audit-analyst access yet;
  - extensions: Security No, Resiliency No, PBT Partial.

## FR-1 Metabase module (on demand)
1. **Compose module**: `compose.metabase.yml` (profile `metabase`).
   - Services:
     - `metabase`: Metabase OSS. The `v0.65.x` release is chosen in the trial: the newest that is at least two weeks old. Pinned by digest.
     - `metabase-db`: Postgres 17, the image already used, on an internal network. Metabase never uses H2.
     - `metabase-sync`: FR-4.
   - UI: `127.0.0.1:${METABASE_HOST_PORT:-3000}`.
   - Memory: Metabase's heap capped with `JAVA_OPTS`; each service gets a `mem_limit`. Target about 1.5 GiB for the module.
2. **Commands**:
   - `scripts/lakehouse.sh start-metabase`, `stop-metabase`, `metabase-status`.
   - Plain `start` never starts the module. `stop` stops it before StarRocks and LDAP.
   - `reset` removes its volumes, networks and secrets.
   - `start-metabase` requires StarRocks (enabled and healthy) and LDAP.
3. **Bootstrap**: idempotent, through Metabase's API, at each `start-metabase`:
   - first-run setup, with a break-glass local admin whose password is generated into `.runtime/credentials/`;
   - the LDAP settings;
   - a platform API key for the sync;
   - the connections (FR-2) and the groups and permissions (FR-3).
4. **Sign-in**: LDAP over LDAPS, against the platform's LDAP with its CA trusted, using the person's own username and password. Password sign-in is off for everyone but the break-glass admin.
5. **Driver**: the community `metabase-starrocks-driver` (v1.2.0, Apache-2.0).
   - It is vendored in the repository, and its SHA-256 is checked when the image is built.
   - It is loaded from Metabase's plugins directory.
   - The image is built here, upgrades its OS packages, and is added to the vulnerability scan.

## FR-2 Connections and StarRocks identities
1. **Connections**: one per product and environment (prod, uat), named `<product> (prod)` and `<product> (uat)`.
   - Driver properties: the catalog (`lakehouse` or `lakehouse_uat`) and the database (`<ns>` or `<ns>uat`) are separate settings.
   - TLS is verified against the StarRocks CA (`useSSL=true&sslMode=verify-full&serverSslCert=...`, T-8).
2. **Service users**: each connection logs in as `srv-<product>-bi` (prod) or `srv-<product>-bi-uat` (uat). These are native-password StarRocks users, managed by the platform.
   - Passwords are kept in `.runtime/credentials/` and change only on rotation.
   - Each user may only `SELECT` from its environment's namespace (and the `information_schema` it needs to sync). It gets nothing else: no write, no other product, no MV database, no audit catalogs.
   - Users are created, granted and dropped with the product by the StarRocks user reconciler, and kept out of its LDAP and agent-login plans.
3. **Attribution**: the StarRocks audit log shows the service user, not the person, because Metabase OSS can't impersonate.
   - The trial checks whether Metabase's `-- Metabase:: userID` remark reaches the StarRocks audit log. If it does, the remark is documented as the way to trace a query to a person.
   - Per-person attribution through Metabase's own audit data is a later intent (`metabase_audit`).

## FR-3 Groups and permissions (derived)
1. **Groups**: one Metabase group per product role that may read in at least one environment (`<product>-<role>`), plus `role-platform-admin` mapped to Metabase admins.
2. **Data permissions**:
   - A group may query a connection only if its role has `read` or more on that environment in the product's access levels (Q6). Otherwise the connection is blocked.
   - So, by the current product files:
     - `default`: owner and developer get prod and uat, and analyst gets prod;
     - `audit`: owner and developer get prod and uat; analyst and writer get nothing (Q7).
3. **Membership**: groups live in Keycloak, not in LDAP, and Metabase OSS doesn't sync groups from Keycloak. The sync (FR-4) therefore sets the membership of each Metabase user (created on their first LDAP sign-in) from their Keycloak groups. Membership it didn't set, and groups it doesn't manage, are left alone.
4. **No wider than StarRocks**: a person's Metabase access is never wider than their StarRocks access through their own roles. Native SQL runs as the service user, so it is bounded by the connection, and only groups entitled to the whole environment get the connection.

## FR-4 Model sync (Ossie to Metabase)
1. **Source**: the same branches as the agent: each product's `semantic_models/**/*.yml` on its uat branch (for the uat connection) and its prod branch (for prod).
   - It reuses the model server's code (`semantic_models_mcp`: fetch, validation, catalog and uat rewrite) as a shared package, not a copy.
   - An invalid model file is skipped and reported, as in `list_models`.
2. **Schedule**: at `start-metabase`, then every 15 minutes (`METABASE_SYNC_SECONDS`), with the membership sync (FR-3.3).
3. **What it applies** to each connection, from that environment's models:
   - It re-syncs the schema first.
   - For each dataset and field: display name, description, semantic type (from the Ossie field kind: dimension, time dimension, key, measure columns) and visibility.
   - For single-column relationships: the foreign-key target, if the driver supports implicit joins (trial T-10). Otherwise the relationships are documented and left to the model's SQL.
   - For each Ossie metric that maps to one dataset's aggregation: a Metabase metric. A metric that can't be expressed is skipped and reported, and stays available to the agent.
4. **Ownership**:
   - Objects the sync manages carry a marker.
   - A removed model's managed metrics are archived.
   - Metadata and metrics made by hand in the UI are never touched.
   - Managed objects edited in the UI are overwritten by the next sync: the repository is the source of truth.
5. **Failures**:
   - A missing table is skipped and reported; a later sync applies it.
   - A failed sync is logged and shown in `metabase-status`. The next run retries, and nothing else is affected.
6. **Identity**:
   - Metabase: the platform API key.
   - Keycloak: read-only group membership. The existing reconcilers use the Keycloak `admin` account (a known limit); the sync must not need more than reading groups.
   - Git: anonymous read.
   - Product code never sees these secrets.

## FR-5 Documentation
- A reference page `docs/reference/metabase.md`: start, use, stop, access, the sync, configuration and troubleshooting.
- Updates to the README (components, quick start, limitations), `components.md`, `security.md`, `identity.md`, `scripts.md`, `limitations.md`, `vulnerability-alerts.md`, `data-products.md`, `operations.md`, and the analyst, owner and admin journeys.
- The canonical knowledge, updated in place.

## Non-functional requirements
- **NFR-1 Secrets**: the encryption key (`MB_ENCRYPTION_SECRET_KEY`), the break-glass admin password, the API key, the service-user passwords and the app database password:
  - all live in `.runtime/credentials/` files (0600);
  - none is printed, and none is put in Compose values. They are passed as `*_FILE` variables, an env file (0600) or read by the entrypoint.
- **NFR-2 Network**:
  - the UI is bound to loopback;
  - `metabase-db` sits on an internal network;
  - Metabase reaches only StarRocks (the FE) and LDAP;
  - the sync reaches only Metabase, Keycloak and GitHub.
- **NFR-3 Data exposure**: per FR-3.4, nobody sees through Metabase more than their roles already read in StarRocks.
- **NFR-4 Resources**: the module is measured idle and under use in Build and Test, and must fit next to the running stack (Docker VM 15.6 GiB, 8.0 GiB in use on 2026-12-09).
- **NFR-5 Testing** (PBT Partial):
  - unit and property tests for the Ossie-to-Metabase mapping (field kinds, metrics) and the sync planner (desired against current, ownership, idempotence);
  - contract tests for Compose, secrets, the commands and the derived permissions;
  - live checks in Build and Test:
    - LDAP sign-in by role;
    - the connections per role;
    - the tpch and audit models synced in uat and prod;
    - a metric question;
    - an audit analyst seeing nothing;
    - stop and start of the module;
    - memory.

## Trial (first Construction step; findings may adjust the design)
Already settled: T-1, and T-7 to T-9 (driver, TLS, sync).

Open questions:
1. **T-10**: implicit joins along foreign keys with the community driver.
2. The Metabase API calls, in the pinned release, for field and table metadata, metrics, schema sync, API keys and LDAP settings.
3. Setting group membership through the API for LDAP-created users, and whether an LDAP sign-in resets memberships.
4. Whether the `-- Metabase:: userID` remark reaches the StarRocks audit log.
5. Memory with Postgres as the application database.

## Out of scope
- Dashboards as code.
- Keycloak SSO and per-person StarRocks identity (paid features).
- The audit read levels, sanitized-MV connections and restricted models.
- The `metabase_audit` platform source.
- Semantic-model benchmarking.
