# Operations

Reference for platform admins: status, reset, backup, secrets, and the bootstrap steps. Back to the [README](../../README.md). The task-ordered view: the [platform admin journey](../journeys/platform-admin.md).

## Status and stop

```sh
./scripts/lakehouse.sh status   # health of core, the enabled modules, the scheduled reconciler and the Polaris audit purge
./scripts/lakehouse.sh stop     # stops them; volumes and data are kept
```

`stop` stops the scheduled reconciler first, then the modules and core; `start` starts the reconciler again last, once the product bootstrap has set it up. `stop` also removes running Jupyter user servers. Their home volumes are kept. Airflow has its own `start-airflow` and `stop-airflow`; the LibreChat data agent has `start-librechat`, `librechat-status` and `stop-librechat`, and `stop` stops it too ([LibreChat data agent](librechat-agent.md)); Metabase has `start-metabase`, `metabase-status` and `stop-metabase`, and `stop` stops it too, before StarRocks ([Metabase BI](metabase.md)); OpenMetadata has `start-openmetadata`, `openmetadata-status [--sync-now]` and `stop-openmetadata`, and `stop` stops it too and pauses its sync DAG ([OpenMetadata catalog](openmetadata.md)). Avoid `docker compose ... down -v`: it deletes volumes. What each `status` line means, and how to investigate a problem: [Observability](observability.md).

### Broker run slots

When Airflow runs fail at `create_cluster` with "all its active-run slots are held", list the runs holding the token broker's slots (the scheduler holds the control credential; nothing secret is printed):

```sh
docker exec lakehouse-local-airflow-scheduler-1 python -c "import json; from lakehouse_dags.factory import _broker_request, _read_broker_control_token as t; print(json.dumps(_broker_request('GET', '/v1/runs', None, t()), indent=2))"
```

A slot whose run Airflow shows as finished is freed within `AIRFLOW_BROKER_RECONCILE_SECONDS` (default 300). The broker's `/metrics` shows `airflow_broker_active_runs` and `airflow_broker_reconciled_total`. Recreating `airflow-token-broker` drops every registration; do it only when no run is in flight.

### DAG processor re-parse loop

Symptom: `airflow-dag-processor` uses more than one CPU core and its log shows "setting next dagrun info" thousands of times a minute, usually after the Mac slept while runs were in flight. Airflow 3.3.2 then keeps re-parsing a bundle's `lakehouse.py` about every second instead of every 30 seconds.

Cause: a task that fails by heartbeat timeout sends a callback to the DAG processor tagged with the run's bundle commit. Airflow 3.3.2 records the callback as a second, never-finished parse of the same file, which hides the real one.

The image's `/opt/airflow/config/airflow_local_settings.py` drops that record after each batch of results (intent `20261206-dag-processor-callback-stats`). Check it is active:

```sh
docker logs lakehouse-local-airflow-dag-processor-1 2>&1 | grep 'callback-stats patch'
```

"installed for Airflow 3.3.2" means it is active; "Dropped callback-only parse stats" lines show it at work. If the loop still happens (for example the patch logged "skipped" after an Airflow upgrade), restart the processor, which clears its in-memory state:

```sh
docker restart lakehouse-local-airflow-dag-processor-1
```

## Reset the platform

The reset deletes all local platform state, so the next start begins from nothing:

```sh
./scripts/lakehouse.sh reset --dry-run   # list what would be deleted
./scripts/lakehouse.sh reset             # list it, then type "reset" to confirm
./scripts/lakehouse.sh reset --yes       # no prompt, for scripts
```

| Deleted | Kept |
|---|---|
| All `lakehouse-local` containers, including Jupyter user servers and Airflow Spark runs | Docker images |
| All platform volumes: realm and users, catalogs, buckets and objects, JupyterHub state and user homes, Jenkins home, Airflow metadata and task logs, StarRocks metadata and storage, LibreChat conversations and model copies, Metabase's database, model copies and sync state, and OpenMetadata's database and search index | Other projects' containers, volumes, and networks |
| The `lakehouse-local` networks | Tracked files in this repository |
| `.runtime/credentials`, `.runtime/container-mounts`, `.runtime/airflow-dag-bundles`, `.runtime/state` (secrets, certificates, bundles, applied product names); the LDAP directory (`ldap-data`) | Other `.runtime` entries, such as `.runtime/backups`, and the product files in `data-products/` |

**The reset cannot be undone.** Back up anything you want to keep first.
- **Prompts**: without a terminal, it refuses unless you pass `--yes`.
- **Failures**: if a step fails, fix the cause and rerun.
- **Afterwards**: start again with the two [Quick start](../../README.md#quick-start) steps. Step 2 recreates every product in `data-products/`, with empty buckets.

## Backup

- **Data**: stop the owning service, then back up its Docker volume with your usual volume backup method. The volumes are named `lakehouse-local_*`, for example `lakehouse-local_jenkins-home`, `lakehouse-local_rustfs-data`, and `lakehouse-local_ldap-data` (the users and password hashes; back it up with `lakehouse-local_keycloak-db-data`).
- **Credentials**: back up `.runtime/credentials/` separately, in encrypted storage.

## Secrets and rotation

- **Where they live**: all secrets are in `.runtime/credentials/` (directory mode `0700`, files `0600`). They are created once by `scripts/setup/prepare-runtime.py`, never printed, and never written into Compose files.
- **Container copies**: containers that cannot read host-private files get read-only copies in `.runtime/container-mounts/`.
- **Rotating a client secret** (RustFS, Jenkins, JupyterHub, Airflow, StarRocks):
  1. Write the new value to the file.
  2. Set the same value on the Keycloak client.
  3. Rerun `python3 scripts/setup/prepare-runtime.py`.
  4. Restart the service, for example `docker compose -f compose.core.yml up -d rustfs`.

  `infra/keycloak/bootstrap-realm.py` refuses to continue while the file and Keycloak disagree.
- **Checkpoint keys**: `./scripts/lakehouse.sh rotate-checkpoint-keys [--product FILE]` (see [Streaming checkpoints](streaming-checkpoints.md)).
- **Lineage keys**: `./scripts/lakehouse.sh rotate-lineage-keys [--product FILE]` (see [Spark lineage](spark-lineage.md)).
- **LibreChat data agent**: replace `.runtime/credentials/anthropic-api-key` (one line, `0600`), then run `./scripts/lakehouse.sh start-librechat`, which rewrites the container's secrets file ([LibreChat data agent](librechat-agent.md#configuration)).
- **Metabase**: rotate a BI user's password as described in [Metabase BI](metabase.md#configuration); its other secrets are listed there.
- **OpenMetadata**: its secrets are listed in [OpenMetadata catalog](openmetadata.md#configuration); `start-openmetadata` creates only missing ones. To rotate one, delete it from `.runtime/credentials/` and run `start-openmetadata` again (deleting the token key pair also replaces the bot tokens).
- **StarRocks catalog secret**: `python3 infra/starrocks/bootstrap-starrocks.py --recreate-catalogs` (see [StarRocks](starrocks.md#users)).
- **JupyterHub broker trust**: see [JupyterHub](jupyterhub.md). **Auth-state key**: do not regenerate it while Hub sessions must stay readable.
- **LDAP**:
  - **Keycloak's bind password** (`.runtime/credentials/ldap-keycloak-password`): change the file, then restart `ldap` (it re-hashes the bind entry at start) and rerun `python3 infra/keycloak/bootstrap-realm.py`, which updates and tests the provider.
  - **The LDAP admin password** (`ldap-admin-password`) is for recovery only.
  - **Certificates**: `python3 scripts/setup/prepare-ldap-certificates.py --rotate`, then restart `ldap`, Keycloak, and the StarRocks FE.

- **Polaris audit logins** (`.runtime/credentials/polaris-audit-reader-password`, `polaris-audit-purge-password`): delete a file and run `python3 scripts/setup/prepare-runtime.py`, then `./scripts/lakehouse.sh start`: the export bootstrap sets the new password, the purge service is recreated with it, and the StarRocks catalog `polaris_audit` is recreated with the reader's.
- **`polaris-db` certificates**: the server certificate is renewed from the same CA when it expires within 30 days (`prepare-polaris-db-certificates.py`, run by `prepare-runtime.py`); restart `polaris-db` afterwards. A changed Polaris configuration recreates Polaris at the next `start`.
- **Polaris upgrades**: drop the audit views first ([Polaris — audit capture](polaris.md#audit-capture)).
- **Airflow audit login** (`.runtime/credentials/airflow-audit-reader-password`): delete the file and run `./scripts/lakehouse.sh start` (it makes a new one and recreates the catalog `airflow_audit`), then `start-airflow` (the export sets the new password).
- **`airflow-postgres` certificates**: renewed like `polaris-db`'s (`prepare-airflow-db-certificates.py`, run by `prepare-runtime.py`); restart `airflow-postgres` afterwards (`start-airflow` does).
- **Airflow upgrades**: no audit step; `start-airflow` drops and re-creates the audit views around the migration ([Airflow — audit exposure](airflow.md#audit-exposure)).
- **StarRocks audit loader password** (`.runtime/credentials/srv-auditloader-password`): delete the file and run `python3 infra/starrocks/audit_capture.py` (or `./scripts/lakehouse.sh start`): it generates a new one, sets it on `srv-auditloader`, and reinstalls the AuditLoader plugin with it.
- **StarRocks `fe.conf` changes** (for example `audit_log_modules`) take effect when the FE restarts: `docker compose -f compose.core.yml -f compose.starrocks.yml up -d --force-recreate starrocks-fe`, then `./scripts/lakehouse.sh start` (or `python3 infra/starrocks/bootstrap-starrocks.py --runtime-only`); password logins recover within a reconciler cycle, as after any restart.

## Running bootstrap steps individually

`bootstrap-default-product.sh` runs these in order for every product file; each is idempotent, and the product steps also take `--product FILE` and `--dry-run`:

```sh
python3 infra/keycloak/bootstrap-realm.py               # realm, clients, product groups, missing users
./scripts/bootstrap/bootstrap-users.sh                   # reset the five users to their defaults
./scripts/bootstrap/bootstrap-polaris-realm.sh           # Polaris internal operator principal
python3 infra/rustfs/bootstrap-buckets.py                # buckets
python3 infra/rustfs/bootstrap-policies.py               # RustFS group policies
python3 infra/rustfs/bootstrap-checkpoint-keys.py        # checkpoint keys (users, policies, staged files)
python3 infra/polaris/bootstrap-catalogs.py              # catalogs and namespaces
python3 infra/polaris/bootstrap-product-authorization.py # Polaris grants
python3 infra/polaris/reconcile-keycloak-groups.py       # Polaris principals from Keycloak groups
docker compose -f compose.core.yml --profile scheduled-reconciliation up -d --build polaris-group-reconciler  # 5-minute sync
python3 scripts/verify/polaris-keycloak-auth.py          # writer token check
./scripts/bootstrap/smoke-spark.sh                       # Spark smoke tables
python3 infra/starrocks/bootstrap-starrocks.py           # StarRocks catalogs, MV databases, roles
python3 infra/starrocks/reconcile-starrocks-users.py     # StarRocks users from Keycloak groups
python3 infra/products/product-cli.py record --all       # lock the applied product names
```
