# Business Logic Model — `spark-openlineage-capture`

## F1 Image (L1)
- **Build stage:** `mvn … dependency:copy --strict-checksums` of `io.openlineage:openlineage-spark_2.12:1.55.0` and `io.openlineage:transports-s3:1.55.0` (the named artifacts only).
- **Lock:** a `RUN` step checks each file's SHA-256 against `infra/spark-runtime/openlineage.lock` (`file  sha256` lines) and fails the build on a mismatch.
- **Install:** both copied to `/opt/spark/jars/`.

## F2 Session settings (L2, `lakehouse_spark`)
1. **Inputs:**
   - the product and environment (`LAKEHOUSE_PRODUCT` and `LAKEHOUSE_ENVIRONMENT` in Airflow runs, set by the DAG factory as today; in Jupyter, the resolver's product and `dev`);
   - the key file `/run/secrets/lineage-keys/<product>-<environment>`;
   - the run id `LAKEHOUSE_LINEAGE_RUN_ID` (Airflow, set by the factory per `spark-submit`), otherwise a new UUID4.
2. **No key:** without a readable key file for that product and environment, there are no lineage settings, and the session is as today.
3. **Settings:**
   ```properties
   spark.extraListeners=io.openlineage.spark.agent.OpenLineageSparkListener
   spark.openlineage.transport.type=s3
   spark.openlineage.transport.endpoint=http://rustfs:9000
   spark.openlineage.transport.bucketName=lakehouse-lineage
   spark.openlineage.transport.fileNamePrefix=<product>/<environment>/<yyyy-mm-dd UTC>/<run id>/
   spark.openlineage.namespace=lakehouse.<product>.<environment>
   spark.openlineage.facets.disabled=[spark_unknown;spark.logicalPlan;debug]
   ```
   plus the parent keys when `LAKEHOUSE_LINEAGE_PARENT_*` are set (Airflow).
4. **Jupyter:** `spark.driver.extraJavaOptions` gains `-Daws.sharedCredentialsFile=<key file>` (applied, since PySpark starts the JVM with the builder's settings). In Airflow, the factory sets it on `spark-submit` (F3).
5. **Quieted loggers:** `SparkOpenLineageExtensionVisitorWrapper` (WARN) and `ContextFactory` (the "Query execution is null" ERROR), next to the existing known-warning filters.

## F3 Airflow (L3, DAG factory)
1. **`create_cluster`:** mounts `<staged>/lineage-keys/<product>-<environment>` read-only at `/run/secrets/lineage-keys/<product>-<environment>`, like the checkpoint key. A missing key leaves lineage off, logs a warning, and doesn't fail the run.
2. **Each `submit_<task>`:**
   - computes `parent = lineage_parent(dag_id, run_id, task_id, try_number, product, environment)`;
   - adds `--conf spark.driver.extraJavaOptions=-Daws.sharedCredentialsFile=<key>`;
   - passes `LAKEHOUSE_LINEAGE_RUN_ID=<parent uuid>` and `LAKEHOUSE_LINEAGE_PARENT_{NAMESPACE,NAME,RUN_ID}` in the exec environment for that `spark-submit` only.
   - `lakehouse_spark` turns them into `spark.openlineage.parentJobNamespace`, `parentJobName` and `parentRunId`.
3. **Parent identity:**
   - namespace `lakehouse.<product>.<environment>`;
   - name `<dag_id>.<task_id>`;
   - run id `uuid5(NAMESPACE_URL, "lakehouse:airflow:<dag_id>:<run_id>:<task_id>:<try_number>")`.

## F4 Jupyter (L4)
- **Write keys:** the spawner mounts the dev lineage keys of the products where the user is owner or developer (same rule as the dev checkpoint keys).
- **Reader keys:** the products with `spark_lineage: read` where the user is owner or developer.
- **Resolver:** `jupyter_environment_resolver` sets `LAKEHOUSE_PRODUCT` from the started clone's product before `create_spark_session`. That's a platform-provided script in each product repository; for this intent the platform documents it, and products adopt it as they update.

## F5 Bucket (L5)
`bootstrap-buckets.py` ensures the platform bucket `lakehouse-lineage`:
- create if missing;
- versioning `Enabled`;
- lifecycle rule `expire-30d` (expiration 30 days, non-current versions 30 days);
- no bucket policy for products.

## F6 Keys (L6, `bucket_keys`)
| Kind | User | Policy | Staged file |
|---|---|---|---|
| checkpoint (unchanged) | `ckpt-<bucket>` | `checkpoints-<bucket>`: list prefix, get, put and delete under `checkpoints/` | `checkpoint-keys/<bucket>` (JSON, as today) |
| lineage write | `lineage-<product>-<env>` | `lineage-<product>-<env>`: `s3:PutObject`, `s3:GetObject` on `lakehouse-lineage/<product>/<env>/*` | `lineage-keys/<product>-<env>` (AWS credentials file `[default]`) |
| lineage read | `lineage-reader-<product>` | `lineage-reader-<product>`: `s3:ListBucket` and `s3:GetObject` (+ `s3:GetObjectVersion`) on `lakehouse-lineage` | `lineage-reader-keys/<product>` (JSON, like checkpoint keys, for S3A) |

- **Lifecycle:** keys are converged on `start` and the product bootstrap; rotated with `rotate-checkpoint-keys` (renamed help: "bucket keys"); removed with the product.
- **Reader keys** exist only for products declaring `spark_lineage: read` for some role.

## F7 Reader configuration (L2)
For a session whose product has a reader key, `lakehouse_spark` sets S3A per-bucket credentials for `lakehouse-lineage` (`fs.s3a.bucket.lakehouse-lineage.access.key/secret.key`), endpoint and path style as for checkpoints. Reading uses `s3a://lakehouse-lineage/...`.

## F8 Operations (L8)
- **`status`:** `lineage  bucket <present|missing>, versioning <on|off>, <n> events in the last hour, oldest <age>` (root key, listing).
- **`reset`:** `delete_all_versions` on every versioned bucket before deleting it.

## Failure behaviour
| Failure | Effect |
|---|---|
| RustFS down | The job fails anyway (its data is there); the listener only logs |
| Key missing or invalid | No listener (Jupyter), or a warning and no lineage (Airflow); the job runs |
| Upload refused or clashing | OpenLineage logs and drops that event; the job continues |
| Lifecycle never executes | `status` shows the oldest age; a later purge would be added |
