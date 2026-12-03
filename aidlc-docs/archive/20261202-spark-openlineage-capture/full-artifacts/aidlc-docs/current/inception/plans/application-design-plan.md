# Application Design Plan — Spark OpenLineage Capture

Answered with the recommended options under the user's standing instruction ("consider recommended actions approved and proceed"), and listed in the approval message.

## Q1 Which lineage key a Jupyter session uses
A) Jupyter gets the dev lineage keys of the products where the user is owner or developer (as the dev checkpoint keys). A session uses the key of the product whose repository config started it: the resolver sets `LAKEHOUSE_PRODUCT`. Without a product, or without a key for it, no listener is added.
B) One Jupyter key per user under `jupyter/<user>/`
[Answer]: A

## Q2 Airflow parent link
A) The DAG factory adds `--conf` to each task's `spark-submit`:
- `spark.openlineage.parentJobNamespace=lakehouse.<product>.<environment>`;
- `parentJobName=<dag_id>.<task_id>`;
- `parentRunId=` a deterministic UUID (v5) of (dag_id, run_id, task_id, try_number).

So a task attempt's Spark run links back, and the audit product can join it to `airflow_task_attempt`.
B) Environment variables only (DAG run level)
[Answer]: A

## Q3 Key management code
A) Generalize `bootstrap-checkpoint-keys.py` into a shared bucket-key module with two kinds, checkpoint (unchanged) and lineage, like `audit_catalogs.py` and `postgres_tls.py` were generalized. Checkpoint users, policies and files stay identical.
B) A separate lineage script
[Answer]: A

## Q4 Reader access (platform_sources.spark_lineage)
A) One reader key per reading product (`lineage-reader-<product>`, list and get on the bucket). It's mounted into the product's runs (every environment) and its owners' and developers' Jupyter, and configured for S3A on that bucket only.
B) Readers through StarRocks (an external catalog over the files)
[Answer]: A (B can't read JSON files: FILES() has no JSON format)
