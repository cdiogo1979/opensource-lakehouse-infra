# Intent Summary: Spark OpenLineage Capture

## Intent
Spark OpenLineage Capture (`20261202-spark-openlineage-capture`)

## Objective
Record table and column lineage of every Spark session as OpenLineage events in a platform-owned RustFS bucket (no database, no service, independent of StarRocks), with per-product-environment write keys and read access through platform_sources.spark_lineage; plus the fixes found while verifying it with the audit and sample products.

## Date
2026-12-02

## Scope
Spark runtime image (OpenLineage jars, platform extension), lakehouse_spark settings, bootstrap-lineage.py, DAG factory (keys, parent job, LAKEHOUSE_JOB_NAME, killed-task handling, CPU per run), JupyterHub key mounts, product model (spark_lineage), scripts, docs. Paired: opensource-lakehouse-audit-dp 20261202-spark-lineage-audit, opensource-lakehouse-sample-dp 20261202-tpch-silver-lineage. Out of scope: Marquez or any lineage service; lineage of DataFrames built from collected rows.

## Units / workstreams
spark-openlineage-capture (one unit), column lineage extension, run hygiene follow-up (killed tasks, CPU)

## Major requirements
- Every Spark session (Airflow and Jupyter) records OpenLineage events with column lineage to a platform bucket, 30 days.
- One write key per product environment; reader keys through platform_sources.spark_lineage; no secrets in events.
- Column lineage for foreachBatch silver jobs (user: 'openlineage should be able to pick column lineage').
- Fixes found in verification: the full task name for jobs, killed tasks' processes, CPU per run, lineage-bucket readers' event size.

## Architecture and design decisions
- Events in the platform bucket via OpenLineage's S3 transport (rejected: Postgres, product buckets, StarRocks transport or pipe, Marquez).
- Key on the driver JVM only; versioned bucket against overwrites.
- Platform extension (ColumnLevelLineageVisitor, EventTransformer) instead of changing every job's structure (user chose option 1).
- Kill the task's session (not the process group); CPU quota per run container.

## Implementation decisions
- Separate bootstrap-lineage.py reusing the checkpoint script's helpers (checkpoint keys untouched).
- Parent job and run ID through each submit's exec environment, not --conf.
- LogicalRDD visitor reads the Iceberg table from SparkInputPartition (Spark 3.5 keeps no origin plan).
- Transform transport with a JSON-tree transformer, so unknown facets pass unchanged.

## Deviations
- Generalized key module (AD Q3) not built; reset needs no version-by-version deletion.
- OpenLineage dataset.removePath.pattern rejected: it renames but doesn't merge inputs (tested).

## Verification
construction/build-and-test/build-and-test-summary.md: trial L-1 to L-12; key isolation 12/12; live Airflow runs in uat and production (parents, applicationId, column lineage, no secrets); extension verify script on the built image; transformer verify; killed-task handling on a real Spark job and live run containers; platform suite 848 passed (known macOS case-collision excepted).

## Canonical documents updated
- aidlc-docs/knowledge/opensource-lakehouse-infra/application-design.md
- aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/spark-lineage-capture.md
- aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/airflow-workflows.md

## Superseded decisions
- Plain S3 transport replaced by the transform transport around it (LineageBucketInputs).
- local[*] using every CPU replaced by a 2-CPU quota per run container.
- Submit commands without a session or pid file replaced by setsid-wrapped commands killed on on_kill and before retries.

## Archived artifacts
- aidlc-docs/archive/20261202-spark-openlineage-capture/full-artifacts/aidlc-docs/current/construction/build-and-test/build-and-test-summary.md
- aidlc-docs/archive/20261202-spark-openlineage-capture/full-artifacts/aidlc-docs/current/construction/plans/spark-openlineage-capture-code-generation-plan.md
- aidlc-docs/archive/20261202-spark-openlineage-capture/full-artifacts/aidlc-docs/current/construction/plans/spark-openlineage-capture-functional-design-plan.md
- aidlc-docs/archive/20261202-spark-openlineage-capture/full-artifacts/aidlc-docs/current/construction/spark-openlineage-capture/code/code-summary.md
- aidlc-docs/archive/20261202-spark-openlineage-capture/full-artifacts/aidlc-docs/current/construction/spark-openlineage-capture/functional-design/business-logic-model.md
- aidlc-docs/archive/20261202-spark-openlineage-capture/full-artifacts/aidlc-docs/current/construction/spark-openlineage-capture/functional-design/business-rules.md
- aidlc-docs/archive/20261202-spark-openlineage-capture/full-artifacts/aidlc-docs/current/construction/spark-openlineage-capture/functional-design/domain-entities.md
- aidlc-docs/archive/20261202-spark-openlineage-capture/full-artifacts/aidlc-docs/current/inception/application-design/application-design.md
- aidlc-docs/archive/20261202-spark-openlineage-capture/full-artifacts/aidlc-docs/current/inception/application-design/component-dependency.md
- aidlc-docs/archive/20261202-spark-openlineage-capture/full-artifacts/aidlc-docs/current/inception/application-design/component-methods.md
- aidlc-docs/archive/20261202-spark-openlineage-capture/full-artifacts/aidlc-docs/current/inception/application-design/components.md
- aidlc-docs/archive/20261202-spark-openlineage-capture/full-artifacts/aidlc-docs/current/inception/application-design/services.md
- aidlc-docs/archive/20261202-spark-openlineage-capture/full-artifacts/aidlc-docs/current/inception/plans/application-design-plan.md
- aidlc-docs/archive/20261202-spark-openlineage-capture/full-artifacts/aidlc-docs/current/inception/plans/execution-plan.md
- aidlc-docs/archive/20261202-spark-openlineage-capture/full-artifacts/aidlc-docs/current/inception/requirements/requirement-verification-questions.md
- aidlc-docs/archive/20261202-spark-openlineage-capture/full-artifacts/aidlc-docs/current/inception/requirements/requirements.md
- aidlc-docs/archive/20261202-spark-openlineage-capture/full-artifacts/aidlc-docs/current/inception/trial/trial-findings.md
- aidlc-docs/archive/20261202-spark-openlineage-capture/full-artifacts/infra/rustfs/bootstrap-lineage.py
- aidlc-docs/archive/20261202-spark-openlineage-capture/full-artifacts/infra/spark-openlineage-streaming/src/main/java/local/lakehouse/spark/lineage/StreamingRelationColumnLineageVisitor.java
- aidlc-docs/archive/20261202-spark-openlineage-capture/full-artifacts/infra/spark-openlineage-streaming/src/main/java/local/lakehouse/spark/lineage/LineageBucketInputs.java
- aidlc-docs/archive/20261202-spark-openlineage-capture/full-artifacts/infra/spark-runtime/openlineage.lock
- aidlc-docs/archive/20261202-spark-openlineage-capture/full-artifacts/scripts/verify/openlineage-streaming-lineage.sh
- aidlc-docs/archive/20261202-spark-openlineage-capture/full-artifacts/docs/reference/spark-lineage.md

## Archive
- Full artifacts and audit snapshot: `aidlc-docs/archive/20261202-spark-openlineage-capture/full-artifacts/`
