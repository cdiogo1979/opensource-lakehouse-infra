# Unit Test Instructions: openmetadata-ai-agents

```sh
PATH="<venv shim>:$PATH" python3 -m pytest -q tests/openmetadata/test_agents_model.py tests/openmetadata/test_agents_sync.py tests/openmetadata/test_runtime.py
PATH="<venv shim>:$PATH" python3 -m pytest -q --ignore=tests/jupyterhub/test_unit2_token_broker.py tests   # host suite
```

- `test_agents_model.py` (13) holds the examples and the Hypothesis properties of business-rules.md (PBT-02, 03, 07, 08, 09):
  - the connector's names;
  - order independence;
  - no instructions in any body;
  - patch round trip and idempotence, plus convergence for stored references without names;
  - owners, people's descriptions, deletes.
- `test_agents_sync.py` (13) runs against a fake OpenMetadata and a fake connector. It covers:
  - first and second run;
  - skip and partial failure;
  - config and connection errors;
  - connector failure;
  - soft-delete and restore;
  - people's descriptions and hand-made applications;
  - missing data products;
  - the report, the probe and the status line.
- `test_runtime.py` checks:
  - the task order;
  - secrets and mounts, with one host path per bind;
  - the networks;
  - the optional LibreChat network;
  - that a missing required network still fails.
