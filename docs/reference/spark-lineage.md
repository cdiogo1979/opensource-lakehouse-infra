# Spark lineage

Reference for platform admins and for the audit data product's developers. Back to the [README](../../README.md).

Every Spark session made by `lakehouse_spark.create_spark_session`, in Airflow runs and in Jupyter, records OpenLineage events, with column-level lineage, as JSON files in the platform bucket `lakehouse-lineage` in RustFS. Nothing else is involved: no database, no extra service, and no dependency on StarRocks being up. The audit data product loads the files into its own bronze and silver tables.

## How it works

- **Listener**: the Spark runtime image carries `openlineage-spark_2.12` and `transports-s3` 1.55.0, fetched by Maven with strict checksums and checked against `infra/spark-runtime/openlineage.lock`. The Jupyter image copies the same jars.
- **Settings**: `create_spark_session` adds the listener, the S3 transport (`http://rustfs:9000`, bucket `lakehouse-lineage`), the namespace `lakehouse.<product>.<env>` and the disabled facets `spark_unknown`, `spark.logicalPlan` and `debug` (they could carry literal values from queries). It adds nothing when no lineage key is mounted, so a session without a key works as before.
- **Object layout**: `<product>/<env>/<yyyy-mm-dd UTC>/<run-uuid>/<epoch-ms>.json`, one file per event, about 50 events for a small job.
- **Airflow runs**: the DAG factory mounts the run's write key `<product>-<env>` and the audit reader key (only for products that read `spark_lineage`). For each submit task it passes the lineage run ID and the parent job (`<dag_id>.<task_id>`, namespace `lakehouse.<product>.<env>`, a run ID stable per task attempt) in that command's environment only, and sets the key on the driver JVM with `-Daws.sharedCredentialsFile`. A missing key logs a warning; the run still goes ahead without lineage.
- **Jupyter**: a server gets the `dev` write keys of the products where the user is owner or developer, and the reader key of products that read `spark_lineage`. Each session gets a new run ID, and `dev` as its environment unless `LAKEHOUSE_ENVIRONMENT` says otherwise.
- **Joining with Polaris**: an event's `spark_applicationDetails.applicationId` is the `app-id` in Polaris's scan and commit reports.

## Keys and storage

- **Bucket**: `lakehouse-lineage`, owned by the platform, with versioning on (so a write key can't silently replace an event) and a lifecycle rule that expires objects and old versions after **30 days**.
- **Write keys**: one RustFS user per product environment, `lineage-<product>-<env>`, allowed only `s3:GetObject` and `s3:PutObject` below `lakehouse-lineage/<product>/<env>/`. No listing and no delete.
- **Reader keys**: one user per product that reads the `spark_lineage` platform source, `lineage-reader-<product>`, allowed to list and read the bucket and its versions. Spark gets it as the S3A per-bucket key for `lakehouse-lineage` only.
- **Files**: keys are stored in `.runtime/credentials/lineage-keys/` and `lineage-reader-keys/` (600) and staged in `.runtime/container-mounts/lineage-keys/` (as an AWS credentials file) and `lineage-reader-keys/`. They are never printed.
- **Created by**: `infra/rustfs/bootstrap-lineage.py`, run by `start` (a failure is a warning, not a stop), by the default product bootstrap, and by `create-data-product.sh`. `remove-data-product.sh` removes a product's keys; the events stay until they expire.
- **Rotation**: `./scripts/lakehouse.sh rotate-lineage-keys [--product FILE]`. The old secrets are refused at once, so restart the affected Airflow runs and Jupyter servers.
- **Status**: `./scripts/lakehouse.sh status` prints a `lineage` line: whether the bucket exists, whether versioning is on, the events of the last hour, and the age of the oldest event (above 30 days means the lifecycle rule isn't running).

## Reading the events

Declare the source in the product file ([Data products — platform sources](data-products.md#platform-sources)):

```yaml
platform_sources:
  spark_lineage: {owner: read, developer: read, analyst: none, writer: read}
```

Then read `s3a://lakehouse-lineage/<product>/<env>/<day>/` with Spark in a session made by `create_spark_session`; the reader key is already set for that bucket.

## What is and isn't captured

- **Captured**: inputs and outputs of `CREATE TABLE … AS SELECT`, `INSERT … SELECT` and DataFrame writes, with column lineage and its transformation types (for example `IDENTITY`, `AGGREGATION`), and the parent Airflow task.
- **Not captured**: a `MERGE` whose source is an in-memory DataFrame (for example rows collected from a REST API or a JDBC read turned into a local DataFrame) has no input dataset, so it shows no lineage from that source.
- See [Known limitations](limitations.md).
