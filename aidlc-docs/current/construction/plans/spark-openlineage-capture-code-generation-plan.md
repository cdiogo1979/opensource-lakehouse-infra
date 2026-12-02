# Code Generation Plan — spark-openlineage-capture

Unit: one (Spark lineage capture). Written in the worktree `../infra-lineage-dev` (branch `spark-openlineage-capture-dev`), applied to the running checkout at Build and Test.

- [x] 1. Runtime image: `infra/spark-runtime/openlineage.lock`; Dockerfile fetches `openlineage-spark_2.12` and `transports-s3` 1.55.0 with strict checksums, checks the lock, copies to `/opt/spark/jars/` (OL-12). Test build `local/lakehouse-spark-runtime:lineage-test`.
- [x] 2. Storage and keys: `infra/rustfs/bootstrap-lineage.py` (bucket, versioning, 30-day lifecycle, write keys per product environment, reader keys per reading product, prune, rotate, status) (OL-7 to OL-11).
- [x] 3. Session settings: `lakehouse_spark` lineage prefix, settings, key lookup, reader settings, `_session_lineage`, quiet loggers (OL-1 to OL-6, OL-8).
- [x] 4. Airflow: factory mounts write and reader keys, parent per task attempt in the exec environment, driver JVM option on `spark-submit` (OL-1, OL-5, OL-6, OL-13).
- [x] 5. Jupyter: policy key names and volumes, spawner traits, hub config and Compose mounts (OL-1, OL-8, OL-13).
- [x] 6. Product model: `spark_lineage` platform source; `audit.yaml` declares it; template documents it.
- [x] 7. Scripts: `lakehouse.sh` (dirs, start step with warning, status line, `rotate-lineage-keys`), product bootstrap, create and remove.
- [x] 8. Tests: unit, PBT (prefix and settings, write-policy isolation), factory (Airflow image), Jupyter policy, contracts (image, Compose, scripts).
- [x] 9. Docs: `docs/reference/spark-lineage.md`, data products, security, limitations, RustFS, Airflow, JupyterHub, operations, scripts, workload Python, README.
- [x] 10. Code summary.
