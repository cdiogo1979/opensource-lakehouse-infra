# Application Design: Metabase BI (`20261209-metabase-bi`)

Inputs:
- `../requirements/requirements.md`;
- `../trial/trial-findings-20261130.md`;
- canonical `knowledge/opensource-lakehouse-infra/application-design.md` (Compose modules, Startup);
- `functional-design/starrocks-sql-access.md`, `lakehouse-product-access.md` and `librechat-data-agent.md`.

## Overview

```text
 browser (127.0.0.1)
   |  :3000 Metabase UI (LDAP sign-in)
   v
+----------------------- compose.metabase.yml (profile metabase) -----------------------+
| metabase --(metabase net, internal)--> metabase-db (Postgres 17)                     |
|     +--(starrocks-bi net, internal, 10.250.251.0/24)--> starrocks-fe :9030 (TLS)     |
|     +--(metabase-identity net, internal)--> ldap :636 (LDAPS)                        |
| metabase-sync --(metabase net)--> metabase :3000 /api                                |
|     +--(metabase-identity net)--> keycloak :8080 (groups, read only)                 |
|     +--(metabase-egress net)--> git hosts (Ossie models)                             |
+--------------------------------------------------------------------------------------+
 host: scripts/lakehouse.sh start-metabase -> prepare-metabase.py, reconcile-starrocks-users.py,
       bootstrap-metabase.py (Metabase API, break-glass admin)
```

Text alternative:
- The browser reaches only Metabase, on loopback port 3000, and signs in with an LDAP username and password.
- Metabase uses three internal networks:
  - its own network, for its Postgres database;
  - a dedicated StarRocks network with a fixed subnet, so the BI service users can log in only from there;
  - an identity network, shared with LDAP and Keycloak.
- The sync service calls Metabase's API on the module network, reads group membership from Keycloak through the identity network, and reads the product repositories through an egress network.
- On the host, `start-metabase` prepares the secrets, reconciles the StarRocks BI users, and bootstraps Metabase through its API.

## Components

### C1: Metabase module (`compose.metabase.yml`, `infra/metabase/`)

| Service | Image | Networks | Host port | `mem_limit` |
|---|---|---|---|---|
| `metabase` | `local/lakehouse-metabase:v0.65.6`, built from `metabase/metabase:v0.65.6@sha256:21a0c25c12a9d6334c9efb3d74db9973707baaf543ae6abb43bd6d42818e01af` (the newest release at least two weeks old) plus the vendored driver jar in `/plugins` | `metabase` (internal), `starrocks-bi`, `metabase-identity`, `metabase-web` | `127.0.0.1:${METABASE_HOST_PORT:-3000}:3000` | 1800m (trial M-17) |
| `metabase-db` | `postgres:17.11-alpine3.24@sha256:1bcc18d81671b02906296aad470ec9778a6b71016ce953092024b680bad007b0` (already pinned for core and Airflow) | `metabase` | none | 256m |

The module total is about 2.2 GiB of limits; actual use is measured in Build and Test.
| `metabase-sync` | `local/lakehouse-metabase-sync:1.0.0` (C2) | `metabase`, `metabase-identity`, `metabase-egress` | none | 192m |

- **Profile and volumes**:
  - Every service is in profile `metabase`, so plain `start` never starts them.
  - Volumes:
    - `metabase-db` holds Metabase's users, questions, collections and settings;
    - `metabase-models-cache` holds the sync's last good model copies.
- **Networks**:
  - `metabase` is internal.
  - `starrocks-bi` is defined in `compose.starrocks.yml`: internal, subnet `${STARROCKS_BI_SUBNET:-10.250.251.0/24}`, joined by `starrocks-fe` and only `metabase`. This is the same pattern as `starrocks-agent`.
  - `metabase-identity` is defined in `compose.core.yml`: internal, joined by `ldap` and `keycloak`.
  - `metabase-egress` is a normal bridge, used only by `metabase-sync`.
  - `metabase-web` is a bridge with outbound NAT off (`enable_ip_masquerade: "false"`), joined only by `metabase`: Docker publishes no port of a container that is on internal networks only (found in Build and Test). Metabase still can't reach the internet.
- **Image** (`infra/metabase/Dockerfile`):
  - FROM the pinned digest, followed by an OS package upgrade.
  - `COPY` of `infra/metabase/plugins/starrocks.metabase-driver-v1.2.0.jar`. The build fails if its SHA-256 differs from `infra/metabase/plugins/SHA256SUMS`.
  - Java runs as the image's user `metabase` (uid 2000); the image's entrypoint drops from root (trial M-16), and `/plugins` is writable by it.
  - A wrapper entrypoint `lakehouse-entrypoint.sh` builds a JVM truststore at start, a copy of the JRE `cacerts` plus the mounted StarRocks and LDAP CAs (they are generated per installation, so not at build), adds `-Djavax.net.ssl.trustStore` to `JAVA_OPTS`, and runs the image's `run_metabase.sh` (trial M-11).
- **Configuration**:
  - Environment: `MB_DB_TYPE=postgres`, host `metabase-db`, `MB_JETTY_HOST=0.0.0.0`, `JAVA_OPTS=-Xmx768m` (`METABASE_JAVA_HEAP`, trial M-17), `MB_PLUGINS_DIR=/plugins`, `MB_CHECK_FOR_UPDATES=false`, `MB_ANON_TRACKING_ENABLED=false`, `MB_SITE_URL=http://127.0.0.1:3000`.
  - Secrets: `MB_DB_PASS_FILE` for the app DB password (trial M-15); `MB_ENCRYPTION_SECRET_KEY` in `.runtime/container-mounts/metabase.env` (0600), which `_FILE` doesn't cover. The LDAP bind password is set by the bootstrap through the API.
  - CA files mounted read-only: the StarRocks CA (for the connections' `serverSslCert` and the truststore) and the LDAP CA (truststore).

### C2: Model and access sync (`infra/metabase/sync/`, package `metabase_sync`)
A long-running Python service, one cycle at start and then every `METABASE_SYNC_SECONDS` (900).

| Module | Responsibility |
|---|---|
| `config.py` | Reads the product files (`data_products.py`), the Metabase URL, and the API key and Keycloak client secret from mounted files |
| `metabase_api.py` | A thin Metabase REST client (API key header). Each call is one method; no retries inside a cycle beyond one transient retry |
| `keycloak_groups.py` | Reads the members of each `role-<product>-<role>` group and of `role-platform-admin`, using the `metabase-sync` client's service account (read only) |
| `access.py` | **Pure**: product access levels → a matrix of desired Metabase groups and connections (FR-3); never wider than `read` on an environment |
| `mapping.py` | **Pure**: one environment's validated Ossie models → desired table, field and metric metadata (FR-4.3) |
| `planner.py` | **Pure**: desired state against current Metabase state → ordered actions (create, update, archive, skip with reason), honouring ownership markers (FR-4.4) |
| `apply.py` | Runs the actions through `metabase_api.py`, records results |
| `cycle.py` | One cycle: fetch models, then groups and permissions, then memberships, then per-connection metadata and metrics. Writes a status file read by `metabase-status` |

- **Shared Ossie code**: the image installs `semantic_models_mcp` from `infra/semantic-models-mcp/` (the build context is the repository root). The modules used are `fetch.ModelStore`, `models.load_models`, `catalog.load_catalog` and `catalog.environment_mapping`, and `rewrite`. There is no copy in the source tree, and the agent's tests still cover them.
- **Ownership markers**: managed metrics carry a marker in their description (for example a trailing `[managed by lakehouse]`) or in a collection the sync owns, per the trial. Managed groups are exactly the derived names. Managed field metadata is tracked in a state table in the sync's volume, keyed by field ID with a hash of the last applied value, so the sync recognises hand edits on fields it never managed.

### C3: StarRocks BI identities (`infra/starrocks/`)
- **Roles**: `bootstrap-starrocks.py` manages one role per product and environment, `bi_<product>_<env>` (prod, uat). Its grants:
  - `USAGE` on the environment's catalog;
  - `SELECT` on `ALL TABLES IN DATABASE <namespace>`;
  - the `information_schema` grant needed to sync (as the existing `METADATA_DATABASE` grant).

  It gets nothing else. The roles are rendered and reconciled like the product roles.
- **Users**: `reconcile-starrocks-users.py` manages `'srv-<product>-bi'@'<bi subnet pattern>'` (prod) and `'srv-<product>-bi-uat'@'<bi subnet pattern>'`, with native passwords and the matching role as their default role.
  - These users are a third plan, beside the people (LDAP) and the agent logins (OAuth2), and kept out of both.
  - They are created only when the password file exists (`--bi` or detection of `.runtime/credentials/starrocks-bi-*`). The scheduled cycle only keeps their grants and never drops them for lacking a file.
  - They are dropped when their product is removed.
- **Subnet**: `STARROCKS_BI_SUBNET` (a /8, /16 or /24), validated by `subnet_host_pattern` (shared with the agent subnet) and refused when it overlaps `STARROCKS_AGENT_SUBNET` (`bi_host_pattern`).

### C4: Host scripts
- **`scripts/setup/prepare-metabase.py`**: creates once, in `.runtime/credentials/` (0600):
  - `metabase-encryption-key`, `metabase-db-password`, `metabase-admin-password`;
  - `starrocks-<product>-bi[-uat]-password` for each product with a namespace;
  - `metabase-sync-client-secret`.

  The LDAP bind password `ldap-metabase-password` is made by the core `prepare-runtime.py` (like `ldap-keycloak-password`), because the LDAP service mounts it whether or not Metabase runs; `prepare-metabase.py` only reads it.

  It stages the container mounts and writes `.runtime/container-mounts/metabase.env` (0600). It never prints values.
- **`infra/metabase/bootstrap-metabase.py`**: idempotent, run from the host against `127.0.0.1:${METABASE_HOST_PORT}`:
  1. first-run setup with the break-glass admin `metabase-admin`;
  2. the LDAP settings (FR-1.4), with password sign-in kept for the break-glass admin only;
  3. the platform API key (stored in `.runtime/credentials/metabase-api-key`, mounted into the sync);
  4. the connections: one per product and environment, with the community driver's catalog and database properties, verified TLS, and the BI user's password;
  5. the "All Users" group gets no data access on any connection (Metabase grants new databases to it by default).
- **`scripts/lakehouse.sh`**:
  - `start-metabase`:
    1. checks that StarRocks is enabled and the FE, LDAP and Keycloak are healthy;
    2. runs `prepare-runtime.py` and `prepare-metabase.py`;
    3. bootstraps the realm (the `metabase-sync` client) and LDAP (the `cn=metabase` bind);
    4. runs `bootstrap-starrocks.py --skip-smoke` (the BI roles, with every product's roles and grants; `--runtime-only` manages no roles) and `reconcile-starrocks-users.py --create-bi` (the BI users);
    5. `up --build -d metabase metabase-db`, then waits for health;
    6. runs `bootstrap-metabase.py`;
    7. runs the first sync cycle in the foreground (`run --rm metabase-sync python -m metabase_sync --once`), then starts `metabase-sync`.
  - `stop-metabase`, `metabase-status [--sync-now]` (services, last sync time and result, counts of applied and skipped items; the state is read from the sync's volume by a throwaway container, formatted by `scripts/operations/metabase-sync-status.py`).
  - `stop` stops the module before StarRocks and LDAP. `reset` removes its volumes, networks and secrets.

### C5: Identity additions (`infra/keycloak/`, `infra/ldap/`)
- **Keycloak**: a confidential client `metabase-sync` with a service account holding `realm-management` roles `view-users` and `query-groups` only. It is added to `realm-contract.json` and created by `bootstrap-realm.py --metabase-sync-secret-file`, and is narrower than the reconcilers' `admin`.
- **LDAP**: a service entry `cn=metabase,ou=services`, seeded by the entrypoint (and added to directories seeded before it) with the password from `ldap-metabase-password`, refreshed at every start.
  - Access: read on `ou=people` (`uid`, `mail`, `cn`, `givenName`, `sn`), no access to `userPassword` beyond the existing anonymous `auth`, and nothing else.
  - Metabase uses it to find the person before binding as them.

## Interfaces
| From | To | Interface | Identity |
|---|---|---|---|
| Browser | Metabase | HTTP, loopback | LDAP username and password (person); break-glass admin |
| Metabase | StarRocks FE | MySQL protocol over TLS (verify-full), `starrocks-bi` network | `srv-<product>-bi[-uat]`, native password |
| Metabase | LDAP | LDAPS `ldap:636` | `cn=metabase` for search, then the person |
| metabase-sync | Metabase | REST `/api/...` | API key (admin group) |
| metabase-sync | Keycloak | Admin REST (read groups and members) | client `metabase-sync` service account |
| metabase-sync | Git hosts | HTTPS, anonymous | none |
| bootstrap-metabase.py | Metabase | REST | break-glass admin (session) |

Metabase API endpoints (confirmed in the trial, `inception/trial/trial-findings.md` M-1 to M-12):
- setup: `POST /api/setup`;
- LDAP: `PUT /api/ldap/settings`; other settings: `PUT /api/setting/:key`;
- API keys: `POST /api/api-key`;
- databases: `POST`/`PUT /api/database`, `POST /api/database/:id/sync_schema`, `GET /api/database/:id/metadata`;
- metadata: `PUT /api/table/:id`, `PUT /api/field/:id` (`display_name`, `description`, `semantic_type`, `visibility_type`, `fk_target_field_id`);
- metrics: cards of type `metric`, `POST`/`PUT /api/card`;
- groups and permissions: `POST /api/permissions/group`, `GET`/`PUT /api/permissions/graph` and `/api/collection/graph` (with `revision`), `GET`/`POST /api/permissions/membership`, `DELETE /api/permissions/membership/:id`;
- users: `GET /api/user`, `PUT /api/user/:id` (`is_superuser` for platform admins).

## Flows
1. **Start**: `start-metabase` runs C4's steps 1 to 7. A failure stops the command with a message and leaves the other modules running.
2. **Sign-in**: the person opens `http://127.0.0.1:3000` and signs in with their LDAP username and password.
   - Metabase searches with `cn=metabase`, then binds as the person.
   - On first sign-in it creates the Metabase user (the email from LDAP).
   - The next sync cycle, or one started by `metabase-status --sync-now`, adds the user to their derived groups.
3. **Sync cycle**:
   1. Refresh the model copies (uat and prod branches).
   2. Validate and rewrite the models per environment.
   3. Reconcile the managed groups and the data permissions from the access matrix.
   4. Reconcile memberships from Keycloak.
   5. For each connection: re-sync its schema, then plan and apply table, field and metric metadata.
   6. Write the status.

   Errors are isolated per product and per connection.
4. **Stop**: `stop-metabase` stops the three services. Data stays in the volumes.

## Decisions (with rationale)
| # | Decision | Rationale |
|---|---|---|
| D-1 | BI users log in only from the `starrocks-bi` subnet | A leaked password can't be used from DBeaver or any other host; same pattern as the agent logins |
| D-2 | BI roles per product and environment, rather than reusing product roles | Product roles span environments (a developer reads prod and uat); a connection must see exactly one environment |
| D-3 | A dedicated Keycloak client with `view-users` and `query-groups` | Narrower than the reconcilers' `admin` (a known limit not repeated) |
| D-4 | A dedicated LDAP bind `cn=metabase` with read-only access to people | Metabase's LDAP sign-in needs to search; anonymous search is refused, and Keycloak's bind can write |
| D-5 | Connections set at bootstrap, metadata and access in the sync | Connections need the service-user passwords, which stay with the host bootstrap; the sync needs only the API key |
| D-6 | The Ossie code as an installed shared package | One parser and one environment rewrite for the agent and Metabase |
| D-7 | Group memberships set by the sync | OSS has no Keycloak group sync, and the groups aren't in LDAP |
| D-8 | "All Users" gets no data access | Metabase's default would grant every signed-in person every new connection |

## Trial (Code Generation step 1) and gate
The trial checks:
1. T-10: implicit joins along foreign keys (the driver declares `:foreign-keys false`);
2. the endpoints above, in v0.65.6, including metric cards and API keys in OSS;
3. memberships for LDAP-created users, and whether an LDAP sign-in resets them;
4. the `-- Metabase:: userID` remark in StarRocks' audit log;
5. memory with Postgres;
6. `_FILE` secrets support;
7. the LDAP CA trust method.

**Gate**: if the metric API or API keys aren't available in OSS, or T-10 fails, the design changes (metrics as saved questions; relationships documented only) are presented before continuing.

## Requirement traceability
| Requirement | Design |
|---|---|
| FR-1 module on demand | C1, C4 (`start-metabase`, `stop-metabase`, `metabase-status`, `stop`, `reset`) |
| FR-1.4 LDAP sign-in | C1 configuration, C4 bootstrap step 2, C5 LDAP bind, D-4 |
| FR-1.5 driver | C1 image (vendored jar and SHA-256), the vulnerability scan list |
| FR-2 connections and identities | C3, C4 bootstrap step 4, D-1, D-2 |
| FR-3 groups and permissions | C2 `access.py`, `keycloak_groups.py`, C5 Keycloak client, D-3, D-7, D-8 |
| FR-4 model sync | C2 `mapping.py`, `planner.py`, `apply.py`, `cycle.py`, D-6 |
| FR-5 docs | Code Generation docs step |
| NFR-1 secrets | C4 `prepare-metabase.py`, env file (0600), API key file |
| NFR-2 network | C1 networks, D-1 |
| NFR-3 data exposure | D-1, D-2, D-8, `access.py` invariant |
| NFR-4 memory | C1 limits (about 2 GiB in total), measured in the trial and in Build and Test |
| NFR-5 tests | PBT on `access.py`, `mapping.py`, `planner.py`; contract tests on Compose, the scripts and the realm contract |
