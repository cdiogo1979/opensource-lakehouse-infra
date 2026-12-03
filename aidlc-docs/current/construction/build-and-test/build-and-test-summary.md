# Build and Test — `20261203-starrocks-fe-memory`

| Check | Result |
|---|---|
| `tests/starrocks` and `tests/jenkins/test_compose_jenkins_contract.py` | 129 passed; the new test enforces `limit >= heap + 1 GiB` and the NMT flag |
| Live (after merge) | Pending: FE recreated with a 3 GiB limit, NMT summary readable, FE healthy |
