# Build and Test Summary: `openmetadata`

## Build status
- No platform image is built; four upstream images pinned by digest.
- Compose config over all modules: valid. `bash -n scripts/lakehouse.sh`: valid. Docs links: clean.

## Test execution
| Kind | Status |
|---|---|
| Unit and property tests (`tests/openmetadata`, after the live fixes and the 2026-12-18 changes) | 51 passed |
| Host suite (`python3 -m pytest -q tests`, PyYAML shim on `PATH`) | 1251 passed, 7 skipped; `tests/jupyterhub/test_unit2_token_broker.py` not collected (no JupyterHub in the test environment; untouched) |
| Trial on live OpenMetadata 2.1.1 (Code Generation step 1) | T-1 to T-9 passed (`../openmetadata/trial/trial-findings.md`) |
| Integration (live run on the platform, 2026-12-17/18) | Run `manual__2026-12-17T23:45:19` succeeded: every task, Metabase skipped (not running); StarRocks FE peak 1.62 GiB, no restarts. Details below |
| Performance | Memory measured in the trial (T-9): 2.77 GiB idle, 1.5 GiB per ingestion task |
| Security | Secret search over the changes: none; secrets only in 0600 files and read-only mounts |

## Live run (2026-12-17/18)
Deployed from the worktree (`.runtime` linked to the main checkout's). JupyterHub and Jenkins were stopped by the user to free memory; Metabase and LibreChat were not running.

| Scenario | Result |
|---|---|
| 1 Start | Pass after fix 1 |
| 2 StarRocks metadata | Pass: 58 tables per environment (40 Iceberg, 18 MVs), only the products' namespaces and MV databases |
| 3 Airflow | Pass: 37 DAGs; only the platform DAG has no product domain |
| 4 Metabase | Deferred (user: skip Metabase); the task skips (exit 3) when Metabase is stopped: pass |
| 5 Access | Pass after fix 3: domains, teams with Keycloak members, admins, owner team, editor role, tags |
| 6 Data values | Pass (policies): `default-analyst` has `default-values-prod` only (its uat access is none); owner and developer both environments |
| 7 Profiler and samples | Pass after fixes 4 to 6: profiles in both catalogs; 20 sample rows on all 116 tables |
| 8 Lineage | Pass: 25 Spark lineage edges in prod; rerun idempotent |
| 9 Sign-in | Not run (needs a browser) |
| 10 Logs | Pass: task output redacted; one leak found and fixed outside the DAG (fix 1) |
| 11 Stop | Not run; the DAG was paused again after the run |

Fixes made during the run:
1. `ensure-broker-viewer.py`: a second Viewer reused the broker's email (unique constraint); Airflow's structured logger echoed the password hash past the Python redirect. Email per user; fds 1 and 2 silenced; the password was rotated.
2. `openmetadata-status.py`: `is_paused` is the string "False" in the CLI's JSON.
3. Access: OpenMetadata 2.1's rule "Multiple Users or Single Team Ownership" refuses two owning teams (400). The owner team owns; developers edit through `<product>-editor`.
4. Each catalog workflow in its own spawned process (`workflows.py`): OpenMetadata caches engines by URL, so the second catalog's workflow kept the first's `SET CATALOG`.
5. An exact `databaseFilterPattern` per catalog: the profiler walks the service's tables in OpenMetadata, which hold both catalogs.
6. Profiler `threadCount` 1: with five threads and the audit product's hourly runs, the StarRocks FE (3 GiB limit) was OOM-killed three times (22:21, 22:41, 23:01) and stayed down until restarted at 23:33; the audit product's 23:20 `starrocks_audit` runs failed meanwhile (Keycloak timed out under load). With one thread the FE peaked at 1.46 GiB (uat profiler alone) and 1.62 GiB (full run).
7. DAG: a task Airflow killed (heartbeats lost while the VM was overloaded) left its container running beside the next task; leftover sync containers are now removed at task start and on SIGTERM.
8. Lineage: StarRocks login retried 3 times; the error shows the MySQL code.

Found in the first run and changed on 2026-12-18 (user: "yes, add both and run the sync again"; BR-2.7, BR-2.8, BR-8.2):
- View and MV lineage: `starrocks_lineage_<env>` (`starrocks-lineage` source, `processViewLineage`, incremental, query-log lineage off). Trial run on uat, then the DAG: all 18 MVs per environment have their upstream tables with column lineage (source `ViewLineage`), e.g. `mv_tpch_current` from seven tpch tables. No fallback needed: the parser handles StarRocks' `CREATE MATERIALIZED VIEW` (sqlglot falls back on two). Its connection test logs an expected ERROR (no access to the StarRocks audit log). The SQL parsers' loggers set to ERROR (10,500 log lines for 18 MVs before).
- Incremental data values (`freshness.py`): samples and profiler read only tables written after their latest profile (Iceberg `$snapshots`, MV last refresh), never profiled, or profiled more than 7 days ago; samples run before the profiler.

Second live run (2026-12-18), two DAG runs back to back:
| Run | Result |
|---|---|
| `scheduled__2026-12-18T03:00` (created on unpause), 10:07 to 10:35 | Success (Metabase skipped; `starrocks_samples_prod` on its retry). Re-profiled per environment: 22 of 40 Iceberg tables (the audit product's hourly tables), 15 (prod) and 13 (uat) of 18 MVs; tpch and other unchanged tables kept |
| `manual__2026-12-18T10:07`, 10:35 to 10:41 | Success; samples 13 to 18 s, profiler about 1.5 min per environment (5 min in the first run); a samples trial right after found nothing changed and skipped (exit 3) |

Two more fixes from this run:
9. A workflow with failed records counted as success (uat samples at 77% while the FE restarted): any failed record now fails the task (entity name only in the message).
10. The task log keeps only the output's tail, which lost the selection line: the tables read are logged again at the end.

StarRocks FE: OOM-killed at 07:45 (sync paused; overlapping audit runs `lineage_audit`, `starrocks_audit`, `airflow_audit`) and stayed down after its three restarts (started again at 10:03; every audit run from 07:50 to 09:50 failed), and again at 10:23 during `starrocks_samples_uat` with audit runs (restarted by Docker). The FE container's memory, not the sync alone, is the limit: a platform finding outside this intent.

## Overall status
Integration passed on the platform (two live runs), with Metabase and browser sign-in not covered.
