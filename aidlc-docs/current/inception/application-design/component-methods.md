# Component Methods — Spark OpenLineage Capture

## L2 `lakehouse_spark`
- `lineage_settings(environ, key_file, run_prefix, parent=None) -> dict[str, str]` (pure): `spark.extraListeners`, `spark.openlineage.transport.{type=s3, endpoint, bucketName, fileNamePrefix}`, `spark.openlineage.namespace`, `spark.openlineage.facets.disabled`, and the parent keys when given; `{}` without a key.
- `lineage_prefix(product, environment, day, run_id) -> str` (pure): `<product>/<environment>/<yyyy-mm-dd>/<run>/`, validated names.
- `create_spark_session` merges `lineage_settings(...)` and sets the key path for the driver JVM.

## L3 DAG factory
- `lineage_parent(dag_id, run_id, task_id, try_number, product, environment) -> dict` (pure): namespace, name, deterministic run UUID (v5).
- `submit_command(..., lineage=None)` appends `--conf key=value` pairs.
- `_lineage_key_volume(product, environment)` mounts the one key, like `_checkpoint_key_volume`.

## L6 `bucket_keys`
- `KeyKind(name, user, policy, store, stage)` with `CHECKPOINT` (today's values) and `LINEAGE` and `LINEAGE_READER`.
- `policy(kind, ...)`, `ensure(kind, ...)`, `remove(kind, ...)`, `write_index(...)`.
- Checkpoint behaviour is unchanged (same user, policy and files).

## L5 / L8 RustFS
- `ensure_platform_bucket(client, name, versioning=True, lifecycle_days=30)`.
- `delete_all_versions(client, bucket)` lists versions and delete markers and deletes each by `versionId` (`null` for pre-versioning objects).
