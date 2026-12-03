# Build and Test — `20261203-starrocks-fe-memory`

| Check | Result |
|---|---|
| `tests/starrocks` and `tests/jenkins/test_compose_jenkins_contract.py` | 129 passed; the new test enforces `limit >= heap + 1 GiB` and the NMT flag |
| Live (2026-12-03) | Main checkout fast-forwarded (44a9216); `starrocks-fe` recreated alone (`--force-recreate --no-deps`), healthy, `mem_limit` 3 GiB; `lakehouse.sh start` exit 0 (LDAP password login set again); NMT summary just after start: committed 780 MB (heap 374 of 1280, class metadata 145, code 59, GC 61); `status`: StarRocks, reconciler and audit capture healthy |
