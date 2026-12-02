# Code Summary — spark-openlineage-capture

## Changes
| Area | Files |
|---|---|
| Runtime image | `infra/spark-runtime/Dockerfile`, `infra/spark-runtime/openlineage.lock` (new) |
| Storage and keys | `infra/rustfs/bootstrap-lineage.py` (new) |
| Session | `infra/workload-python/python/lakehouse_spark.py` |
| Airflow | `infra/airflow/lakehouse_dags/factory.py`, `compose.airflow.yml` |
| Jupyter | `infra/jupyter/hub/lakehouse_policy.py`, `lakehouse_spawner.py`, `jupyterhub_config.py`, `compose.jupyter.yml` |
| Product model | `infra/products/data_products.py`, `infra/products/template.yaml`, `data-products/audit.yaml` |
| Scripts | `scripts/lakehouse.sh`, `scripts/bootstrap-default-product.sh`, `scripts/operations/{create,remove}-data-product.sh` |
| Tests | `tests/workload_env/test_spark_lineage.py`, `tests/rustfs/test_lineage_storage.py`, `tests/jupyterhub/test_lineage_keys.py`, `tests/airflow/test_spark_lineage_contracts.py` (new); `tests/airflow/test_dag_factory.py`, `tests/products/test_platform_sources.py`, `tests/operations/test_compose_modules_contract.py` (extended) |
| Docs | `docs/reference/spark-lineage.md` (new), and cross-references in README, security, limitations and eight reference pages |

## Deviations from the design
1. **Separate key script (AD Q3):** the design generalized the checkpoint key code into a shared module. `bootstrap-lineage.py` is a separate script that reuses the checkpoint script's file writer and module loader; `bootstrap-checkpoint-keys.py` is unchanged (a test checks it). Reason: no change, and so no regression risk, to a key path that running streams depend on.
2. **Bucket removal:** `reset` removes the RustFS volume, so no version-by-version delete code is needed (trial L-12 applies only to explicit bucket removal, which no command does).
3. **Parent delivery (FD Q-AD2):** the parent job and run ID go in the `exec_run` environment of each submit command, not as `--conf`, because `create_spark_session` can't read `spark-submit` `--conf` values before it builds its settings. The values are not secrets.

## Tests
- `python3 -m pytest -q tests` (usual ignores): 845 passed, 3 skipped.
- `scripts/verify/dag-factory-tests.sh` (Airflow image): 127 passed.
- flake8 (`--extend-ignore=E501`) on the changed files: clean, apart from the existing `get_config` F821 in `jupyterhub_config.py`.
- PBT (partial): lineage prefix and settings stable and free of environment secrets; write policies never reach another prefix.

## Pending at Build and Test
Live checks: events from an Airflow run and a Jupyter session; column lineage; no secret in events; key isolation between product environments; Polaris dataset naming; `foreachBatch` lineage; Netty in non-local runs; lifecycle rule execution (visible later via `status`).
