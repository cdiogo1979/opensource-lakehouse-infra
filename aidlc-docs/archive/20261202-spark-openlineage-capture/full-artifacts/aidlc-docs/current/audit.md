# Audit Archive Pointer

The complete audit history through intent `20261130-airflow-run-hygiene` is preserved at `aidlc-docs/archive/20261130-airflow-run-hygiene/full-artifacts/aidlc-docs/current/audit.md`.

## Intent Closure: 20261130-airflow-run-hygiene
**Archive**: `aidlc-docs/archive/20261130-airflow-run-hygiene`
**Summary**: `aidlc-docs/archive/20261130-airflow-run-hygiene/intent-summary.md`

## Intent Start and Requirements Analysis: 20261202-spark-openlineage-capture
**Timestamp**: 2026-12-02T09:30:00Z
**User Input**: "lets stop this . before we need to enable lineage in spark jobs so that the table lineage gets recorded as well" / "i would like column level lineaage... instead of database , could the openlineage listener not dump the events to a audit buckt location ?" / "would the pltaform job not be a normal bronze silver as now as we have for all other audit sources?" / "start an intent with 1" / answers: "Coverage: All sessions; Retention: 30 days; Write keys: Per product environment; Subproject: lineage" (all Recommended)
**AI Response**: "Opened on branch spark-openlineage-capture from main (the Metabase intent stays paused on its branch). Findings: one session builder and one runtime image for Airflow and Jupyter; Polaris reports already hold Spark app ids (table-level lineage); OpenLineage 1.55.0 with an S3 transport (default-chain credentials, HEAD before put, ms file names, trust-all TLS moot on internal HTTP). requirements.md: FR-1 capture in every session (jars locked, listener in lakehouse_spark, column lineage, no secrets, run identity with Airflow parent), FR-2 platform bucket lakehouse-lineage (30 days), FR-3 put-only keys per product environment, FR-4 platform_sources.spark_lineage, FR-5 operations; NFRs; a trial first."
**Context**: INCEPTION - Requirements Analysis; awaiting approval.
**User**: cdiogo1979
**Email**: cdiogo@gmail.com

---

## Requirements approval and Workflow Planning
**Timestamp**: 2026-12-02T09:45:00Z
**User Input**: "approve and continue"
**AI Response**: "Requirements approved (both intents). Execution plan written and approved under the standing instruction; the trial runs first. Trial finding so far: the runtime image's iceberg-aws-bundle 1.10.2 contains AWS SDK v2 2.33.0 (S3 client, no url-connection-client), so the S3 transport also needs url-connection-client 2.33.0."
**Context**: INCEPTION - Trial.
**User**: cdiogo1979
**Email**: cdiogo@gmail.com

---

## Trial (part 1, offline)
**Timestamp**: 2026-12-02T10:40:00Z
**User Input**: (none; trial approved with the plan)
**AI Response**: "Trial findings L-1 to L-12 (inception/trial/trial-findings.md): two jars suffice (transports-s3 shades its AWS SDK; unrelocated Netty ran fine locally); no measurable overhead; column lineage works for CTAS, INSERT with join and aggregate, and DataFrame writes, but not from in-memory merge sources; Airflow parent and application id chain works; no planted secret leaked; key rights as planned except overwrite, which bucket versioning makes harmless; RustFS accepts lifecycle and versioning; versioned-bucket removal needs explicit version ids. Trial resources removed."
**Context**: INCEPTION - Trial done.
**User**: cdiogo1979
**Email**: cdiogo@gmail.com

---

## Trial approval and Application Design
**Timestamp**: 2026-12-02T10:55:00Z
**User Input**: "approve and continue"
**AI Response**: "Trial results accepted. Application Design plan Q1-Q4 answered with the recommended options under the standing instruction (Jupyter uses the started product's dev key; Airflow parent per task attempt via spark-submit --conf; key code generalized from checkpoint keys; reader keys per reading product). Artifacts: components L1-L9, methods, services, dependencies, application-design LD-1..LD-9 with Security compliance (no blocking finding; internal HTTP accepted as for all data traffic)."
**Context**: INCEPTION - Application Design; awaiting approval.
**User**: cdiogo1979
**Email**: cdiogo@gmail.com

---

## Application Design approval and Functional Design
**Timestamp**: 2026-12-02T11:05:00Z
**User Input**: "approve and continue"
**AI Response**: "Application Design approved. Functional Design plan Q1 (key only on the driver JVM via aws.sharedCredentialsFile) and Q2 (run id: Airflow parent UUID v5, Jupyter UUID4) answered with the recommended options under the standing instruction. Generated business-logic-model (F1-F8), business-rules (OL-1 to OL-13), domain-entities with PBT properties."
**Context**: CONSTRUCTION - Functional Design; awaiting approval.
**User**: cdiogo1979
**Email**: cdiogo@gmail.com

---

## Functional Design approval; Code Generation start
**Timestamp**: 2026-12-02T11:15:00Z
**User Input**: "approve and continue"
**AI Response**: "Functional Design approved. Code is written in a separate worktree (../infra-lineage-dev, branch spark-openlineage-capture-dev), because the DAG factory directory is a live mount in the scheduler and several files are single-file mounts; the changes are applied to the running checkout together at Build and Test, followed by a mount check and container recreation."
**Context**: CONSTRUCTION - Code Generation.
**User**: cdiogo1979
**Email**: cdiogo@gmail.com

---

## Code Generation complete
**Timestamp**: 2026-12-02T13:20:00Z
**User Input**: "approve and continue"
**AI Response**: "Code generated in the worktree: runtime image with locked OpenLineage jars, bootstrap-lineage.py (bucket, versioning, 30-day lifecycle, write and reader keys), session lineage settings, DAG factory and Jupyter key mounts, spark_lineage platform source, scripts, tests and docs. Full suite 845 passed, factory tests 127 passed in the Airflow image. Deviations recorded in the code summary: separate key script instead of a generalized module, no version-by-version deletion (reset removes the volume), parent delivered through the exec environment."
**Context**: CONSTRUCTION - Code Generation; awaiting approval.
**User**: cdiogo1979
**Email**: cdiogo@gmail.com

---

## Code Generation approval; Build and Test start
**Timestamp**: 2026-12-02T13:30:00Z
**User Input**: "approve and continue"
**AI Response**: "Code Generation approved. Build and Test: fast-forward the running checkout to the worktree commit, check single-file mounts, rebuild images and restart the stack (start, start-airflow), then run the live checks."
**Context**: CONSTRUCTION - Build and Test.
**User**: cdiogo1979
**Email**: cdiogo@gmail.com

---

## Build and Test results
**Timestamp**: 2026-12-02T14:40:00Z
**User Input**: "i only executed the airflow ones , jupyter is not releveant"
**AI Response**: "Stack restarted with lineage (bucket, six write keys, audit reader key); reconciler recreated for the data_products.py single-file mount. Key isolation 12/12. Airflow run default-uat-tpch_medallion: 112 events in 16 runs, parent task on every run, applicationId present, column lineage on silver outputs, no secrets. Scheduled audit DAGs: 246 events. Findings: B-1 datasets named by storage path (Polaris symlink lacks the catalog); B-2 collected-row bronze sources and foreachBatch MERGE stream sources are not captured, so bronze to silver lineage is missing for TPC-H and audit silver jobs (documented; Polaris scan reports as mitigation). Jupyter not exercised per the user. Suite 844 passed with the known macOS case-collision failure in test_workflow_spec p5."
**Context**: CONSTRUCTION - Build and Test complete; PR next.
**User**: cdiogo1979
**Email**: cdiogo@gmail.com

---

## Follow-up from the paired audit intent: task name for jobs
**Timestamp**: 2026-12-02T16:40:00Z
**User Input**: "go ahead with all four and the delete the existing data for a fresh load . furthermore can have  cosolidated gold tables, one per column and one per table with the "latest" lineage info?"
**AI Response**: "The DAG factory now always passes LAKEHOUSE_JOB_NAME=<dag_id>.<task_id> in each submit task's exec environment (with or without lineage), so product jobs can record the full task name (the audit product's copy_task). Factory tests updated (127 passed); airflow.md documents it. The rest of the request is in the audit product."
**Context**: CONSTRUCTION - Build and Test follow-up (applied live: lakehouse_dags is a directory mount).
**User**: cdiogo1979
**Email**: cdiogo@gmail.com

---

## Column lineage extension
**Timestamp**: 2026-12-02T19:30:00Z
**User Input**: "openlineage should be able to pick column lineage , check why that is not the case" / "go with option 1 and finish the rewrite"
**AI Response**: "Root cause: OpenLineage 1.55 resolves input columns only for batch relations (the foreachBatch micro-batch is a LogicalRDD over a streaming Iceberg scan) and doesn't traverse Python UDF nodes. Added infra/spark-openlineage-streaming, an OpenLineage ColumnLevelLineageVisitor built into the runtime image; verified on the built image that batch, stream and stream-with-UDF MERGEs map every column from bronze. Contract tests and docs (spark-lineage, limitations, security) updated. Image tagged live for the uat verification."
**Context**: CONSTRUCTION - change after Build and Test (paired with the audit intent's DataFrame-only rewrite).
**User**: cdiogo1979
**Email**: cdiogo@gmail.com

---

## Killed tasks and CPU per run
**Timestamp**: 2026-12-02T18:20:00Z
**User Input**: "merged , started the tcph run but airflow gone irresponsive" / "it executed , but why did it take much longer?" / "are we able to easly enable and disabe the lineage listener so it can check if that is the root cause?" / "i re-executed again and it seemed fairly normal, so maybe it was only the concurrencyt" / "looks good , i can now see table and column lineage . go ahead and the topic 2"
**AI Response**: "Diagnosed the slow run as an overload cascade (API stall, orphaned spark-submits of killed attempts, RustFS disk-permit waits), not lineage. Fixed in the DAG factory: spark-submit in its own session with a pid file, killed by on_kill and before each attempt; run containers limited to LAKEHOUSE_SPARK_RUN_CPUS (2) with an init process. Verified on a real Spark job; 139 factory tests pass; docs (airflow, limitations) updated."
**Context**: CONSTRUCTION - change after Build and Test (applied live: lakehouse_dags is a directory mount).
**User**: cdiogo1979
**Email**: cdiogo@gmail.com

---

## Production: lineage silver out of memory
**Timestamp**: 2026-12-02T19:10:00Z
**User Input**: "merged both , this task is failing http://localhost:8085/dags/audit-main-lineage_audit/runs/scheduled__2026-12-02T17:05:00+00:00/tasks/submit_lineage_load"
**AI Response**: "OutOfMemoryError (1 GB driver) on production's first lineage silver run. Cause: the lineage bronze job's own events listed every file it read (10.9 MB each). Platform: LineageBucketInputs transformer merges lineage-bucket inputs (events 115 kB to 6 kB in the test); lakehouse_spark uses the transform transport around S3; image rebuilt and tagged live. Audit product: per-table event schemas and a join instead of a per-row search (paired intent), so the existing large events load within 1 GB."
**Context**: DEPLOY - production verification.
**User**: cdiogo1979
**Email**: cdiogo@gmail.com

---

## Closure
**Timestamp**: 2026-12-02T19:45:00Z
**User Input**: "you are right , only the bronze source is missing, close the intents so i can merge the pr with the compactions" / "proceed"
**AI Response**: "Verification passed (construction/build-and-test/build-and-test-summary.md, including the changes after Build and Test). Lifecycle VERIFICATION_COMPLETE; manifest with knowledge: application design (Spark lineage capture), functional designs spark-lineage-capture (new) and airflow-workflows (run processes and CPU); compaction applied on the PR #10 branch."
**Context**: DEPLOY - Intent closure.
**User**: cdiogo1979
**Email**: cdiogo@gmail.com

---
