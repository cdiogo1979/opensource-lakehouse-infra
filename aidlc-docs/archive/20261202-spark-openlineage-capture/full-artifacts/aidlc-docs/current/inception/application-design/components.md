# Components — Spark OpenLineage Capture

| Id | Component | Responsibility | Files |
|---|---|---|---|
| L1 | Runtime image | Fetch `io.openlineage:openlineage-spark_2.12:1.55.0` and `io.openlineage:transports-s3:1.55.0` in the Maven build stage (`dependency:copy`, `--strict-checksums`), verify their SHA-256 against a lock in the repository, copy them to `/opt/spark/jars/`. Jupyter inherits them | `infra/spark-runtime/Dockerfile`, `infra/spark-runtime/openlineage.lock` |
| L2 | Session settings | Add the listener and transport settings when the session has a lineage key: namespace, prefix per run, disabled facets, and the parent link when given. Quiet the known Java 17 and "Query execution is null" log lines | `infra/workload-python/python/lakehouse_spark.py` |
| L3 | Airflow wiring | Mount the run's lineage key (credentials file) and set `AWS_SHARED_CREDENTIALS_FILE`; add the per-task parent `--conf` to `spark-submit` | `infra/airflow/lakehouse_dags/factory.py` |
| L4 | Jupyter wiring | Mount the dev lineage keys of the user's owner and developer products; the reader key for products with `spark_lineage: read` | `infra/jupyter/hub/lakehouse_policy.py`, `lakehouse_spawner.py` |
| L5 | Bucket | `lakehouse-lineage`, platform-owned: versioning on, lifecycle 30 days (current and non-current versions), no product access | `infra/rustfs/bootstrap-buckets.py` (platform bucket) |
| L6 | Keys | Lineage write keys `lineage-<product>-<environment>` (put and get on `<product>/<environment>/*`) and reader keys `lineage-reader-<product>` (list and get on the bucket), made, rotated and removed with the product; staged as AWS credentials files | `infra/rustfs/bucket_keys.py` (generalized from `bootstrap-checkpoint-keys.py`), `bootstrap-checkpoint-keys.py` (kept as entry point) |
| L7 | Product model | `platform_sources.spark_lineage` (`none` or `read`); `audit.yaml` owner, developer, writer `read` | `infra/products/data_products.py`, `data-products/audit.yaml`, `infra/products/template.yaml` |
| L8 | Operations | `status`: bucket, events in the last hour, oldest object age, keys staged. `reset`: delete every version and marker of a versioned bucket (trial L-12) | `scripts/lakehouse.sh`, `scripts/operations/reset-lakehouse.py` |
| L9 | Docs | Spark lineage reference, the platform source, security, limitations; knowledge functional design | `docs/`, `aidlc-docs/knowledge/` |
