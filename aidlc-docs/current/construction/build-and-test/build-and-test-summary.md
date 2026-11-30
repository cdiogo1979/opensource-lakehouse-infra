# Build and Test Summary — Polaris Audit Capture

Intent `20261126-polaris-audit-capture`, branch `polaris-audit-capture` (commits `76508be`, `312e711`, and the Build and Test commit). Instructions: [build](build-instructions.md), [unit](unit-test-instructions.md), [integration](integration-test-instructions.md), [performance](performance-test-instructions.md), [security](security-test-instructions.md).

## Results
| Check | Result |
|---|---|
| Unit tests (`pytest`, host) | 764 passed, 3 skipped (broker tests need `tornado`, run in the image; unaffected) |
| `ruff --select E9,F`, `docs-links.py`, `bash -n`, `docker compose config` (all modules) | PASS (ruff: 4 pre-existing findings in untouched files) |
| I-1 `polaris-db` TLS | PASS: `ssl on`, `hba_file /opt/lakehouse/pg_hba.conf` |
| I-2 Polaris with the capture keys | PASS after fix 1 (below) |
| I-3 reader without TLS | PASS: `pg_hba.conf rejects … no encryption` |
| I-4 reader with `verify-full` | PASS: views readable (7,356 events at the time); `polaris_schema` denied |
| I-5 event filter | PASS: 774 events after the restart, no `CHECK_EXISTS_TABLE`, no `config_response` |
| I-6 catalog | PASS: `SHOW CREATE CATALOG` omits the password; 9,074 events read through StarRocks; names resolved |
| I-7 grants | PASS after fix 3: temporary developer user reads the views and is denied `polaris_schema`; temporary analyst user denied; both dropped |
| I-8 purge | PASS: `audit-purge` healthy; first run deleted 0 (no row older than 30 days) |
| I-9 Spark reports | PASS: `srv-audit-writer` commit reports (bronze appends 2026-11-26 19:25Z, silver merges 2026-11-27 10:50Z, `engine-name spark`) and scan reports; StarRocks also reports scans (`service-account-srv-starrocks`) |
| I-10 idempotence | PASS: second and third `start` clean; catalog `unchanged`; `polaris-db` kept its networks through the reconciler step |
| Security (SECURITY-01, -03, -06, -10, -12, -13, -15) | PASS; exceptions recorded: encryption at rest, Polaris's own DB connection unverified, no auth-failure alerting (platform-wide) |

## Fixes made during Build and Test (DOC-02)
1. **Event-type allowlist key**: `polaris.event-listener.<listener>.enabled-event-types` (the map is `@WithParentName`); the `listener-config.` prefix made Polaris refuse to start. **Outage**: Polaris down 2026-11-26 14:29–14:36Z.
2. **Network**: `polaris-db` on a dedicated internal network `polaris-audit` defined in `compose.core.yml`; the reconciler's core-only Compose command had recreated `polaris-db` without the StarRocks-file network.
3. **Grants**: a JDBC catalog needs `SELECT` as well as `USAGE`: `SELECT ON ALL TABLES IN DATABASE audit_export`.

## Incidents
- **Stale single-file mounts** (my `git stash` in the repository, ~14:50Z): Airflow scheduler and API server, JupyterHub and the reconciler read deleted copies of `data_products.py` / `starrocks_common.py`; the 15:20Z and 16:20Z `starrocks_audit` runs failed in `create_cluster`. Restarted the four containers (~17:28Z).
- **Stale storage credentials after the host slept** (pre-existing platform behavior, newly documented in `limitations.md`): from ~19:40Z, bronze runs of the audit tables failed in Polaris `loadTable` (`token has expired`, then `Access Key Id … does not exist`) while the smoke tables worked; restarting Polaris (2026-11-27 ~10:05Z) fixed it. The restart happened while two `starrocks_audit` Spark runs were active (they recovered; the following runs committed).
- **PyPI read timeout** on the first image build (rerun).

## Verdict
Verification complete for this intent's scope. Not verified here (by design): create/rename/drop events on a scratch table (event types are recorded by the allowlist; the audit product's own deploy will produce them), Jupyter user principals (expected: Keycloak usernames, as configured).
