# Deployment Instructions: OpenMetadata data products

All steps are manual and run on the platform host. No image, secret or Compose change is needed; three containers are restarted (step 1b). Prerequisite: the PR is merged by the user; the platform keeps running throughout.

## 1. Bring the merged code into the main checkout
- **Prerequisites**: PR merged; no other work in progress in the main checkout.
- **Execution**: in the main checkout, a fast-forward `git pull` on `main`. Do not switch branches or stash there while the platform runs.
- **Validation**: `git log -1` shows the merge; `grep '^domain:' data-products/*.yaml` lists `observability` and `Sales & Supply Chain`.
- **Failure handling**: if the pull is not a fast-forward, stop and resolve it before continuing.

## 1b. Restart the containers that mount `data_products.py` as a single file
The pull replaces `infra/products/data_products.py` with a new file (new inode); containers that bind that single file keep the old copy until they start again (this broke Airflow runs on 2026-11-26 and 2026-11-30).
- **Prerequisites**: step 1 done; no DAG run in progress (Airflow UI), so no task is cut off.
- **Execution**: `docker restart lakehouse-local-airflow-scheduler-1 lakehouse-local-airflow-api-server-1 lakehouse-local-polaris-group-reconciler-1` (the names on this host; check with `docker ps`). Also `jupyterhub` if it runs (`compose.jupyter.yml`). Directory mounts (`data-products/`, `lakehouse_openmetadata/`) and the sync DAG's one-off containers need nothing.
- **Validation**: `docker exec lakehouse-local-airflow-scheduler-1 grep -c domain_slug /opt/lakehouse/python/data_products.py` prints a number above 0; `scripts/lakehouse.sh status` is healthy.
- **Failure handling**: if a container does not come back, `scripts/lakehouse.sh start-airflow` (Airflow) or `scripts/lakehouse.sh start` (core) recreates it.

## 2. Converge the catalog
- **Prerequisites**: OpenMetadata healthy (`scripts/lakehouse.sh openmetadata-status`); host Python 3.10+ with PyYAML.
- **Execution**: `python3 scripts/operations/openmetadata-product-sync.py --dry-run`, then without `--dry-run` (or `scripts/lakehouse.sh openmetadata-status --sync-now`, or wait for the 03:00 UTC run).
- **Validation**: a second dry run prints `Nothing to change in OpenMetadata.`; `openmetadata-status` shows `observability: audit` and `Sales & Supply Chain: default`; teams are `Organization` and the six access groups.
- **Failure handling**: the sync exits 1 with the error and changes nothing else; rerun once OpenMetadata is healthy. It is idempotent. There is no automated rollback to Department teams and per-product domains; going back means reverting the merge and running the old sync, which recreates them.

## 3. Watch the next daily run
- **Execution**: after 03:00 UTC, `scripts/lakehouse.sh openmetadata-status`.
- **Validation**: task `access` succeeded; a dry run is still quiet.
