# Unit Test Instructions — Polaris Audit Capture

`python3 -m pytest -q tests --ignore=tests/jupyterhub/test_unit2_token_broker.py` (that file needs `tornado`; run it with `scripts/verify/broker-unit-tests.sh`, unaffected here).

New: `tests/polaris/test_audit_capture_and_export.py` (capture keys and event list, merge idempotence property, certificate script with real OpenSSL, `pg_hba` order, export SQL contract, purge bounds, Compose and `lakehouse.sh` contracts), `tests/starrocks/test_polaris_audit_catalog.py` (driver lock and checksum, catalog properties and decisions with a fake runner, grants and their rendering, Hypothesis properties: lock and properties round trips, fingerprint, grants by level).
Changed: compose-module, StarRocks compose, platform-source, audit-capture order and Spark session tests.
