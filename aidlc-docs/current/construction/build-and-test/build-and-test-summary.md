# Build and Test Summary — `airflow-audit-exposure`

## Unit and contract tests
`python3 -m pytest -q tests --ignore=tests/jupyterhub/test_unit2_token_broker.py --deselect tests/workload_env/test_lakehouse_starrocks.py::test_settings_are_complete_or_refused_without_echoing_values`: **808 passed, 3 skipped**.
- The deselected case is an existing Hypothesis finding in `lakehouse_starrocks` (`"¹"` passes `isdigit()` and fails `int()`), unrelated to this intent; follow-up.
- `tornado` file: unaffected, as before.

## Static checks
- flake8 (long lines excluded) clean on the changed Python.
- `sh -n` / `bash -n` clean.
- `docker compose config` valid with and without the StarRocks module.

## SQL on a schema copy (throwaway container)
The export SQL was applied to a schema-only copy of the live Airflow database:
- it is idempotent, and the columns and types match AD-1;
- the reader's rights are as designed;
- `drop` unblocks a column change, and the role survives it.

## Live checks (2026-11-30)
| Id | Check | Result |
|---|---|---|
| I-0 | `lakehouse.sh start` | exit 0. Airflow DB certificates `created`; `polaris_audit` **unchanged** (AR-9 live); `airflow_audit` `created`; 51 grants applied |
| I-1 | `start-airflow` order | exit 0. `drop` ran before the services, `apply` after the migration; bundles verified |
| I-2 | `airflow-postgres` | `ssl=on`, TLSv1.2 minimum; networks `airflow-internal`, `airflow-audit`; 4 views |
| I-3 | Network `airflow-audit` | internal; members exactly `starrocks-fe`, `starrocks-be`, `airflow-postgres` |
| I-4 | Reader, `verify-full` | connects and reads `airflow_dag_runs` (272 rows) |
| I-5 | Reader without TLS | rejected by `pg_hba` ("no encryption") |
| I-6 | Reader on `public.dag_run` | permission denied |
| I-7 | Reader `CREATE TABLE` | refused (read-only transaction) |
| I-8 | Reader on another database | rejected by `pg_hba` |
| I-9 | Wrong CA (polaris-db's) | certificate verify failed |
| I-10 | File modes | reader password, pgpass, keys 0600; CA 0644 |
| I-11 | StarRocks `SHOW TABLES` / `DESC` | four tables. Types: timestamps `DATETIME`, `*_ms` `BIGINT`, `conf` and uuids `VARCHAR`, `duration` `DOUBLE`, ints `INT` |
| I-12 | Counts through the catalog | runs 272, task instances 2261, history 183, log 5136; timestamps in UTC (run of 13:20Z reads `13:20:00`) |
| I-13 | Grants | `role_audit_writer`: `USAGE ON CATALOG airflow_audit` and `SELECT ON ALL TABLES IN DATABASE audit_export`; analyst and other products: none |
| I-14 | `polaris_audit` | still readable (24694 events) |
| I-15 | Status | `status`: `polaris-audit catalog polaris_audit present`, `airflow-audit catalog airflow_audit present`; `airflow-status`: `audit-export views 4/4` |
| I-16 | Audit product loads after the change | `polaris_audit` main and uat at 13:50: success |

## Incident found during Build and Test (not caused by this intent's code)
- **Symptom**: every audit product run from 09:50 to 13:20Z failed at `create_cluster` (StarRocks and Polaris loads, main and uat). The `polaris-audit-purge` service failed every hour from about 09:40 ("audit-purge.sql: No such file or directory").
- **Cause**: branch switches in this repository on 2026-11-30 between 09:27 and 09:56Z, during the previous intents' closure. A checkout to the old main and back replaced files that running containers bind-mount as single files, leaving those mounts broken; the known single-file mount limitation. A scan of every running container found broken mounts in:
  - `polaris-db` (`pg_hba.conf`, entrypoint);
  - `polaris-audit-purge` (`audit-purge.sh`, `.sql`);
  - `jupyterhub` (`data_products.py`).

  Airflow's own mounts had already been renewed when `start-airflow` recreated its containers at 13:37. The `create_cluster` logs were lost with that recreation (task logs aren't persisted), so the Airflow link is by timing and mechanism, not by log.
- **Fix**:
  - `start-airflow` (13:35–13:38) recreated Airflow; the 13:50 runs succeeded.
  - `docker restart` of `polaris-db` (healthy, TLS and access rules in place), `polaris-audit-purge` (purge succeeded at 13:52, 0 rows due) and `jupyterhub` (healthy), with no runs or Jupyter servers active.
  - A re-scan found no broken mount. Polaris catalogs list databases through StarRocks.
- **Prevention**: no branch switches in this repository while the platform runs (worktrees instead); recorded as a working rule.
- **Follow-ups (not in this intent)**:
  - seven idle `airflow-spark-run` containers (`sleep infinity`) left by earlier `starrocks_audit` runs;
  - Airflow task logs not persisted across container recreation;
  - the `lakehouse_starrocks` port-digit PBT finding.
