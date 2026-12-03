# Services — Spark OpenLineage Capture

- **`lakehouse.sh start`**:
  - RustFS bootstrap: platform bucket `lakehouse-lineage` (versioning, lifecycle);
  - key bootstrap: checkpoint keys, lineage write keys, reader keys;
  - stage the credentials files and the index.
- **Airflow run**:
  - `create_cluster` mounts the run's checkpoint key and lineage key;
  - each `submit_<task>` runs `spark-submit … --conf spark.openlineage.parent…`;
  - the session (L2) adds the listener;
  - events go to `lakehouse-lineage/<product>/<env>/<day>/<run>/<ms>.json`.
- **Jupyter session**: the spawner mounts the user's dev lineage keys (and reader keys); the session adds the listener with the started product's key.
- **Audit product** (paired intent): its runs read the bucket with the reader key through S3A (Spark file stream).
