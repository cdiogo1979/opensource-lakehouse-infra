# Build and Test Summary — Observability Docs (`20261203-observability-docs`)

Documentation only.
- Every relative link and anchor in README, docs/future-work.md, the platform admin journey and docs/reference/*.md resolves (script check).
- Facts checked against the code and the running platform (2026-12-03): `status` and `airflow-status` output line by line; retention (StarRocks staging 7 days, Polaris audit 30 days with `audit-purge`, lineage bucket 30 days, task logs 30 days with `airflow-log-cleanup`); audit product schedules (minutes 5, 20, 35, 50); the runbooks from incidents of 2026-12-02 and 2026-12-03 (API stall and killed attempts, expired storage credentials after sleep, RustFS disk-permit waits, lineage size, view refresh start).
- No secret, password, key or private endpoint in the page.
