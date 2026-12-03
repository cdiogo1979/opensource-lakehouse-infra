# Code Summary — spark-openlineage-capture

## Changes
| Area | Files |
|---|---|
| Runtime image | `infra/spark-runtime/Dockerfile`, `infra/spark-runtime/openlineage.lock` (new) |
| Storage and keys | `infra/rustfs/bootstrap-lineage.py` (new) |
| Session | `infra/workload-python/python/lakehouse_spark.py` |
| Airflow | `infra/airflow/lakehouse_dags/factory.py`, `compose.airflow.yml` |
| Jupyter | `infra/jupyter/hub/lakehouse_policy.py`, `lakehouse_spawner.py`, `jupyterhub_config.py`, `compose.jupyter.yml` |
| Product model | `infra/products/data_products.py`, `infra/products/template.yaml`, `data-products/audit.yaml` |
| Scripts | `scripts/lakehouse.sh`, `scripts/bootstrap-default-product.sh`, `scripts/operations/{create,remove}-data-product.sh` |
| Tests | `tests/workload_env/test_spark_lineage.py`, `tests/rustfs/test_lineage_storage.py`, `tests/jupyterhub/test_lineage_keys.py`, `tests/airflow/test_spark_lineage_contracts.py` (new); `tests/airflow/test_dag_factory.py`, `tests/products/test_platform_sources.py`, `tests/operations/test_compose_modules_contract.py` (extended) |
| Docs | `docs/reference/spark-lineage.md` (new), and cross-references in README, security, limitations and eight reference pages |

## Deviations from the design
1. **Separate key script (AD Q3):** the design generalized the checkpoint key code into a shared module. `bootstrap-lineage.py` is a separate script that reuses the checkpoint script's file writer and module loader; `bootstrap-checkpoint-keys.py` is unchanged (a test checks it). Reason: no change, and so no regression risk, to a key path that running streams depend on.
2. **Bucket removal:** `reset` removes the RustFS volume, so no version-by-version delete code is needed (trial L-12 applies only to explicit bucket removal, which no command does).
3. **Parent delivery (FD Q-AD2):** the parent job and run ID go in the `exec_run` environment of each submit command, not as `--conf`, because `create_spark_session` can't read `spark-submit` `--conf` values before it builds its settings. The values are not secrets.

## Tests
- `python3 -m pytest -q tests` (usual ignores): 845 passed, 3 skipped.
- `scripts/verify/dag-factory-tests.sh` (Airflow image): 127 passed.
- flake8 (`--extend-ignore=E501`) on the changed files: clean, apart from the existing `get_config` F821 in `jupyterhub_config.py`.
- PBT (partial): lineage prefix and settings stable and free of environment secrets; write policies never reach another prefix.

## Pending at Build and Test
Live checks: events from an Airflow run and a Jupyter session; column lineage; no secret in events; key isolation between product environments; Polaris dataset naming; `foreachBatch` lineage; Netty in non-local runs; lifecycle rule execution (visible later via `status`).

## Change after Build and Test: column lineage extension (2026-12-02)
User: "openlineage should be able to pick column lineage , check why that is not the case" / "go with option 1 and finish the rewrite".
- **Cause**: OpenLineage 1.55's `InputFieldsCollector` resolves input columns only for batch relations; a `foreachBatch` micro-batch is a `LogicalRDD` (Spark 3.5) over a streaming Iceberg scan, so a silver `MERGE` mapped columns only from its target. Python UDF nodes (`BatchEvalPython`, `ArrowEvalPython`) aren't traversed either.
- **Fix**: `infra/spark-openlineage-streaming` (Java, `ColumnLevelLineageVisitor` through the `OpenLineageEventHandlerFactory` service), built in the runtime image's Maven stage, jar in `/opt/spark/jars`. Streaming relations and `LogicalRDD`s over Iceberg partitions become inputs named via `PlanUtils3.getDatasetIdentifier`; Python UDF results depend on the columns the UDF reads.
- **Verification**: `scripts/verify/openlineage-streaming-lineage.sh` on the built image: batch-read, stream and stream-with-UDF `MERGE` all map every column from bronze (`k` IDENTITY, `name` TRANSFORMATION, `ts` IDENTITY). Found while testing: a cached micro-batch keeps column lineage but drops its table from the input list (documented). Contract tests in `tests/airflow/test_spark_lineage_contracts.py`.

## Change after Build and Test: killed tasks and CPU per run (2026-12-02)
User: "merged , started the tcph run but airflow gone irresponsive" / "it executed , but why did it take much longer?" / "i re-executed again and it seemed fairly normal, so maybe it was only the concurrencyt" / "looks good , i can now see table and column lineage . go ahead and the topic 2".
- **Finding**: a 37-minute TPC-H run (normally about 3): the API server stalled about 3 minutes as three runs started together (6 CPUs, each run on `local[*]`); killed tasks left their `spark-submit` running in the run container beside the retries (`CONCURRENT_STREAM_LOG_UPDATE` in the audit runs); RustFS then waited up to 540 s for disk permits and refused long-queued requests (`RequestTimeTooSkewed`). Lineage switched on or off made no difference (rerun with lineage: 3.1 minutes).
- **Fix** (`lakehouse_dags/factory.py`): each `spark-submit` runs in its own session (`setsid`), its id in `/tmp/lakehouse-tasks/<dag_id>.<task_id>.pgid`; `LakehouseSparkOperator.on_kill` and every new attempt stop that session (`pkill -s`, TERM then KILL; a process group isn't enough, PySpark's daemon moves to its own group); run containers get `nano_cpus` from `LAKEHOUSE_SPARK_RUN_CPUS` (default 2) and `init=True`.
- **Verification**: a real Spark job with Python workers in the runtime image: every process stopped, the pid file removed, a second kill is a no-op; factory tests 139 passed.

## Change in production verification: lineage-bucket reads (2026-12-02)
User: "merged both , this task is failing http://localhost:8085/dags/audit-main-lineage_audit/runs/scheduled__2026-12-02T17:05:00+00:00/tasks/submit_lineage_load".
- **Finding**: the audit lineage silver ran out of its 1 GB heap in production. The bucket held 179 MB in 2,851 events; 39 events over 1 MB (146 MB) came from the audit product's lineage bronze job itself: a file stream names every file it reads as an input, so its events listed 39,368 column-lineage sources (10.9 MB, START, RUNNING and COMPLETE each) and grew with every catch-up. OpenLineage's `dataset.removePath.pattern` only renames (tested: 400 sources stay 400).
- **Fix**: `LineageBucketInputs` (an OpenLineage `EventTransformer` in `infra/spark-openlineage-streaming`), set by `lakehouse_spark` as the `transform` transport around S3: lineage-bucket names lose `/<day>/<run>[/<ms>.json]` and duplicates merge. Tested: 20 inputs and 400 sources become 1 and 2; the largest event 115 kB becomes 6 kB. `scripts/verify/openlineage-streaming-lineage.sh` checks it in the image.
