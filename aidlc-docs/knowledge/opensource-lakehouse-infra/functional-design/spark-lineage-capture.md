# Functional Design — Spark Lineage Capture

Consolidated from intent `20261202-spark-openlineage-capture` (rules OL-1 to OL-13 and the changes after Build and Test).

## Session (`lakehouse_spark`)
- **OL-1** Lineage only with the product environment's staged write key: Airflow `/run/secrets/lakehouse-lineage/<product>-<env>`, Jupyter the started product's `dev` key; without it no OpenLineage setting at all.
- **OL-2** Prefix `<product>/<env>/<yyyy-mm-dd UTC>/<run-uuid>/` (validated names, UUID run); object key `<prefix><epoch-ms>.json`.
- **OL-3** Settings: listener `io.openlineage.spark.agent.OpenLineageSparkListener`; transport `transform` with `transformerClass = local.lakehouse.spark.lineage.LineageBucketInputs`, `transformerProperties.namespace = s3://lakehouse-lineage`, nested `transport.type = s3`, `endpoint = http://rustfs:9000`, `bucketName = lakehouse-lineage`, `fileNamePrefix` (OL-2); namespace `lakehouse.<product>.<env>`; `facets.disabled = [spark_unknown;spark.logicalPlan;debug]`.
- **OL-4** Run ID: Airflow `LAKEHOUSE_LINEAGE_RUN_ID` (UUID v5 of DAG, run, task, try); Jupyter a new UUID per session. Parent job only when namespace, name and run ID are all set.
- **OL-5** Reader settings: `fs.s3a.bucket.lakehouse-lineage.access.key/secret.key` from the reader key file (`lineage-reader-<product>`), nothing else.
- **OL-6** The write key reaches only the driver JVM (`-Daws.sharedCredentialsFile`), never the container environment.

## Storage and keys (`bootstrap-lineage.py`)
- **OL-7** Bucket `lakehouse-lineage`, versioning on, lifecycle 30 days (objects and noncurrent versions).
- **OL-8** Write user `lineage-<product>-<env>`: `s3:GetObject`, `s3:PutObject` on `lakehouse-lineage/<product>/<env>/*`; reader user `lineage-reader-<product>` for products with `platform_sources.spark_lineage: read`: list and read the bucket and its versions.
- **OL-9** Files: stored 600 (`.runtime/credentials/lineage-keys`, `lineage-reader-keys`), staged 644 (`.runtime/container-mounts/...`, write keys as AWS credentials files); never printed.
- **OL-10** Create, rotate (`--rotate`), remove (`--remove`), prune keys of products no longer in the model; `--status` (bucket, versioning, events of the last hour, oldest event).
- **OL-11** A failed setup in `start` is a warning; runs then record no lineage.

## Airflow (DAG factory)
- **OL-12** Keys mounted per run (write key of the run's product environment; reader key when the product reads `spark_lineage`); a missing key warns and the run goes on.
- **OL-13** Each submit command's environment: `LAKEHOUSE_JOB_NAME=<dag_id>.<task_id>` always; the lineage run ID and parent job when lineage is on. Not secrets.

## Extension (`infra/spark-openlineage-streaming`)
- **OL-14** `StreamingRelationColumnLineageVisitor` (`OpenLineageEventHandlerFactory` service): a `StreamingDataSourceV2Relation` with catalog and identifier, or a `LogicalRDD` whose RDD reads Iceberg `SparkInputPartition`s of exactly one table, adds every output column that exists in the table as an input field, named by `PlanUtils3.getDatasetIdentifier` (as OpenLineage names a batch read); a `BatchEvalPython`/`ArrowEvalPython` result depends on every column its UDF reads (`TRANSFORMATION`). Never throws.
- **OL-15** `LineageBucketInputs` (`EventTransformer`): in the lineage bucket's namespace, names lose `/<yyyy-mm-dd>/<uuid>[/<file>]`; duplicate inputs and column-lineage sources (namespace, name, field) merge, transformations combined without repeats; other datasets and facets unchanged; an event it can't read passes unchanged.

## Verification
`tests/workload_env/test_spark_lineage.py`, `tests/rustfs/test_lineage_storage.py`, `tests/jupyterhub/test_lineage_keys.py`, `tests/airflow/test_spark_lineage_contracts.py`, factory tests; `scripts/verify/openlineage-streaming-lineage.sh` (runtime image). Verified live 2026-12-02 in uat and production with the paired audit and sample intents.
