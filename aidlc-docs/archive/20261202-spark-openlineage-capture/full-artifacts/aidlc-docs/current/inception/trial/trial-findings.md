# Trial Findings — Spark OpenLineage Capture (2026-12-02, part 1, offline)

Setup:
- **Container:** a throwaway `local/lakehouse-spark-runtime:3.5.9_1.10.2` (`local[2]`) on `lakehouse-local_data-access`, with a local Iceberg Hadoop catalog in `/tmp/wh`.
- **Jars:** `openlineage-spark_2.12-1.55.0.jar` and `transports-s3-1.55.0.jar` from Maven Central, verified against the published SHA-1:
  - SHA-256 `bb6f7d91014ba7be…` (42 MB);
  - SHA-256 `4a1bb9e0d725344e…` (16 MB).
- **Bucket and key:** a trial bucket `lineage-trial` and a key `lineage-trial-default-dev` (put and get on `default/dev/*`), created with the platform's RustFS modules.
- **Planted fake secrets:** two Spark `fs.s3a` key settings and `LAKEHOUSE_INITIAL_ACCESS_TOKEN`.
- **Operations:** CTAS, `INSERT … SELECT` with a join and an expression, `MERGE INTO` from a DataFrame source, and a DataFrame `writeTo().create()`.

| # | Question | Finding |
|---|---|---|
| L-1 | Jar contents | `transports-s3` shades its AWS SDK under `io/openlineage/client/transports/s3/shaded/…`, so it neither needs nor clashes with the image's `iceberg-aws-bundle` (AWS SDK 2.33.0, no url-connection client); no extra jar needed. It also carries about 2,500 **unrelocated** `io.netty` classes, but Spark's own Netty use (local mode) ran without error. To recheck with real (non-local) runs in Build and Test |
| L-2 | Job outcome and overhead | The job succeeded; elapsed 6.45 s with lineage against 7.26 s without (noise, no measurable overhead). 47 events, about 257 KB, for this six-statement job |
| L-3 | Listener noise | Java 17 `InaccessibleObjectException` warnings (extension provider reflection) and 7 `ContextFactory: Query execution is null` errors, for DDL with no lineage. Harmless; quieted in `lakehouse_spark` like other known warnings |
| L-4 | Column lineage | **Works** for CTAS (`IDENTITY`), `INSERT … SELECT` with a join and an aggregate (`revenue.revenue ← src_lines.l_extendedprice, l_discount` `AGGREGATION`) and DataFrame writes. `MERGE` from an in-memory DataFrame shows only target → target (no source dataset exists). **Consequence:** pipelines that build the merge source on the driver (`createDataFrame`, the audit product's silver pattern) lose the bronze → silver link; pipelines that merge from Iceberg data keep it. To confirm on real runs |
| L-5 | Run identity | `spark.openlineage.namespace=lakehouse.<product>.<env>` sets the job namespace. Each query job is named `<app name>.<operation>.<table>` and has as parent the application run; the application run has as parent the configured `parentJobName`/`parentRunId` (the Airflow link). The application START event carries `spark_applicationDetails.applicationId` (`local-…`), joining the Polaris reports' `app-id` |
| L-6 | Dataset naming | Local catalog: namespace `file`, name the path, plus the `catalog` facet (framework iceberg, catalog name) and `symlinks` (`ns.revenue`, TABLE). The Polaris REST form is checked in Build and Test |
| L-7 | Secrets | **None** of the planted values appear in any event. `spark_properties` holds only `spark.master` and `spark.app.name`; `environment-properties` is empty. The `sql` job facet carries the statement text (literals included), so it stays in silver |
| L-8 | File-name clashes | 0 `already exists` in 47 events. The prefix per run excludes clashes across runs |
| L-9 | Key rights | put and get on its own prefix 200; other prefix 403; list 403; delete 403. **Overwrite of its own object 200** |
| L-10 | Versioning | RustFS accepts bucket versioning; an overwrite keeps both versions, so with versioning on, a run can't erase an event |
| L-11 | Retention | RustFS accepts a lifecycle rule (expire 30 days, non-current versions 30 days). Execution can't be verified in a trial; `status` will show the oldest object age, with a purge as fallback if it never expires |
| L-12 | Cleanup on a versioned bucket | Deleting without `versionId` adds delete markers; removal must delete every version and marker by id (`null` for pre-versioning objects). The platform's bucket removal (`reset`) must handle versioned buckets |

Not tested offline (Build and Test):
- the Polaris REST catalog naming;
- isolation of the lineage key from Iceberg's FileIO and S3A in a real run;
- streaming `foreachBatch` lineage;
- Jupyter sessions.

Clean-up done: trial bucket (all versions), user, policy and key file removed.
