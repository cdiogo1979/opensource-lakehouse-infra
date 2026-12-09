# Code Generation Plan: Metabase BI (`20261209-metabase-bi`)

Unit `metabase-bi`.
- Designs: `inception/application-design/application-design.md` (C1 to C5, D-1 to D-8) and `construction/metabase-bi/functional-design/functional-design.md` (BR-1 to BR-12).
- Branch `metabase-bi`, worktree `../infra-metabase`. The platform keeps running from the main checkout.

## Steps

- [x] 1. **Trial**: a throwaway Metabase v0.65.6 with the community driver.
  - Setup:
    - container `mb-trial` on the core and StarRocks networks, H2;
    - the StarRocks connection logs in as a bootstrap **person** (`joe-developer`, LDAP password over TLS), so no StarRocks root login or temporary user is needed;
    - LDAP sign-in uses Keycloak's bind only inside the throwaway container, never stored.
  - It checks:
    - T-10, foreign-key joins;
    - the API endpoints (setup, settings, API keys, database, field, table, metric cards, permissions graph, membership, collections);
    - the OSS permission values;
    - membership after an LDAP sign-in;
    - the `-- Metabase:: userID` remark in StarRocks' audit log (read as `platform-admin`);
    - `_FILE` secrets;
    - LDAP CA trust;
    - memory.
  - Results go to `inception/trial/trial-findings.md`. Then the container, its volume and the trial files are removed.
  - **Gate**: if metric cards or API keys aren't in OSS, or T-10 fails, present the design change.
  - Done 2026-12-09: gate passed (M-1, M-6, M-8). Six design adjustments applied to the application and functional designs (DOC-01). Container and trial secrets removed.
- [ ] 2. **Shared Ossie package**:
  - make `infra/semantic-models-mcp/` installable (`pyproject.toml`, package `semantic_models_mcp`), with no behaviour change;
  - the model server image installs it the same way;
  - `scripts/verify/semantic-models-mcp-tests.sh` still passes.
- [ ] 3. **StarRocks BI identities** (BR-10):
  - `starrocks_common.py`: the BI subnet setting and pattern, and the overlap check;
  - `bootstrap-starrocks.py`: the `bi-<product>-<env>` roles and grants;
  - `reconcile-starrocks-users.py`: the BI user plan, rendering, `--rotate-bi`, and the scheduled mode that creates nothing;
  - `compose.starrocks.yml`: network `starrocks-bi` joined by the FE;
  - `.env.example`: `STARROCKS_BI_SUBNET`;
  - tests in `tests/starrocks/`.
- [ ] 4. **Identity additions** (C5):
  - `realm-contract.json` and `bootstrap-realm.py`: client `metabase-sync` (service account with `view-users` and `query-groups`), with `--metabase-sync-secret-file`;
  - LDAP: the `cn=metabase` bind entry and ACL (read people, no passwords), seeded idempotently;
  - `compose.core.yml`: network `metabase-identity` joined by `ldap` and `keycloak`;
  - tests in `tests/keycloak/` and `tests/ldap/`.
- [ ] 5. **Metabase image and module** (C1):
  - `infra/metabase/Dockerfile`: pinned digest, OS upgrade, the vendored driver with `SHA256SUMS` checked, non-root;
  - `infra/metabase/plugins/`;
  - `compose.metabase.yml`: three services, profile `metabase`, limits, networks, volumes, loopback port;
  - `scripts/setup/prepare-metabase.py`: secrets (0600), mounts, `metabase.env`.
- [ ] 6. **Bootstrap** (BR-11): `infra/metabase/bootstrap-metabase.py`, covering setup, LDAP, password sign-in, the API key, the connections and "All Users". Unit tests use a fake API.
- [ ] 7. **Sync** (C2, BR-1 to BR-9): `infra/metabase/sync/`.
  - Package `metabase_sync`: `config`, `metabase_api`, `keycloak_groups`, `access`, `mapping`, `metric_compiler`, `membership`, `planner`, `apply`, `cycle`, `__main__` (`--once`).
  - Its `Dockerfile` (Python 3.12 digest, OS upgrade, the shared package installed, non-root) and pinned `requirements.txt`.
- [ ] 8. **Sync tests** in `tests/metabase_sync/`:
  - PBT for access, the metric compiler round trip, mapping and the planner;
  - fixtures: every tpch and audit metric compiles;
  - apply and cycle against a fake API;
  - `scripts/verify/metabase-sync-tests.sh` runs them in the image.
- [ ] 9. **`scripts/lakehouse.sh`**:
  - `start-metabase` (the C4 order), `stop-metabase`, and `metabase-status` with `--sync-now`;
  - `stop` stops the module first;
  - `reset-lakehouse.py` covers its volumes, networks and secrets;
  - the vulnerability scan list gets both images.
- [ ] 10. **Contract tests** in `tests/metabase/`:
  - Compose: pins, limits, the loopback port, internal networks, profile;
  - secrets never in Compose values;
  - the `lakehouse.sh` commands and `prepare-metabase.py` (file modes, values never printed);
  - the realm contract;
  - updates to the module list, reset and scan-list tests.
- [ ] 11. **Docs** (FR-5):
  - `docs/reference/metabase.md`;
  - the README (components, quick start, references, limitations);
  - `components.md`, `security.md`, `identity.md`, `scripts.md`, `limitations.md`, `vulnerability-alerts.md`, `data-products.md`, `operations.md`, `starrocks.md`;
  - the analyst, owner and admin journeys.
- [ ] 12. **Knowledge** (DOC-01):
  - `application-design.md`;
  - new `functional-design/metabase-bi.md`;
  - `starrocks-sql-access.md` (BI users), `lakehouse-product-access.md` (Metabase groups), `librechat-data-agent.md` (the shared package).
- [ ] 13. **Run** the host tests, the in-image suites and the docs link check, and record the results.

## Traceability

| Requirement | Steps |
|---|---|
| FR-1 module | 1, 5, 6, 9, 10 |
| FR-2 connections and identities | 1, 3, 6 |
| FR-3 groups and permissions | 1, 4, 7, 8 |
| FR-4 model sync | 1, 2, 7, 8 |
| FR-5 docs | 11, 12 |
| NFR-1 secrets | 5, 6, 10 |
| NFR-2 network | 3, 4, 5 |
| NFR-3 data exposure | 3, 7, 8 (access invariant) |
| NFR-4 memory | 1, then Build and Test |
| NFR-5 tests | 3, 4, 6, 8, 10, 13 |
