# Application Design — Spark OpenLineage Capture

Components: [components.md](components.md). Methods: [component-methods.md](component-methods.md). Services: [services.md](services.md). Dependencies: [component-dependency.md](component-dependency.md). Trial: `../trial/trial-findings.md`.

## Decisions
| Id | Decision | Source |
|---|---|---|
| LD-1 | OpenLineage 1.55.0 listener with the S3 transport, two jars (the transport shades its AWS SDK) | Requirements FR-1, trial L-1 |
| LD-2 | The listener is added only when the session has a lineage key; otherwise sessions are unchanged | FR-1.2 |
| LD-3 | Prefix per run, `<product>/<environment>/<day>/<run>/`, so runs never clash | FR-2.2, trial L-8 |
| LD-4 | Disabled facets `spark_unknown`, `spark.logicalPlan`, `debug`; the `sql` facet is kept (silver-only in the audit product) | FR-1.4, trial L-7 |
| LD-5 | Platform bucket `lakehouse-lineage` with **versioning on** (an overwrite can't erase an event) and a 30-day lifecycle | FR-2, trial L-9 to L-11 |
| LD-6 | Write keys put and get per product environment; reader keys list and get per reading product | FR-3, FR-4, AD Q4:A |
| LD-7 | Key code generalized from the checkpoint keys; checkpoint behaviour unchanged | AD Q3:A |
| LD-8 | Airflow parent per task attempt via `spark-submit --conf`; Jupyter uses the started product's dev key | AD Q1:A, Q2:A |
| LD-9 | `reset` removes versioned buckets by deleting every version and marker | Trial L-12 |

## Security compliance (Security Baseline)
| Rule | Status | How |
|---|---|---|
| SECURITY-01 transport | Accepted exception (as all data traffic) | Events travel over HTTP on the internal `data-access` network, like Spark ↔ RustFS today. The transport's trust-all TLS is recorded as a finding if RustFS moves to TLS |
| SECURITY-03 secrets | Compliant | Keys in 0600 files, staged credentials files only, never in logs or the environment (the environment holds only the file path); no secret in events (trial L-7, checked again live) |
| SECURITY-06 least privilege | Compliant | Write keys put and get on one prefix (no list, no delete); reader keys only by grant; products have no other access to the bucket |
| SECURITY-13 supply chain | Compliant | Jars from Maven Central with strict checksums plus a repository SHA-256 lock; image scanned |
| Integrity | Compliant | Versioning keeps every version; keys can't delete |

No blocking finding.

## Open for Functional Design or Build and Test
- Polaris dataset naming in events.
- Isolation of the lineage key from Iceberg's FileIO and S3A in real runs.
- Streaming `foreachBatch` lineage.
- How Jupyter picks the product: the resolver sets `LAKEHOUSE_PRODUCT`.
- Whether the lifecycle rule actually executes.
