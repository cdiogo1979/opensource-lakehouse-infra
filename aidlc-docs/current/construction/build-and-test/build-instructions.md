# Build Instructions: Metabase BI

## Prerequisites
- The platform runs with StarRocks enabled (`.env`); LDAP, Keycloak and the StarRocks FE are healthy.
- Docker can resolve the Alpine package server inside containers: the Metabase image runs `apk upgrade`. Check with `docker run --rm alpine:3.22 apk update`. On 2026-12-09 Docker's resolver failed AAAA lookups and this failed until Docker was restarted.
- The `python3` on `PATH` has PyYAML (the setup scripts import it). Don't put all of `/usr/bin` first: its LibreSSL `openssl` breaks the TLS checks.
- About 2.2 GiB free for the module (Metabase 1800m, its Postgres 256m, the sync 192m).

## Build steps
1. `scripts/lakehouse.sh start` (core and StarRocks; the first start after the upgrade recreates LDAP, Keycloak and the FE so they join `metabase-identity` and `starrocks-bi`).
2. `scripts/lakehouse.sh start-metabase`, which:
   - runs `prepare-runtime.py` and `prepare-metabase.py` (secrets, `metabase.env`);
   - runs `bootstrap-realm.py --metabase-sync-secret-file` (client `metabase-sync`);
   - runs `bootstrap-starrocks.py --skip-smoke` (BI roles) and `reconcile-starrocks-users.py --create-bi` (BI users);
   - builds `local/lakehouse-metabase:v0.65.6` and `local/lakehouse-metabase-sync:1.0.0`, and starts `metabase-db` and `metabase`;
   - runs `bootstrap-metabase.py` (setup, LDAP, API key, connections, closed "All Users");
   - runs one sync cycle in the foreground, then starts `metabase-sync`.

## Verify the build
- The command ends with Metabase ready at http://127.0.0.1:3000.
- `scripts/lakehouse.sh metabase-status` shows the three services healthy and a last cycle without errors.
- The Metabase log shows the StarRocks driver loaded (`starrocks`) and no LDAP errors.

## Troubleshooting
- **`apk upgrade` fails with exit 99**: container DNS; restart Docker and check with `docker run --rm alpine:3.22 apk update`.
- **`sha256sum -c` fails**: the vendored driver doesn't match `infra/metabase/plugins/SHA256SUMS`.
- **A connection fails with an authentication error**: the BI user is missing; run `reconcile-starrocks-users.py --create-bi`.
