# Airflow and the DAG factory

Reference: scheduled Spark workloads built from each product repository. Back to the [README](../../README.md).

## Start, stop, and sign in

- **Start and stop**: start it with `./scripts/lakehouse.sh start-airflow`. Use `airflow-status` and `stop-airflow` to check and stop it.
- **Sign-in**: the UI at <http://127.0.0.1:8085> uses Keycloak sign-in. Roles come from each product file's `apps.airflow`, read at every sign-in, and apply to the whole Airflow. The local FAB login is for recovery only and is limited to `AIRFLOW_ADMIN_USERNAME`.

## Audit exposure

All the platform's audit and lineage signals, how they connect and how to use them: [Observability](observability.md).

The audit data product reads Airflow's DAG runs, task instances and their earlier tries, and audit log through the StarRocks catalog `airflow_audit` (intent `20261130-airflow-audit-exposure`).

- **What is exposed**:
  - `start-airflow` runs `airflow-audit-export-init` (`infra/airflow/audit-export.sql`). It creates the login `airflow_audit_reader` and the schema `audit_export` in Airflow's database, with four read-only views:
    - `airflow_dag_runs` (`dag_run`);
    - `airflow_task_instances` (`task_instance`);
    - `airflow_task_instance_history` (`task_instance_history`);
    - `airflow_log` (`log`).
  - The views hold every row, for every product's DAGs. Timestamps are in UTC, `conf` and ids are text, and `updated_at_ms` / `dttm_ms` (epoch milliseconds) serve as the product's watermark. Airflow's internal and binary columns are left out.
- **TLS**:
  - `airflow-postgres` serves TLS with its own CA (`scripts/setup/prepare-airflow-db-certificates.py`, run by `prepare-runtime.py`).
  - `infra/airflow/pg_hba.conf` admits `airflow_audit_reader` only over TLS ([Security](../security.md#5-transport-and-network)).
  - Airflow's own connections keep their rule (they negotiate TLS without verifying the server).
- **Network**: `airflow-postgres` also joins the internal network `airflow-audit` (defined in `compose.core.yml`), shared only with the StarRocks FE and BE.
- **Upgrades need no manual step**: `start-airflow` runs the following, and `airflow-status` shows `audit-export  views 4/4`:
  1. start `airflow-postgres`;
  2. drop `audit_export` (mode `drop`);
  3. start the rest (`airflow-init` migrates);
  4. re-create the views (mode `apply`).

  The views are absent for about a minute per `start-airflow`; an audit bronze run in that window fails, and the next one catches up. A failure prints `WARNING: Airflow audit export (...) failed` and `start-airflow` continues.
- **After an upgrade that changes a column the views use**, `apply` fails with a warning until `audit-export.sql` is updated. The audit product's views contract (AD-1 of its intent `20261130-airflow-job-audit`) changes with it.
- **Who reads it**: product roles with `platform_sources.airflow_audit: read` ([Data products](data-products.md#platform-sources), [StarRocks](starrocks.md#audit-catalogs)). Run arguments (`conf`) are exposed as triggered.
- **Retention**: Airflow keeps its rows; nothing purges them.

## The image

`infra/airflow/Dockerfile` builds on the slim Airflow 3.3.2 image (Python 3.10) and installs only what the platform uses (`requirements.txt`): the `fab` (sign-in), `standard` (operators), `git` (bundles), `docker` (Spark containers) and `postgres` (metadata database) providers, `authlib`, `pymysql` (materialized views), and `httpx2` and `graphviz` (without them, warnings on stdout break the CLI's JSON output). Airflow's 3.3.2 constraints select the versions; `security-overrides.txt` then pins fixed releases newer than those constraints, and the build fails if `pip check` finds a conflict. On an Airflow upgrade, drop the overrides its constraints already cover. A DAG that needs another provider adds it to `requirements.txt`.

## DAG bundles

Every product with a `repo` block gets two Git bundles, `<name>-main` (its `prod_branch`, production) and `<name>-uat` (its `uat_branch`). `default` has `default-main` and `default-uat` from `opensource-lakehouse-sample-dp`. The bundles are cloned into this repository's `.runtime/airflow-dag-bundles` and refresh every five minutes. `start-airflow` generates the list from `data-products/*.yaml` and checks it.

- Only `<product>-main` (environment `prod`) and `<product>-uat` (`uat`) are accepted. Each bundle checks out `dags`, `workflows`, `notebooks`, and `configs`, plus the files at the repository root (Git always includes them), such as `requirements.txt`. Airflow looks for DAG files only in `dags/` (the bundles' `subdir`), so code under `notebooks/` is never imported by the DAG processor.
- **Platform bundle**: the first bundle is always `platform`, a local bundle of this repository's `infra/airflow/platform_dags/`, mounted read-only into the scheduler and DAG processor. Its DAG IDs start with `platform-`, and no product may be called `platform`. Today it holds `platform-openmetadata_sync`, the [OpenMetadata](openmetadata.md#the-sync) sync, which stays paused unless the module runs. Its tasks start one-off containers of a pinned image through the Docker socket, like the product runs, but get no writer token.

## Runs and the writer

- **Runs**: each DAG run starts its own Spark container, with the bundle mounted read-only, and gets its write token from a token broker that keeps all credentials out of DAG code and Spark. The container also gets the run's checkpoint key ([Streaming checkpoints](streaming-checkpoints.md)) and its lineage write key; each submit task records OpenLineage events with the task as parent job ([Spark lineage](spark-lineage.md)). Each submit task also gets `LAKEHOUSE_JOB_NAME=<dag_id>.<task_id>` in its environment, so a job can record which DAG and task wrote a row (not a secret). Each run container is limited to `LAKEHOUSE_SPARK_RUN_CPUS` CPUs (default 2; Spark's `local[*]` follows it), so concurrent runs can't starve Airflow, Postgres and RustFS. Each `spark-submit` runs in its own session (`setsid`), its id in `/tmp/lakehouse-tasks/<dag_id>.<task_id>.pgid`: when Airflow kills a task (a timeout, a missed heartbeat, a manual stop), the task's `on_kill` stops that session (TERM, then KILL after 5 s), and every attempt first stops a copy left by an earlier attempt, so two copies of a job never run side by side (they would write the same streaming checkpoint). The container runs with an init process that reaps them. All of a run's tasks share that container, so tasks that run at the same time compete for its memory.
- **One run at a time**: every product DAG (and `<bundle>-deploy_materialized_views`) allows one active run (`max_active_runs=1`). A workflow's streams share checkpoints, so two runs at once, such as catch-up runs after an outage, would write the same rows twice through one checkpoint (it happened once, on 2026-12-02, in `audit-main-starrocks_audit`). A run triggered or scheduled while another is active waits as queued; a run that hangs holds the DAG until its tasks time out (`execution_timeout_seconds`) or it is marked failed.
- **Which writer**: the broker takes the product from the DAG ID, which must start with the bundle name (`default-main-test_environment` writes as `srv-default-writer`). It then asks Airflow, as the read-only user `lakehouse-broker`, which bundle the DAG really comes from, and refuses the run unless that is the product's own bundle. A refused run fails at `create_cluster` with `unknown_product`, `unknown_dag`, or `bundle_mismatch`.
- **Run length**: a run's broker registration lasts 24 hours; tokens are renewed through it until then.
- **Run slots**: the broker holds at most `AIRFLOW_BROKER_MAX_ACTIVE_RUNS` registrations (10). A slot is freed when `stop_cluster` revokes the run, or when Airflow reports the run `success`, `failed` or gone: the broker asks Airflow (read-only, as `lakehouse-broker`) about each registration older than 60 seconds, before refusing a run for capacity and every `AIRFLOW_BROKER_RECONCILE_SECONDS` (default 300; 0 keeps only the check before a refusal). If Airflow can't answer, the slot is kept; the 24-hour expiry is the last resort. A run refused for capacity fails at `create_cluster` with "all its active-run slots are held". The broker's `GET /v1/runs` lists the held slots ([Operations](operations.md#broker-run-slots)). Before intent `20261205-broker-run-reconcile`, runs that never revoked (a Mac asleep through the night of 2026-12-04) held all 10 slots and every run failed for about 23 hours.

## Run hygiene

Intent `20261130-airflow-run-hygiene`:
- **Host sleep**: a task that sends no heartbeat for 30 minutes is failed (`AIRFLOW__SCHEDULER__TASK_INSTANCE_HEARTBEAT_TIMEOUT=1800`; Airflow's default is 5). A task frozen while the Mac or the Docker VM sleeps resumes when it wakes, instead of being killed mid-run.
- **Leftover Spark containers**:
  - Each run container is labeled `lakehouse-local.dag-id` and `lakehouse-local.run-id`, besides its role and run handle.
  - `create_cluster` first removes any run container created more than 24 hours ago (the broker's maximum run lifetime, `AIRFLOW_BROKER_MAX_RUN_SECONDS`), the leftover of a run whose `stop_cluster` was killed.
  - `airflow-status` shows `spark-run-containers  <n> (<m> older than 24h)`. A leftover's broker registration counts against the broker's 10 active runs until Airflow reports its run finished (see Run slots above).
- **DAG processor after sleep**: a task failed by heartbeat timeout sends a callback that, in Airflow 3.3.2, makes the DAG processor re-parse that bundle file about every second. The image's `airflow_local_settings.py` patches this in the DAG processor only, and only on Airflow 3.3.2 ([Operations](operations.md#dag-processor-re-parse-loop)).
- **Task logs**: `/opt/airflow/logs` is the named volume `airflow-logs` (scheduler, API server, DAG processor, triggerer), so logs survive `start-airflow` recreating the containers. `airflow-log-cleanup` deletes logs older than 30 days once a day; `reset` removes the volume.

## Workflow files

A product repository declares DAGs in `workflows/<name>.json` and keeps its code in `notebooks/` and its settings in `configs/` (both also used from Jupyter). Its only DAG file is the stub `dags/lakehouse.py`, which calls the platform factory `infra/airflow/lakehouse_dags` (mounted read-only into the dag-processor and the scheduler). The factory builds `<bundle>-<name>` with `create_cluster`, `install_requirements` (the repository's optional root `requirements.txt`; see [Workload Python environment](workload-python.md)), `validate_environment` (the repository's own `config_loader`, run inside the Spark container), one `submit_<task>` per task in `runs_after` order, `stop_cluster`, and `verify_workloads_succeeded`. No repository code runs in the scheduler, which holds the Docker socket and the broker token.

```json
{
  "apiVersion": "lakehouse.local/workflow/v1",
  "name": "test_environment",
  "schedule": null,
  "tasks": [
    {"name": "load", "entrypoint": "load.py", "args": ["--date", "2026-11-10"], "retries": 2, "retry_delay_seconds": 60},
    {"name": "count", "entrypoint": "count_sample_rows.py", "runs_after": ["load"], "execution_timeout_seconds": 3600}
  ]
}
```

- **Subprojects**: a repository may group workflows by subproject: `workflows/<project>/<name>.json`, with that workflow's entry points in `notebooks/workload/<project>/` (for example `workflows/sample/generate_tpch.json` runs `notebooks/workload/sample/other/generate_tpch.py`). Notebooks may sit in a medallion layer folder of that code folder, `bronze/`, `silver/`, `gold/`, `ops/`, `deploy/` or `other/` (notebooks that fit no medallion layer), named as `"entrypoint": "bronze/load_orders.py"`; workflows themselves have no layer folders. Flat `workflows/<name>.json` files keep using `notebooks/workload/`. DAG IDs stay `<bundle>-<name>`, so a workflow name may appear only once in a repository; a folder name is letters, digits, `_` and `-`, and holds only `*.json` files.
- **Fields**: `apiVersion`, `name` (equal to the file name), `schedule` (`null` or a cron or preset string), optional `description` and `tags`; each task has `name`, `entrypoint` (a file in `notebooks/workload/`, or `notebooks/workload/<project>/` for a subproject workflow; optionally `<layer>/<file>.py` with layer `bronze`, `silver`, `gold`, `ops`, `deploy` or `other`), and optional `runs_after`, `args` (passed after `--` to the entry point, never templated), `retries` (0 to 10), `retry_delay_seconds` (with retries), and `execution_timeout_seconds`. Unknown keys and invalid values are refused.
- **Errors**: one invalid workflow file is an import error for the stub, so none of that bundle's DAGs load until it is fixed. Product CI catches it first: the Jenkins image has `lakehouse-validate-workflows`, which checks the workflows, the exact stub, and that `dags/` holds nothing else, and then a root `requirements.txt` against the platform lock.
- **Trigger-time arguments** (`task_args`): every DAG has one param, `task_args`, empty by default and shown in Airflow's trigger form with the DAG's task names. To give one task extra arguments for one run, trigger it with values per task name, for example `{"tpch_region_load": {"silver_lookback_days": "7"}}`:
  - each value becomes one `--<name>=<value>` token after the task's workflow `args` (`silver_lookback_days` is `--silver-lookback-days`), and replaces that option if the workflow already passes it; other tasks run as written;
  - task names must be tasks of the workflow, argument names are lowercase letters, digits and `_`, and values are printable strings of 1 to 500 characters, at most 20 per task; an invalid `task_args` fails `create_cluster`, naming every problem, before any container starts;
  - values are never templated or shell-interpreted; the job's own parser decides which options it accepts (an unknown one fails that task); each task logs its workflow and effective arguments;
  - scheduled runs use no `task_args`. Anyone who can trigger a DAG can set them (Airflow roles are platform-wide).
- **The repository side**: the detailed structure of a product repository (notebook standard, naming conventions, helpers) is documented in the sample data product repository, [`opensource-lakehouse-sample-dp`](https://github.com/cdiogo1979/opensource-lakehouse-sample-dp).

## Changing the factory and checks

- **Changing the factory**: edits under `infra/airflow/lakehouse_dags` are visible to the containers at once through the mount; apply them with `./scripts/lakehouse.sh start-airflow`, and run `scripts/verify/dag-factory-tests.sh` (inside the Airflow image) first.
- **Checks**: `scripts/verify/airflow-dags.sh` waits for DAGs from every product bundle and warns about DAG IDs without their bundle prefix. `scripts/verify/broker-unit-tests.sh` runs the broker tests inside its image, and `scripts/verify/dag-factory-tests.sh` the DAG factory tests inside the Airflow image.
