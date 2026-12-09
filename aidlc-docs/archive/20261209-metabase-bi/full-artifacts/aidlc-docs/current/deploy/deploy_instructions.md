# Deploy Instructions: Metabase BI

Every step is manual and runs on the platform host, from the repository root, with the `python3` that `scripts/lakehouse.sh start` already uses (PyYAML installed).

1. **Merge.**
   - **Prerequisites**: this PR is approved.
   - **Execution**:
     1. Merge the PR on GitHub.
     2. Stop the platform with `scripts/lakehouse.sh stop`.
     3. In the main checkout, run `git switch main && git pull`. Don't switch branches while the platform runs: the single-file mounts break.
   - **Validation**: `git log -1` shows the merge.
   - **On this machine**: the main checkout is already on `metabase-bi` and running it. After the merge, stop the platform before switching to `main`.
2. **Start the platform.**
   - **Execution**: `scripts/lakehouse.sh start`.
   - **Validation**: "StarRocks is ready".
3. **Start the module.**
   - **Execution**: `scripts/lakehouse.sh start-metabase`. This step:
     - creates the module's secrets, the Keycloak client `metabase-sync`, and the StarRocks BI roles and users;
     - builds the images the first time;
     - recreates LDAP, Keycloak and the StarRocks FE once, so they join the module's networks;
     - sets up Metabase and runs the first sync cycle.
   - **Validation**: "Metabase is ready at http://127.0.0.1:3000". `scripts/lakehouse.sh metabase-status` shows the services healthy and the last cycle `ok`; the 8 composite-relationship skips are expected.
   - **Failure handling**:
     - If the bootstrap stops on a connection create, check that the BI users can sign in (`metabase.md`, Troubleshooting), then run `start-metabase` again; it is idempotent.
     - If the sync is `partial`, `metabase-status` lists the errors, and the next cycle retries.
4. **Smoke test.**
   - **Execution**: sign in at http://127.0.0.1:3000 as an analyst and open `default` → `prod metrics`, then start a question from a metric.
   - **Validation**: the analyst sees only `default (prod)`, and the metric returns a value.
5. **Rollback.**
   - **Remove the module from use**: `scripts/lakehouse.sh stop-metabase`.
   - **Remove the changes**: revert the merge, then restart the platform. This removes the networks and the module's configuration.
   - **Left behind, with no script to remove them**:
     - the StarRocks BI users and roles: they are read-only and can sign in only from the BI subnet; remove each with `DROP USER` and `DROP ROLE`;
     - the Keycloak client `metabase-sync`: remove it in the Keycloak admin console;
     - the module's volumes: `docker volume rm` the `metabase-*` volumes.
