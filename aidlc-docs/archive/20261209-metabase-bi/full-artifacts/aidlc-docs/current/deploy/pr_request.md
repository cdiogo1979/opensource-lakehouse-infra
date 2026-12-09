# Add the Metabase BI module

## Problem
The data products describe their tables, joins and metrics in semantic model files (Apache Ossie, `semantic_models/`). The LibreChat data agent uses them, but people who want charts and dashboards had no BI tool. That tool should use the same models, the same access levels and the same sign-in as the rest of the platform. Like the LibreChat module, it must start and stop on its own.

## Solution
A new optional module, `compose.metabase.yml` (profile `metabase`), with three services:
- **`metabase`**: Metabase OSS 0.65.6 with the community StarRocks driver (v1.2.0, checksum pinned). People sign in through LDAP with their usual username and password.
- **`metabase-db`**: Postgres, Metabase's application database.
- **`metabase-sync`**: a new platform service. Every 15 minutes it reconciles groups, collections, permissions and memberships with the product files and Keycloak groups. It also turns each product's semantic models, from the uat and prod branches, into table and field metadata, foreign keys and metric cards. Parsing and the uat rewrite reuse the agent's `semantic_models_mcp` code.

Key decisions:
- **Query identity**: one connection per product and environment, `<product> (prod|uat)`. Each queries StarRocks as a read-only BI user, `srv-<product>-bi[-uat]`, reachable only from the `starrocks-bi` subnet. Per-person StarRocks identity needs a paid Metabase feature.
- **Access**: groups `<product>-<role>` follow the product files' access levels; analysts get prod only. "All Users" can query no managed connection. Collections are closed per product and environment. `role-platform-admin` members are Metabase admins.
- **Lifecycle**: `scripts/lakehouse.sh start-metabase | stop-metabase | metabase-status [--sync-now]`. `start` never starts the module; `stop` stops it first.

## Main changes
- New:
  - `infra/metabase/`: image, entrypoint, bootstrap, driver plugin;
  - `infra/metabase/sync/`: the `metabase_sync` package and its image;
  - `compose.metabase.yml`;
  - `scripts/setup/prepare-metabase.py`, `scripts/operations/metabase-sync-status.py`, `scripts/verify/metabase-sync-tests.sh`.
- StarRocks: network `starrocks-bi`, and the BI roles and users in `reconcile-starrocks-users.py` and `starrocks_common.py`.
- Identity:
  - LDAP gets a `cn=metabase` entry with read access to people's sign-in attributes;
  - Keycloak gets a `metabase-sync` client-credentials client (view users and query groups only);
  - a network `metabase-identity` connects both to the module.
- `scripts/lakehouse.sh` commands; `.env.example` (`STARROCKS_BI_SUBNET`, `METABASE_HOST_PORT`); `reset-lakehouse.py` lists; the vulnerability-scan image list.
- Docs: new `docs/reference/metabase.md`, plus the README, components, security, identity, scripts, limitations, operations, data products, StarRocks and journeys pages. `docs/future-work.md` records the Metabase Models follow-up.
- Canonical knowledge: `functional-design/metabase-bi.md`, plus updates to the application design and the access designs.

## Verification
- **Live run** on 2026-12-09, platform on this branch:
  - LDAP sign-in for four personas; a wrong password is refused.
  - Each role sees only its connections, and queries run as the matching BI user.
  - The sync created table and field metadata and 92 metric cards per environment (20 tpch, 72 audit). Five tpch cards were checked against the same SQL run directly in StarRocks, and they match exactly.
  - Repeated sync cycles and bootstrap runs change nothing.
  - The module stops and starts on its own.
  - Memory is within limits (Metabase 1.27 of 1.76 GiB).
- **Build and Test fixes**:
  - network `metabase-web` for the published port, with no outbound NAT;
  - a retry when a connection create is refused;
  - permission and LDAP checks that read Metabase's omitted defaults;
  - a lock so sync cycles don't overlap;
  - the sample database removed.
- **Tests**:
  - host suite: 1150 passed, 6 skipped, 2 failures outside this change, listed in `construction/build-and-test/build-and-test-summary.md`;
  - in the images: 135 (`metabase-sync`) and 49 (`semantic-models-mcp`) passed.
- **Not checked live**: the `-- Metabase:: userID` comment in the StarRocks audit log, which reaches the audit product hourly.

## Deployment
Ordered steps are required: see `deploy_instructions.md`.

## Risks and limitations
- **Shared identity in StarRocks**: StarRocks sees the BI service user per product and environment, not the person; the person appears only in the statement comment.
- **OSS limits**:
  - the password sign-in can't be turned off;
  - LDAP users have no password reset in Metabase;
  - a question saved in a collection someone can see can be opened without access to its connection, so closed collections are what keep groups apart.
- **What the sync skips**: composite relationships and keys, computed fields and metrics outside the supported SQL patterns. `metabase-status` lists each skip; today there are 8, all composite relationships.
- **Follow-up**: the sync creates no Metabase Models (Browse → Models is empty). Models per dataset, and joined Models for composite relationships, are recorded in `docs/future-work.md`.
- **Upgrade restart**: the first `start-metabase` after the merge recreates LDAP, Keycloak and the StarRocks FE once, so sign-ins and queries pause for about a minute.
- **Unrelated finding**: Hypothesis found that `lakehouse_starrocks` crashes with a ValueError on a port such as `'¹'` instead of refusing it cleanly. That code predates this change; it needs its own fix.
