# Intent Summary: StarRocks FE Memory

## Intent
StarRocks FE Memory (`20261203-starrocks-fe-memory`)

## Objective
Give the StarRocks FE a container limit that fits its real footprint, so it is no longer OOM-killed when its heap fills.

## Date
2026-12-03

## Scope
compose.starrocks.yml, .env.example, infra/starrocks/conf/fe.conf, docs/reference/starrocks.md, tests/starrocks/test_starrocks_compose_contract.py.

## Units / workstreams
StarRocks runtime

## Major requirements
- FR-1 FE limit default 3g, heap unchanged.
- FR-2 native memory tracking.
- FR-3 test: limit >= heap + 1 GiB.
- FR-4 docs.

## Architecture and design decisions
- Raise the limit rather than shrink the heap (option 1): a smaller heap risks heap exhaustion as catalog caches grow.

## Implementation decisions
- Applied by recreating starrocks-fe alone, which also refreshes its single-file fe.conf mount, then lakehouse.sh start.

## Deviations
- None recorded

## Verification
construction/build-and-test/build-and-test-summary.md: 129 tests; live: FE recreated, healthy, 3 GiB limit, NMT active, start exit 0.

## Canonical documents updated
- aidlc-docs/knowledge/opensource-lakehouse-infra/application-design.md

## Superseded decisions
- STARROCKS_FE_MEMORY_LIMIT default 2g.

## Archived artifacts
- aidlc-docs/archive/20261203-starrocks-fe-memory/full-artifacts/aidlc-docs/current/inception/requirements/requirements.md
- aidlc-docs/archive/20261203-starrocks-fe-memory/full-artifacts/aidlc-docs/current/construction/build-and-test/build-and-test-summary.md
- aidlc-docs/archive/20261203-starrocks-fe-memory/full-artifacts/compose.starrocks.yml
- aidlc-docs/archive/20261203-starrocks-fe-memory/full-artifacts/infra/starrocks/conf/fe.conf

## Archive
- Full artifacts and audit snapshot: `aidlc-docs/archive/20261203-starrocks-fe-memory/full-artifacts/`
