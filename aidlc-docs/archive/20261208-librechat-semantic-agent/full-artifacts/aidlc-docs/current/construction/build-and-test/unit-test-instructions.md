# Unit and Contract Test Execution

## Run
- **Host suite**: `python -m pytest -q tests --ignore=tests/jupyterhub/test_unit2_token_broker.py`. Use a venv with `tests/requirements-pbt.txt` installed. The excluded module imports JupyterHub and runs only in its image.
- **In-image suites**:
  - `scripts/verify/semantic-models-mcp-tests.sh` (model server);
  - `scripts/verify/starrocks-mcp-tests.sh` (StarRocks MCP launcher, statement guard).
- **This intent's tests**:
  - `tests/semantic_models_mcp`, `tests/starrocks_mcp`;
  - `tests/starrocks/test_starrocks_agent_logins.py`;
  - `tests/keycloak/test_agent_clients_contract.py`;
  - `tests/librechat/`.

## Expected results
- All of this intent's tests pass.
- Property-based tests (Hypothesis, Partial) cover the statement guard, the dialect rewriting and the model round trips.
