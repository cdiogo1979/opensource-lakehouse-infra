# Unit Test Instructions: openmetadata-glossary-stewardship

- Host: `python -m pytest -q -p no:cacheprovider tests --ignore=tests/jupyterhub` (needs pytest, Hypothesis, PyYAML; the mcp package for `tests/glossary_mcp/test_glossary_server.py`).
- Per unit: `tests/openmetadata/test_glossary_setup_{model,sync}.py` (unit 1); `tests/glossary_mcp/` (unit 2); `tests/librechat/test_glossary_steward_agent.py` and `test_librechat_module_contract.py` (unit 3).
- In the image: `scripts/verify/glossary-mcp-tests.sh`.
