# Security Test Instructions — Polaris Audit Capture

| Rule | Check | Result reference |
|---|---|---|
| SECURITY-01 | I-1, I-3, I-4 (TLS required and verified for the new logins) | summary |
| SECURITY-03, -12 | no password in logs: `docker logs` of export init, purge, Polaris; `SHOW CREATE CATALOG` (I-6); `.runtime/state` holds a fingerprint only | summary |
| SECURITY-06 | I-4, I-7 (reader, purge, product roles least privilege) | summary |
| SECURITY-10, -13 | driver SHA-256 checked against the lock (unit tests; a tampered jar stops the catalog step) | unit tests |
| SECURITY-15 | export failure warns, Polaris unaffected; catalog failure warns (unit tests, observed during the 14:29Z failure: the export still ran after Polaris recovered) | summary |
Exceptions (platform-wide, owner platform team): encryption at rest, Polaris's own DB connection without server verification, no alerting on failed logins.
