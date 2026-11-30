# Build and Test Summary — APK Version Pins

Intent `20261130-apk-version-pins`. PR #4 (merged into `main` 2026-11-30 09:44Z).

| Check | Result |
|---|---|
| `pytest` (host) | 765 passed, 3 skipped (new: exact-revision check in `tests/operations/test_vulnerability_scan.py`) |
| `docs-links.py` | no broken links |
| Local `--no-cache` builds | reconciler: `mariadb-client 11.8.10-r0`; LDAP: `openldap*` 2.6.8-r0 |
| Recreated containers | LDAP healthy; reconciler cycle succeeded (Polaris groups, StarRocks users) |
| Vulnerability scan, branch (`workflow_dispatch`, run 46391543801) | **success** (first since 2026-11-23); reconciler 45 packages, 5 fixable findings uploaded; LDAP 26 packages, 0 |
| Vulnerability scan, `main` push (run 46393400448) | **success** |

Verdict: verification complete. The open Dependabot alerts from upstream images are out of scope (a separate change).
