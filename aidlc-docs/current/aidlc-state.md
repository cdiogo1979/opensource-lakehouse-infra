# AI-DLC State Tracking

## Project Information
- Project Type: Brownfield
- Start Date: 2026-12-02T09:30:00Z
- Current Stage: DEPLOY - closure
- Intent: Capture Spark lineage, with table and column lineage, for every Spark session as OpenLineage events in a platform-owned lineage bucket (no database, no new service, independent of StarRocks), with write keys per product environment, run identity in the events, and read access for the audit product through `platform_sources`.
- Intent ID: 20261202-spark-openlineage-capture
- Previous Intent: aidlc-docs/archive/20261130-airflow-run-hygiene (closed). The intent `20261130-metabase-semantic-model` is paused on its own branch.
- Paired intent: opensource-lakehouse-audit-dp `20261202-spark-lineage-audit` (subproject `lineage`: bronze, silver, gold from the bucket)
- Depth: Standard

## Workspace State
- **Existing Code**: Yes. Branch `spark-openlineage-capture` from main (the switch changed no mounted file).
- **Reverse Engineering Needed**: No.

### Findings (2026-11-30 to 2026-12-02)
1. **Sessions:** every Spark session is built by `lakehouse_spark.create_spark_session` (Airflow runs and Jupyter). One runtime image `local/lakehouse-spark-runtime:3.5.9_1.10.2` (Spark 3.5.9, Scala 2.12, Java 17, Iceberg 1.10.2); the Jupyter single-user image copies its `/opt/spark`.
2. **Polaris reports:** Polaris scan and commit reports (audit product) carry the Spark `app-id` in their metadata (323 Spark commits from 164 runs since 11-26), giving table-level lineage per run already. Column lineage needs OpenLineage.
3. **OpenLineage:**
   - latest release 1.55.0 (2026-10-30), Apache-2.0, `openlineage-spark_2.12`;
   - Java client transports: http, kafka, file, console, composite, transform;
   - a separate `transports-s3` module writes one JSON object per event to an S3-compatible endpoint.
4. **S3 transport behaviour (1.55.0 source):**
   - credentials from the AWS default chain only;
   - path-style access;
   - `TRUST_ALL_CERTIFICATES=true` (moot: Spark reaches RustFS at `http://rustfs:9000` on the internal `data-access` network);
   - a HEAD before each put (needs get), with key `<prefix><epoch-ms>.json`, so a name clash raises and drops that event.
5. **Precedent:** per-bucket checkpoint keys (`bootstrap-checkpoint-keys.py`: user `ckpt-<bucket>`, prefix-scoped policy, staged under `.runtime/container-mounts/checkpoint-keys/`, mounted per run by the DAG factory, and in Jupyter for dev).
6. **Options rejected (conversation):**
   - a receiver plus a Postgres table (new database);
   - events kept in product buckets (product-controlled, mutable audit trail; cross-bucket reads);
   - a custom transport into StarRocks (lineage lost while StarRocks is down);
   - a StarRocks pipe (`FILES()` reads no JSON);
   - Marquez (last release 2024-10, amd64 only).

## Stage Progress
### INCEPTION PHASE
- [x] Workspace Detection
- [x] Reverse Engineering — SKIP
- [x] Requirements Analysis — approved 2026-12-02 (`inception/requirements/requirements.md`)
- [x] User Stories — SKIP
- [x] Workflow Planning — `inception/plans/execution-plan.md`; trial first
- [x] Application Design — approved 2026-12-02 (`inception/application-design/`)
- [x] Units Generation — SKIP (one unit)
### CONSTRUCTION PHASE
- [x] Functional Design — approved 2026-12-02 (`construction/spark-openlineage-capture/functional-design/`)
- [x] NFR Requirements, NFR Design, Infrastructure Design — SKIP
- [x] Code Generation — approved 2026-12-02 (`construction/spark-openlineage-capture/code/code-summary.md`)
- [x] Build and Test — passed 2026-12-02 (`construction/build-and-test/build-and-test-summary.md`); findings B-1, B-2 documented
### DEPLOY PHASE
- [x] Deploy handoff — PR #10 (live on the platform since Build and Test; merged with the paired intents' closure)

## Extension Configuration
| Extension | Enabled | Decided At |
|---|---|---|
| Security Baseline | Yes | Requirements Analysis |
| Resiliency Baseline | No (PoC) | Requirements Analysis |
| Property-Based Testing | Partial (pure functions) | Requirements Analysis |

## Intent Lifecycle
<!-- intent-lifecycle:start -->
```json
{
  "archive": "aidlc-docs/archive/20261202-spark-openlineage-capture",
  "current_stage": "DEPLOY - closure",
  "intent_id": "20261202-spark-openlineage-capture",
  "name": "Spark OpenLineage Capture",
  "previous_intent": "aidlc-docs/archive/20261130-airflow-run-hygiene",
  "status": "CLOSED",
  "summary": "aidlc-docs/archive/20261202-spark-openlineage-capture/intent-summary.md"
}
```
<!-- intent-lifecycle:end -->
