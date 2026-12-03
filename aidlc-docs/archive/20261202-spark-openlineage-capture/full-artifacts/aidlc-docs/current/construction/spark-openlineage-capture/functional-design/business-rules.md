# Business Rules — `spark-openlineage-capture`

| Id | Rule | Source |
|---|---|---|
| OL-1 | Lineage is added only when the session has a lineage key for its product and environment; without it, sessions are byte-for-byte as before | FR-1.2, LD-2 |
| OL-2 | The jars are exactly the two locked artifacts, verified by SHA-256 at build | FR-1.1, SECURITY-13 |
| OL-3 | Facets `spark_unknown`, `spark.logicalPlan` and `debug` are always disabled; no Spark configuration value other than `spark.master` and `spark.app.name` may reach an event | FR-1.4, trial L-7 |
| OL-4 | Object prefix `<product>/<environment>/<yyyy-mm-dd>/<run>/`. The product and environment are names validated like bucket names; the date is UTC; the run is a UUID | FR-2.2, LD-3 |
| OL-5 | Job namespace `lakehouse.<product>.<environment>`; the Airflow parent is `<dag_id>.<task_id>` with run UUID v5 of (dag, run, task, try) | FR-1.5, AD Q2 |
| OL-6 | The lineage key reaches only the Spark driver JVM, through `aws.sharedCredentialsFile`, never a container-wide variable | FD Q1 |
| OL-7 | Write key: put and get on its own `<product>/<environment>/*` only; no list, no delete | FR-3, trial L-9 |
| OL-8 | Reader key: list and get on the whole bucket, only for products declaring `spark_lineage: read`; mounted only to that product's runs and owners' and developers' Jupyter | FR-4, AD Q4 |
| OL-9 | The bucket has versioning enabled and the 30-day lifecycle (current and non-current) | FR-2.3, LD-5 |
| OL-10 | No product group, writer or checkpoint key has any access to the bucket | FR-2.4 |
| OL-11 | Checkpoint keys keep their users, policies and files exactly | AD Q3 |
| OL-12 | Removing a versioned bucket deletes every version and delete marker by id first | Trial L-12 |
| OL-13 | A lineage failure never fails a job | FR-1.2 |
