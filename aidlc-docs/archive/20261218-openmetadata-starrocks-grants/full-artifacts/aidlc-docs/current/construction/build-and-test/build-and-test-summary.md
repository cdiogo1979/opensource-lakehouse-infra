# Build and Test Summary: openmetadata-starrocks-grants

## Build Status
No image built; the task runs in the pinned ingestion image. Import check in that image: 204 product-file grants, 12 product roles, 8 platform users.

## Unit tests
- `tests/openmetadata/test_grants_model.py` (13, examples and properties) and `test_grants_sync.py` (8, fake OpenMetadata): pass.
- `pytest tests` (JupyterHub token broker module left out, pre-existing): **1335 passed, 7 skipped, 1 failed**. The failure is pre-existing and unrelated: `tests/workload_env/test_lakehouse_starrocks.py::test_settings_are_complete_or_refused_without_echoing_values` (Hypothesis finds `'²'` accepted as a port digit in `infra/workload-python/python/lakehouse_starrocks.py`); not changed by this intent.

## Integration tests (live, worktree code, 2026-12-18)
| Check | Result |
|---|---|
| Service user and role (step 1, applied with the platform's commands) | `openmetadata_grants` created, `srv-openmetadata-grants` created; 0 grants revoked |
| Run 1 | Property added to `table` and `databaseSchema`; 124 objects written (116 prod and uat tables and MVs, 8 schemas); 0 manual, 0 failed, 0 unparsed; about 7 s |
| Run 2 | `changed: 0` |
| Values | `tpch_nation`: Metabase, analyst, developer, owner, writer as `product` with group and team; `openmetadata_reader`, `role_platform_admin` as `platform`. `default_lh` schema: `USAGE (catalog lakehouse)`, schema privileges, `(all 18 tables)`. Audit MV: audit roles only |
| UI | The user checked OpenMetadata: "OM seems to to be working properly" |
| Hand-made grant (integration step 3) | Not run live: it needs a StarRocks admin login, which the session doesn't use. Covered by tests (`test_a_hand_made_grant_appears_as_manual_and_goes_when_revoked`, the one-extra-privilege property); the user can run it after deploy |

## Defects found and fixed
- Trial D-1: StarRocks expands wide grants per table, so the planned Scope column was dropped (decision recorded in trial-results.md).

## Overall Status
Ready for the deploy handoff. Until merge, the DAG (main's code) has no `grants` task; the property keeps today's values.

## After deploy (2026-12-18)
- Defect found on the first DAG run: the DAG keys volumes by host path, and the `grants` task bound `data_products.py` twice, dropping the runner's bind. Build and Test ran the container with separate `-v` flags and missed it. Fixed in #32; the DAG test now checks every task keeps the bind; the rerun in the DAG succeeded (124 objects, 0 changed, 0 failed).
- Platform finding (not this intent): the StarRocks FE restarts under host load averages of 150-470 (16:37, 17:37, 19:49) with Docker at 15.6 GiB, below the 20 GiB the CHANGELOG asks for with OpenMetadata.
