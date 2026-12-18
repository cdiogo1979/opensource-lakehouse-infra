# Unit Test Instructions: openmetadata-starrocks-grants

```sh
python3 -m pytest -q tests/openmetadata/test_grants_model.py tests/openmetadata/test_grants_sync.py tests/openmetadata/test_runtime.py tests/starrocks
python3 -m pytest -q tests --ignore=tests/jupyterhub/test_unit2_token_broker.py   # host suite
```

- Property tests (Hypothesis, PBT-02/03/07): order independence, rows only on their own object, no `manual` row from the product files' grants alone (oracle: the StarRocks bootstrap's `role_grants`), one extra privilege gives exactly one `manual` row, schema coverage counts, inheritance on cycles, property round trip and no second write.
- PBT-08: on a failure Hypothesis prints the falsifying example and the `@seed` to reproduce it (`--hypothesis-seed=<n>`); its example database (`.hypothesis/`) replays failures on the next run.
