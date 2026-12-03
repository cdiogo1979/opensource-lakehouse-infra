# Observability

Reference for platform admins and for the audit data product's developers: everything the platform records about itself, how long it keeps it, who can read it, how the records connect, and how to use them to investigate a problem. Back to the [README](../../README.md). The task-ordered view: the [platform admin journey](../journeys/platform-admin.md).

The platform doesn't run a metrics, logging or tracing stack (that is [future work](../future-work.md#observability)). What it has instead:
- **audit and lineage capture**: every StarRocks statement, every Polaris catalog call and Iceberg scan or commit, every Airflow run, try and user action, and the table and column lineage of every Spark session, kept by the platform and loaded into tables by the **audit data product** (`opensource-lakehouse-audit-dp`), where they can be queried with SQL;
- **health and run hygiene**: container health, the `status` and `airflow-status` commands, Airflow task logs, and safeguards against stuck or duplicated runs.

## Signals

| Signal | What it holds | Where the platform keeps it | Kept | Read through | Loaded by the audit product into |
|---|---|---|---|---|---|
| StarRocks audit | Every statement (queries, slow queries, DDL, DML), logins and logouts, with user, database, state, time, rows and bytes ([StarRocks](starrocks.md#audit-capture)) | Staging table `starrocks_audit_db__.starrocks_audit_tbl__` (AuditLoader plugin) | 7 days | `platform_sources.starrocks_audit` | `starrocks`: hourly at minute 20 |
| Polaris catalog events | A `BEFORE_` and `AFTER_` event per catalog call (tables, views, namespaces, grants, principals), with principal and request ID ([Polaris](polaris.md#audit-capture)) | Polaris's database, views `audit_export.*` behind the StarRocks catalog `polaris_audit` | 30 days | `platform_sources.polaris_audit` | `polaris`: hourly at minute 50 |
| Iceberg scan and commit reports | What every Spark scan read (table, snapshot, filter, columns, files, bytes) and every commit wrote (operation, files and records added and removed), with the Spark application ID | Polaris's database, same views | 30 days | `platform_sources.polaris_audit` | `polaris` |
| Airflow runs, tries and audit log | Every DAG run and task try of every product's workflows (state, times, trigger, arguments as triggered), and Airflow's audit log (task state changes, CLI and UI/API actions by user) ([Airflow](airflow.md#audit-exposure)) | Airflow's database, views `audit_export.*` behind the StarRocks catalog `airflow_audit` | Airflow keeps its rows | `platform_sources.airflow_audit` | `airflow`: hourly at minute 35 |
| Spark lineage | OpenLineage events of every Spark session: runs, the tables read and written, column lineage, the Airflow task that ran it, the Spark application ID ([Spark lineage](spark-lineage.md)) | Bucket `lakehouse-lineage` in RustFS, one JSON per event | 30 days | `platform_sources.spark_lineage` (read-only S3 key) | `lineage`: hourly at minute 5 |
| Airflow task logs | Each task attempt's log, with the Spark output (redacted) | Volume `airflow-logs` | 30 days (`airflow-log-cleanup`) | The Airflow UI | — |
| Service logs and health | Each container's own log and health check | Docker | Docker's log rotation | `docker logs`, `status`, `airflow-status` | — |

Every audit product environment (prod, uat, dev) loads the same platform-wide records into its own namespace: use the catalog, product and environment columns to tell production activity from uat or dev. The records are sensitive (statement text, user names, run arguments): only the roles a product file grants through `platform_sources` read the sources, and the audit product shows analysts only masked views ([Data products](data-products.md#platform-sources)).

## How the records connect

| Key | Where it appears | Joins |
|---|---|---|
| Spark application ID (`local-…`) | Lineage events (`spark_applicationDetails.applicationId`); Polaris scan and commit reports (`app-id`) | A Spark run's lineage with the scans and commits it made |
| Airflow DAG and task (`<dag_id>.<task_id>`) | Lineage events (`parent.root`, the root job); each submit task's `LAKEHOUSE_JOB_NAME`, which the audit product writes as `copy_task`; Airflow task tries | A Spark run, or a row an audit job copied, with the Airflow task attempt |
| Lineage run folder (`<product>/<env>/<day>/<root-run-id>/`) | Object keys in `lakehouse-lineage` | Every event of one Airflow task attempt or Jupyter session |
| Principal | StarRocks `user`; Polaris `principal`; Airflow triggering user and audit log owner | One person's or service's activity across engines (`srv-<product>-writer` is a product's writer, `service-account-…` a platform client) |
| Table (`catalog.namespace.table`) | StarRocks statements (referenced tables), Polaris events and reports, lineage datasets | Who read or changed a table, from which engine and job |
| Iceberg snapshot ID | Polaris commit reports; lineage datasets (`version`) | The commit a lineage write produced |
| Run container (`lakehouse-local.dag-id`, `run-id` labels) | Docker | The Spark container of an Airflow run |

The audit product's README shows these joins as SQL.

## Health and status

`./scripts/lakehouse.sh status`:

| Line | Meaning | When to act |
|---|---|---|
| `<service>  healthy` (keycloak, polaris, rustfs, ldap, jupyterhub, jenkins, starrocks…) | The container's health check | Anything other than `healthy` or `running` |
| `reconciler  running (healthy)` | The scheduled group reconciler | Not running: `start` |
| `audit-purge  running (healthy)` | The service that deletes Polaris audit rows older than 30 days | Not running: Polaris audit grows unbounded |
| `rustfs-auth  <n> credential refusal(s) in the last hour` | RustFS refused a signed request (`ExpiredToken`, `InvalidAccessKeyId`, `AccessDenied`) | Above 0 for new requests: see [Failures after the machine slept](#failures-after-the-machine-slept) |
| `lineage  bucket lakehouse-lineage present, versioning on, <n> event(s) in the last hour, oldest <d> days` | Spark lineage storage | Bucket missing or versioning off: `start`; oldest above 30 days: the lifecycle rule isn't running |
| `audit capture: plugin INSTALLED; newest row <n> min ago` | StarRocks audit capture | Plugin missing, or no new row while StarRocks is in use |
| `polaris-audit` / `airflow-audit  catalog … present` | The StarRocks catalogs the audit product reads | Missing: `start` (Polaris) or `start-airflow` (Airflow) |

`./scripts/lakehouse.sh airflow-status` adds Airflow's services, `audit-export  views 4/4` (the Airflow audit views; fewer during `start-airflow`), and `spark-run-containers  <n> (<m> older than 24h)` (run containers; an old one is a leftover, removed by the next run).

## Investigating common problems

### Slow, retried or killed runs
- **Symptom**: a run takes far longer than usual; tasks show "Server indicated the task shouldn't be running anymore"; the Airflow UI stops responding for minutes.
- **Cause seen**: several runs starting together starve the machine (each Spark run container uses up to `LAKEHOUSE_SPARK_RUN_CPUS`, default 2); the Airflow API server stalls, tasks miss their heartbeats and are retried.
- **Check**: the API server's log for gaps (`docker logs lakehouse-local-airflow-api-server-1`); `docker stats`; the task's log for which attempt was killed.
- **Safeguards**: a killed attempt's `spark-submit` is stopped with it, and every new attempt first stops a copy left by an earlier one ([Airflow](airflow.md#runs-and-the-writer)), so two copies never write the same checkpoint (`CONCURRENT_STREAM_LOG_UPDATE`). Spread schedules and lower `LAKEHOUSE_SPARK_RUN_CPUS` if it recurs.

### Failures after the machine slept
- **Symptom**: runs fail in `loadTable` or `tableExists` with `The provided token has expired` or `The Access Key Id you provided does not exist`; `rustfs-auth` above 0.
- **Cause**: Polaris caches each table's short-lived RustFS credentials for up to 10 minutes and keeps serving ones RustFS expired while the host slept.
- **Fix**: `docker restart lakehouse-local-polaris-1`; if refusals continue, `./scripts/lakehouse.sh start`. The audit product catches up from its checkpoints and watermarks within the sources' retention ([Known limitations](limitations.md)).

### RustFS slow or refusing requests under load
- **Symptom**: RustFS logs `GetObject request timed out while waiting for disk permit` or `RequestTimeTooSkewed`; Spark writes stall for minutes.
- **Cause seen**: too many concurrent runs (see above); a request queued longer than its signature's 15 minutes is refused as skewed.
- **Check**: `docker logs --since 1h lakehouse-local-rustfs-1 | grep -E 'disk permit|TooSkewed'`.

### Lineage missing, partial or too large
- **No events for a run**: no write key was staged for the product environment (the task log warns; `status` shows the events of the last hour). Keys are staged by `start` and the product scripts.
- **A source table missing from a write's inputs**: the job built its DataFrame from collected rows (`createDataFrame`), or cached the micro-batch (`persist()`), which keeps column lineage but drops the table from the inputs ([Spark lineage](spark-lineage.md)).
- **Very large events**: a Spark file stream lists every file it reads as an input. For the lineage bucket itself (the audit product's lineage bronze), the platform's transformer merges them into one input per product and environment; any other job reading many files writes events that grow with them.

### Audit views stale
StarRocks materialized views refresh on their own schedule (`REFRESH ASYNC START(…) EVERY …`): a `START` in the future means no scheduled refresh until then. Check `SELECT TABLE_SCHEMA, TABLE_NAME, IS_ACTIVE, LAST_REFRESH_STATE, LAST_REFRESH_FINISHED_TIME FROM information_schema.materialized_views` ([StarRocks](starrocks.md)).

## Where it goes next
A metrics, dashboards, alerts, central logs and traces stack is [future work](../future-work.md#observability); the records above stay the platform's audit trail either way.
