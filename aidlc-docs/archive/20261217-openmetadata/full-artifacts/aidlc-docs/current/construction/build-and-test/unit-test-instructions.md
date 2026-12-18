# Unit Test Instructions: `openmetadata`

## Run
```sh
python3 -m pytest -q tests                      # whole host suite
python3 -m pytest -q tests/openmetadata         # the module's own tests
```

| Test file | Covers |
|---|---|
| `tests/openmetadata/test_configs.py` | Workflow configurations: round trip, determinism, exact filters (prefix products), profiler metrics, samples, Metabase and Airflow settings (Hypothesis) |
| `tests/openmetadata/test_runtime.py` | Value conditions and grants (property), asset targets and patches (property), lineage publish against a fake OpenMetadata (latest edges, stale removal, empty-read safety), runner (describe hides secrets, skip and missing-secret exit codes, environment arguments), DAG order and mounts with a stub Airflow, admin token verified by openssl, StarRocks grants |
| `tests/products/test_repo_and_bundles.py` | Platform bundle first; validator accepts only that shape |
| `tests/starrocks/test_product_access.py`, `test_starrocks_bi_users.py`, `test_starrocks_compose_contract.py` | OpenMetadata roles, users, subnet overlap, FE networks |
| `tests/metabase/test_metabase_module_contract.py` | Metabase joins `openmetadata-ingest`; ingestion group and key |
| `tests/operations/test_compose_modules_contract.py`, `test_reset_lakehouse.py`, `tests/rustfs/test_compose_oidc_contract.py` | Compose contracts, reset of the module's volumes and networks, Keycloak aliases |

## Expected
All pass. Result on 2026-12-17: 1239 passed, 7 skipped (the JupyterHub broker test runs inside its image and was excluded on the host).
