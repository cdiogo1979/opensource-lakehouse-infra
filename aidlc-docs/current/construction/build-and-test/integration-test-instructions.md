# Integration Test Instructions (live)

The setup is the Build steps in `build-instructions.md`. Scenarios run in a browser at http://127.0.0.1:3000 and with `scripts/lakehouse.sh metabase-status`.

## Scenarios
1. **Sign-in**: a realm user (for example `joe-developer`) signs in with their LDAP username and password; a wrong password is refused.
2. **Groups and memberships**: the user is in the `<product>-<role>` groups of their Keycloak groups; a `role-platform-admin` member is a Metabase admin.
3. **Connections**: the user can query the connections their role reads (`default (prod)`, `default (uat)` for a developer; prod only for an analyst) and no other. A native query runs; the StarRocks audit log shows the BI user `srv-<product>-bi[-uat]` and the `-- Metabase:: userID` comment.
4. **Isolation**: a BI user can't read another product's or environment's tables (`SHOW GRANTS`, a cross-namespace query fails); "All Users" has no data access to the managed connections.
5. **Models**: tables and fields have the model descriptions and display names; FKs are set; the `<env> metrics` collections hold the metric cards, and a metric question runs and matches its SQL; `metabase-status` lists the skips with reasons.
6. **Idempotence**: `metabase-status --sync-now` twice: the second cycle reports no changes.
7. **Start and stop**: `stop-metabase` stops only the three module services; `start-metabase` brings them back with questions and dashboards kept; `stop` stops the module before StarRocks.
8. **Memory**: `docker stats` under use stays within the limits (1800m, 256m, 192m).
