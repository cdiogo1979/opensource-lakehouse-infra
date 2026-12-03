# Requirements — Spark OpenLineage Capture (`20261202-spark-openlineage-capture`)

## Intent analysis
- **Request**:
  - "before we need to enable lineage in spark jobs so that the table lineage gets recorded as well";
  - "i would like column level lineage";
  - events in a bucket rather than a database;
  - lineage kept in the platform, with no dependency on StarRocks being up;
  - "start an intent with 1" (the audit product does bronze and silver, as for its other sources).
- **Type**: new platform capability (capture), plus a new platform source for the audit product.
- **Scope**: the Spark runtime image (jars), `lakehouse_spark` (listener configuration), the DAG factory (run identity, key mount), JupyterHub (key mount), RustFS (bucket, retention, keys, read policy), the product model (`platform_sources.spark_lineage`), docs.
- **Paired**: `opensource-lakehouse-audit-dp` `20261202-spark-lineage-audit`.
- **Decisions**: Q1:A all sessions, Q2:A 30 days, Q3:A per product environment keys, Q4:A `lineage`. Security on, Resiliency off, PBT Partial.

## FR-1 Capture in every Spark session
1. **Jars:** the runtime image `local/lakehouse-spark-runtime` gets `io.openlineage:openlineage-spark_2.12` and `io.openlineage:transports-s3` (same version, 1.55.0 unless the trial finds a reason otherwise). They're fetched and verified by SHA-256 against a lock file in the repository, like the other vendored jars, and covered by the vulnerability scan. The Jupyter single-user image inherits them.
2. **Listener:** `lakehouse_spark.create_spark_session` adds `spark.extraListeners=io.openlineage.spark.agent.OpenLineageSparkListener` and the S3 transport settings when the session has a lineage key (FR-3).
   - **Without a key**, for example a role with no key, no listener is added and the session works as today.
   - **Failures:** a listener or transport failure never fails or slows down the job beyond the event upload. OpenLineage logs and drops the event; this is verified in the trial.
3. **Lineage depth:** column lineage on (the OpenLineage default). Dataset names are those OpenLineage derives for Iceberg tables in the Polaris REST catalog; the exact form is checked in the trial.
4. **Content hygiene:**
   - no secret may reach an event. Spark configuration carries the checkpoint keys, and the Polaris token is in the environment.
   - The facets that can carry configuration or plans (`debug`, `spark_unknown`, `spark.logicalPlan`) stay disabled. The Spark properties facet is limited to non-secret properties.
   - The trial scans every event of a run for key and token values.
5. **Run identity:**
   - **Namespace:** `lakehouse.<product>.<environment>`.
   - **Job name:** for an Airflow run, the DAG id and task (`<dag_id>.<task>`). The DAG factory passes the Airflow DAG run as the OpenLineage parent run, so each Spark run links to its DAG run and task attempt. For a Jupyter session, `jupyter.<user>.<app name>`.
   - **Link to Polaris:** the Spark application id stays in the events (`spark_applicationDetails`), so they join the Polaris scan and commit reports.

## FR-2 Lineage bucket
1. **Bucket:** a platform-owned RustFS bucket `lakehouse-lineage`, created by the RustFS bootstrap. It belongs to no product.
2. **Object keys:** `<product>/<environment>/<yyyy-mm-dd>/<spark application id>/<epoch-ms>.json`. The application and date in the prefix keep different runs from ever clashing. Same-run, same-millisecond clashes (a dropped event) are measured in the trial; if they occur, a unique suffix is added (a transform wrapper).
3. **Retention:** objects older than **30 days** are deleted by a RustFS lifecycle rule. If RustFS can't expire objects (checked in the trial), a small hourly purge does it, like `polaris-audit-purge`.
4. **No other access:** product groups, product writers and checkpoint keys have no access to the bucket.

## FR-3 Write keys per product environment
1. **Keys:** for each product environment (prod, uat, dev), a RustFS user `lineage-<product>-<environment>` with a policy allowing only `s3:PutObject` and `s3:GetObject` (needed for the transport's existence check) on `lakehouse-lineage/<product>/<environment>/*`: no list, no delete, no other prefix.
   - Created, rotated and removed with the product, by the same script family as the checkpoint keys.
   - Stored 0600 under `.runtime/credentials/lineage-keys/`; staged as an AWS shared-credentials file for container mounts.
2. **Mounts:**
   - the DAG factory mounts a run's one key, for its product and environment, read-only;
   - JupyterHub mounts the user's product's dev key for the roles that get the dev checkpoint key.
   - The transport finds it through `AWS_SHARED_CREDENTIALS_FILE`, a path rather than a secret.
3. **Isolation:** no other S3 client in the job (Iceberg's FileIO, S3A) may pick up the lineage key; both are configured explicitly. Checked in the trial.

## FR-4 Read access for the audit product (platform source)
1. **Product model:** `platform_sources.spark_lineage` (`none` or `read` per role), like `starrocks_audit`, `polaris_audit` and `airflow_audit`.
2. **Grant:** `read` gives that product role list and get on the whole bucket through a reader key. The key is mounted into the product's runs and its owners' and developers' Jupyter sessions, and `lakehouse_spark` configures it for S3A on that bucket only.
3. **`audit.yaml`:** owner, developer and writer `read`; analyst `none`.

## FR-5 Operations and docs
- **`status`:** bucket presence, the number of event objects in the last hour, keys staged.
- **`reset`:** removes the bucket and the keys.
- **Docs:** `docs/reference/` (Spark: lineage), `data-products.md` (the platform source), `security.md`, `limitations.md`; the knowledge application design and a functional design `spark-lineage-capture.md`.

## Non-functional requirements
- **NFR-1 Security:**
  - write keys put-only on their own prefix, with no delete, so an event can't be overwritten or removed by a run;
  - readers by grant only;
  - no secret in events (FR-1.4);
  - keys 0600 and never logged;
  - jars locked by SHA-256 and scanned;
  - traffic stays on the internal `data-access` network like all data traffic. The transport's trust-all TLS is recorded as a finding to fix if RustFS moves to TLS.
- **NFR-2 Independence:** recording needs only RustFS, which every job already needs. StarRocks, Polaris's database and the audit product aren't on the write path.
- **NFR-3 Overhead:** the added run time and object count per run are measured in the trial and documented.
- **NFR-4 Testing:**
  - unit and property tests for the settings builder, key naming and policies;
  - contract tests for the image lock, the DAG factory mounts and the product model;
  - live checks: events for an Airflow run and a Jupyter session, column lineage present, no secrets, keys isolated, retention.

## Trial (first stage of Construction)
1. Column lineage through Iceberg `MERGE` (the silver pattern), `INSERT`, `CREATE TABLE AS` and DataFrame writes, with the Polaris REST catalog.
2. Dataset naming for Polaris tables.
3. File-name clashes per run.
4. Lineage-key isolation from Iceberg and S3A.
5. Secret scan of events.
6. RustFS lifecycle rules.
7. Overhead.

## Out of scope
- The audit product's bronze, silver and gold (paired intent).
- Airflow's own OpenLineage provider (DAG-level events beyond the parent link).
- StarRocks MV lineage.
- A lineage UI.
