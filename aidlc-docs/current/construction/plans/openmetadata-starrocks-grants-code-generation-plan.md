# Code Generation Plan: openmetadata-starrocks-grants

This plan is the single source of truth for Code Generation.
- **Unit**: `openmetadata-starrocks-grants` (one unit; traces to FR and BR-G ids).
- **Workspace**: worktree `../infra-om-grants`, branch `om-grants`. Code goes at the workspace root, never in `aidlc-docs/`.
- **Platform**: runs from the main checkout. It is touched only by the trial in step 2, and that trial is reverted if the gate fails.

## Steps

### Step 1: Service user and role (FR-1, NFR-1, BR-G1)
- [x] `infra/starrocks/starrocks_common.py`:
  - add `OPENMETADATA_GRANTS_USER = "srv-openmetadata-grants"`, `OPENMETADATA_GRANTS_ROLE = "openmetadata_grants"` and `GRANT_VIEWS`;
  - list the user in `openmetadata_users_of`;
  - give the role `table_readers` access to `default_catalog` `sys.grants_to_roles`, `sys.grants_to_users` and `sys.role_edges`. That is the existing `USAGE` plus `SELECT ON TABLE` form, so it needs no new grant form in the bootstrap.
- [x] `scripts/setup/prepare-openmetadata.py`: add the password file `starrocks-openmetadata-grants-password` (0600, generated once), and the reconciler mapping as for the lineage user.
- [x] Tests (`tests/starrocks/`, `tests/openmetadata/test_runtime.py`):
  - the role holds exactly those grants;
  - the user is managed and has the ingestion host pattern;
  - the password file is listed.

### Step 2: Trial on the running platform (gate)
- [x] GT-1:
  - apply step 1 with the platform's own commands from this worktree: `prepare-openmetadata`, then a StarRocks role run, then the user reconciler. There is no root login from the session.
  - as `srv-openmetadata-grants`, read the three `sys` views;
  - record the row forms for the Iceberg catalog grants, `ALL ... IN DATABASE`, `ALL`, MV grants, role edges and direct user grants;
  - check whether `ALL TABLES` covers views.
  - If `SELECT` alone is refused, stop and bring the options to you, for example `user_admin`.
- [x] GT-2 (admin token):
  - add a `table-cp` property `aidlcTrialGrants` to `table` and `databaseSchema`;
  - patch one table and one schema with the sync bot;
  - read the values back, and find the column and row limits;
  - remove the trial values afterwards. The property definition may stay, because 2.1.1 can't delete one cleanly; it is recorded.
- [x] GT-3: with `/v1/permissions/...?user=maria-owner` and a developer user, check whether `EditCustomFields` is allowed on product tables.
- [x] Record the results in `construction/openmetadata-starrocks-grants/trial-results.md`. **Gate**: show the results and adjust the design before step 3. Passed 2026-12-18 with decision D-1 (drop scope).

### Step 3: Pure model `grants_model.py` (BR-G1 to BR-G6)
- [x] `infra/openmetadata/lakehouse_openmetadata/grants_model.py`:
  - `GrantRow`, `RoleEdge`, `CatalogObject`, `AccessRow`;
  - `parse_grant_rows`, `inherited`, `classify`, `effective`, `access_rows`, `to_property`, `from_property`, `needs_patch`;
  - grantee classes built from `starrocks_common.build_model`, and the desired set from the bootstrap's `role_grants`. These are imported, not copied; if the container can't import them, they move into a shared module in this step.
- [x] Tests in `tests/openmetadata/test_grants_model.py`, with generators in `om_strategies.py` (PBT-07):
  - example tests for each rule;
  - PBT-02 round trip;
  - PBT-03 invariants: sorted and unique, order-free, rows only on their own object and correct schema coverage counts (D-1), cycle termination;
  - the oracle check: no `manual` rows from exactly the desired set;
  - one extra privilege gives exactly one `manual` row;
  - idempotence of `needs_patch`;
  - seeds logged (PBT-08).

### Step 4: Task `grants` (BR-G6, BR-G7, FR-6, FR-7)
- [x] `infra/openmetadata/lakehouse_openmetadata/grants.py`: read StarRocks per environment, list the catalog objects, ensure the property, patch changed objects, and print counts. Exit codes follow BR-G7.
- [x] `__main__.py`: the `grants` task. `configs.py` or `om_client.py` gets helpers only if needed.
- [x] Tests in `tests/openmetadata/test_grants_sync.py`:
  - a fake OpenMetadata, as in `test_access_sync.py`, plus fake StarRocks rows;
  - a second run makes no writes;
  - a revoked grant clears;
  - one environment failing leaves its values and exits 1;
  - unparsed rows are counted.

### Step 5: DAG and status (FR-6, FR-9, BR-G9)
- [x] `infra/airflow/platform_dags/openmetadata_sync.py`: task `grants` after `access` (`none_failed`). It gets the grants password secret and StarRocks access, as the metadata tasks do (ingest network). `TASK_SECRETS` gains `grants`.
- [x] `scripts/operations/openmetadata-status.py`: last run of `grants`, and the number of `manual` rows.
- [x] Tests: DAG wiring (task order, mounts, networks) and the status output.

### Step 6: Docs and records (FR-9)
- [x] `docs/reference/openmetadata.md`: an "Access grants" section with its columns, origins and refresh.
- [x] `docs/reference/starrocks.md`: the new service user.
- [x] Journeys: the product owner journey's governance section (reading the grants, what `manual` means), and the platform admin journey (where to look; the deploy steps for the new user).
- [x] `docs/future-work.md`: mark the item done and keep what is still open.
- [x] `CHANGELOG.md`: Unreleased entries under Added and Upgrade.
- [x] Canonical knowledge stays for closure.
- [x] Also: `scripts/lakehouse.sh` comment on the roles `start-openmetadata` creates; `docs/reference/starrocks.md` and the CHANGELOG upgrade step (rerun `start-openmetadata`).

## Traceability
| Step | Requirements | Rules |
|---|---|---|
| 1 | FR-1, NFR-1 | BR-G1 |
| 2 | open points | GT-1, GT-2, GT-3 |
| 3 | FR-3, FR-4, FR-5, NFR-4 | BR-G2 to BR-G6 |
| 4 | FR-2, FR-6, FR-7, NFR-2, NFR-3 | BR-G6, BR-G7 |
| 5 | FR-6, FR-9 | BR-G9 |
| 6 | FR-8, FR-9 | BR-G8 |
