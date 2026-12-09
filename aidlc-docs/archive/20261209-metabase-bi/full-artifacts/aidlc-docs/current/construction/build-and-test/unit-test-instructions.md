# Unit and Contract Test Execution

## Run
- **Host suite**: `python -m pytest -q -p no:cacheprovider tests --ignore=tests/jupyterhub`, in a venv with `tests/requirements-pbt.txt` installed and a `python3` with PyYAML first on `PATH` (some tests run the scripts as subprocesses).
- **In-image suites**:
  - `scripts/verify/metabase-sync-tests.sh` (the sync package, in its image);
  - `scripts/verify/semantic-models-mcp-tests.sh` (the shared Ossie package, in the agent's image).
- **Checks**: `python3 scripts/verify/docs-links.py`; `python3 scripts/verify/list-images.py --check`.
- **Code analysis**: none configured (CI runs only the vulnerability scan), so none is run.
- **This intent's tests**:
  - `tests/metabase/`, `tests/metabase_sync/`;
  - `tests/starrocks/test_starrocks_bi_users.py`, `test_product_access.py`, `test_starrocks_compose_contract.py`;
  - `tests/keycloak/test_metabase_sync_client_contract.py`, `tests/ldap/test_ldap_contract.py`;
  - `tests/operations/test_reset_lakehouse.py`, `test_vulnerability_scan.py`.

## Expected results
- All of this intent's tests pass.
- Property-based tests (Hypothesis, Partial: PBT-02, -03, -07, -08, -09) cover access derivation, the metric compiler round trip, membership plans, the permission and metadata planners and the BI user plan.
