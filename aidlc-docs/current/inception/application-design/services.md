# Services — Polaris Audit Capture

## Start order (`scripts/lakehouse.sh start`, changes in bold)
1. `prepare-runtime.py` (now also K1 properties, K7 passwords); **`prepare-polaris-db-certificates.py`** (K4).
2. `up -d keycloak-db polaris-db rustfs ldap` — `polaris-db` with TLS (K5).
3. `polaris-schema-init` (unchanged).
4. `up -d keycloak polaris`; **`restart_polaris_if_changed`** (K2); wait healthy.
5. Keycloak realm bootstrap (unchanged; Polaris realm bootstrap creates Polaris's tables on a first run).
6. **`polaris-audit-export-init`** (K6): logins, schema, views. A failure is reported and stops the start, after Polaris is up (Polaris itself is not affected).
7. **`up -d polaris-audit-purge`** (K8).
8. StarRocks: certificates, FE and BE (now on network `polaris-audit` with `polaris-db`, the driver and CA mounted), bootstrap (**K10 verify, K11 catalog, K12 grants**).
9. Reconciler (unchanged).

`lakehouse.sh stop` stops `polaris-audit-purge` with the core services; `status` shows it (K13).

## Services
| Service | Kind | Network | Mounts (read-only) | Restart |
|---|---|---|---|---|
| `polaris-db` (changed) | Postgres 17.11 | `core`, `polaris-audit` (internal; the StarRocks FE and BE join it) | data volume (rw), entrypoint, `pg_hba.conf`, server cert and key | on-failure:3 |
| `polaris-audit-export-init` (new) | one-shot, profile `audit-export-init` | `core` | SQL, script, two password files, CA, owner pgpass | no |
| `polaris-audit-purge` (new) | loop | `core` | SQL, script, purge password, CA | unless-stopped |
| `starrocks-fe`, `starrocks-be` (changed) | — | unchanged | + driver directory, + `polaris-db-ca.crt` | unchanged |

## Upgrade procedure (Q2:A)
Before a Polaris image upgrade that migrates its schema: `DROP SCHEMA audit_export CASCADE` (documented command), upgrade, then `lakehouse.sh start` re-creates the views. If the views no longer match, the export bootstrap fails with the failing view named; Polaris keeps running, the audit product's bronze task fails visibly until the views are fixed.
