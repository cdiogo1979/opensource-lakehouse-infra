# Build and Test Summary — spark-openlineage-capture

## Build
- Worktree commit fast-forwarded into the running checkout (`6380dc1`); Airflow was stopped and no Spark or Jupyter user container was running.
- Mount scan: `infra/products/data_products.py` is a single-file mount of the Polaris group reconciler and JupyterHub; JupyterHub was recreated by `start`, the reconciler by `docker compose … up -d --force-recreate polaris-group-reconciler`.
- `./scripts/lakehouse.sh start`: exit 0; Spark runtime image rebuilt with `openlineage-spark_2.12-1.55.0.jar` and `transports-s3-1.55.0.jar` (lock checked); Jupyter single-user image carries both. Bucket `lakehouse-lineage` created, six write keys (`default`, `audit` × dev, uat, prod) and the `audit` reader key created.
- `./scripts/lakehouse.sh start-airflow`: exit 0, no DAG import errors; the scheduler sees both staged folders.

## Tests
| Check | Result |
|---|---|
| Unit and PBT suite (`pytest tests`, usual ignores) | 845 passed, 3 skipped |
| DAG factory in the Airflow image | 127 passed |
| Key files: stored 0600, staged 0644; `--check-staged` | pass |
| Key isolation against RustFS (12 checks: own prefix put/get; other environment, other product, list, delete, product bucket refused; reader list/get, write/delete/product bucket refused) | 12/12 pass |
| Airflow run `default-uat-tpch_medallion` (user-triggered) | 112 events, 16 run folders under `default/uat/2026-12-02/`, START/RUNNING/COMPLETE |
| Parent chain | every run carries the Airflow task `default-uat-tpch_medallion.submit_<task>` as parent of the application job |
| Polaris join | `spark_applicationDetails.applicationId` present in all 16 runs |
| Column lineage | present on every silver output (5 to 18 columns, `DIRECT:IDENTITY`) |
| Secrets | 0 matches of any stored key secret or platform secret, 0 token/password/credential pattern hits |
| Scheduled audit DAGs (uat and prod) | 246 events, 29 runs; parents from `audit-main-*` and `audit-uat-*` DAGs |
| `status` lineage line | `bucket present, versioning on, 359 event(s) in the last hour, oldest 0 days` |
| Test object cleanup | `default/uat/isocheck/x.json` removed with every version |

## Findings
- **B-1 Dataset naming:** namespace `s3://<bucket>`, name = storage path `<warehouse>/<namespace>/<table>`; the `symlinks` facet holds the Polaris name without the catalog. Documented; the audit silver keys datasets on the storage path.
- **B-2 Stream and collected sources:** bronze loads that `createDataFrame` from collected rows have no input; `foreachBatch` `MERGE` silver jobs show only the target as input. Bronze → silver lineage of the TPC-H and audit silver jobs is therefore missing. Documented in Spark lineage and Known limitations; the mitigation is the Polaris scan reports joined on `applicationId`. A product-side change (merging from a table-backed DataFrame) is a follow-up per product.
- **Not exercised:** Jupyter sessions (not relevant per the user, 2026-12-02); the lifecycle rule's execution shows after 30 days through the `status` oldest-event age.
