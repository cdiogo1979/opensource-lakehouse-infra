# Deployment Instructions: OpenMetadata StarRocks grants

All steps are manual and run on the platform host. No image or Compose change; one new secret file and StarRocks user (already created on this host in Build and Test; the steps are idempotent). One container is restarted (step 2). Prerequisite: the PR is merged by the user; the platform keeps running throughout.

## 1. Bring the merged code into the main checkout
- **Prerequisites**: PR merged; no other work in progress in the main checkout.
- **Execution**: in the main checkout, a fast-forward `git pull` on `main`. Do not switch branches or stash there while the platform runs.
- **Validation**: `git log -1` shows the merge; `ls infra/openmetadata/lakehouse_openmetadata/grants.py` exists.
- **Failure handling**: if the pull is not a fast-forward, stop and resolve it before continuing.

## 2. Restart the reconciler that mounts `starrocks_common.py` as a single file
The pull replaces `infra/starrocks/starrocks_common.py` (new inode); `polaris-group-reconciler` keeps the old copy until it starts again. `data_products.py` is unchanged, so Airflow and JupyterHub need nothing; the DAG file (`platform_dags/`) and the runner package are directory mounts.
- **Execution**: `docker restart lakehouse-local-polaris-group-reconciler-1`.
- **Validation**: `docker exec lakehouse-local-polaris-group-reconciler-1 grep -c srv-openmetadata-grants /opt/lakehouse/starrocks/starrocks_common.py` prints 1; `scripts/lakehouse.sh status` is healthy.
- **Failure handling**: `scripts/lakehouse.sh start` recreates it.

## 3. Secret, role and user
- **Execution**: `scripts/lakehouse.sh start-openmetadata` (idempotent; creates `starrocks-openmetadata-grants-password` if missing, the role `openmetadata_grants`, the user `srv-openmetadata-grants`, and triggers a sync).
- **Validation**: its output names `openmetadata_grants` as present (no "would be created") and the user reconciler reports `created []` or `['srv-openmetadata-grants']`.
- **Failure handling**: rerun once StarRocks and OpenMetadata are healthy.

## 4. First run
- **Execution**: the sync triggered by step 3, or `scripts/lakehouse.sh openmetadata-status --sync-now`.
- **Validation**: in Airflow, `platform-openmetadata_sync` task `grants` succeeded after `access`; `openmetadata-status` shows `Access grants: on 124 schemas and tables; 0 manual row(s)` (counts as of 2026-12-18); a table page in OpenMetadata shows the "Access grants" property.
- **Failure handling**: the task fails without changing stored values; its log names the cause (StarRocks login or a refused write). Rollback: revert the merge; the property stays with its last values (remove it from the table and schema types as admin if wanted).

## 5. Optional: hand-made grant check
As platform admin in a StarRocks client: `CREATE ROLE aidlc_trial_grants; GRANT SELECT ON TABLE lakehouse.default_lh.tpch_nation TO ROLE aidlc_trial_grants;`, then `openmetadata-status --sync-now`: `tpch_nation` and `default_lh` show a `manual` row and the status line counts 2. `DROP ROLE aidlc_trial_grants;` and sync again: the rows are gone.
