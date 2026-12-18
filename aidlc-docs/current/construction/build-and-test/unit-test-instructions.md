# Unit Test Execution

```bash
PATH="<scratchpad>/pyshim310:$PATH" python3 -m pytest -q tests \
  --ignore=tests/jupyterhub/test_unit2_token_broker.py -p no:cacheprovider
```

- **Expected**: 1302 passed, 7 skipped. The JupyterHub token broker module is left out because `jupyterhub` is not installed in the host test venv (pre-existing; unrelated).
- **This intent's tests**: `tests/products/test_product_domain.py`, `tests/openmetadata/test_catalog_model.py` (examples and Hypothesis properties: convergence, hand-made entities untouched, no domain deleted while it holds a data product, asset lists), `tests/openmetadata/test_access_sync.py` (a fake OpenMetadata with 2.1.1's behaviour: domain delete cascade, assets follow a moved data product, the data product domain rule, PUT keeping a non-empty description, displayName changes ignored on domains and data products), `tests/operations/test_openmetadata_product_sync.py`, plus updated `test_access_model.py`, `om_strategies.py`, `test_data_product_scripts.py`.
- The tests read `data-products/`; a stray product file there (such as a test probe) changes their expectations.
