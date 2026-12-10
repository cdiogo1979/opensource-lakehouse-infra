# Release Facts (Code Generation Step 1)

The source for `CHANGELOG.md`, the evolution phases and the upgrade notes. Collected 2026-12-10 from git (`origin/release-1.0`, `origin/release-1.1`, main 44cd5bc), the intent summaries and deploy documents in `aidlc-docs/archive/`, and the companion repositories' `origin/main` (read only).

## Releases
| Release | Branch head | Date | Intents |
|---|---|---|---|
| 1.0 | `origin/release-1.0` 9635342 | 2026-11-13 | 42 |
| 1.1 | `origin/release-1.1` 1508f03 | 2026-12-03 | 7 |
| 1.2 | main at this intent's merge | 2026-12-10 | 6, plus this intent |

## Intent to release
A release is the first branch that contains the intent's archive.

| Intent | Release | Title |
|---|---|---|
| `20261023-hive-dremio-kerberos` | 1.0 | Hive, Kerberos, Dremio, RustFS, and JupyterHub PoC |
| `20261024-integrate-starrocks-oss` | 1.0 | Integrate StarRocks OSS |
| `20261024-remove-dremio-cleanup` | 1.0 | Remove Dremio and Clean the Project |
| `20261026-integrate-airflow-jenkins-spark` | 1.0 | Integrate Airflow, Jenkins, and per-run Spark workloads |
| `20261027-central-identity-environment-roles` | 1.0 | Central Identity and Environment-Scoped Lakehouse Access |
| `20261028-jupyterhub-polaris-developer-token` | 1.0 | JupyterHub Developer and Analyst Access |
| `20261028-keycloak-polaris-catalog-bootstrap` | 1.0 | Keycloak and Polaris Default Data Product Bootstrap |
| `20261028-polaris-database-path-layout` | 1.0 | Polaris Database Path Layout |
| `20261029-airflow-keycloak-sso` | 1.0 | Airflow Keycloak SSO |
| `20261029-airflow-polaris-writer` | 1.0 | Airflow Polaris Writer Identity |
| `20261030-rustfs-keycloak-oidc` | 1.0 | RustFS Keycloak OIDC Login |
| `20261031-environment-reset-bootstrap-users` | 1.0 | Environment Reset and Bootstrap Users |
| `20261031-jenkins-keycloak-sso` | 1.0 | Jenkins Onboarding and Keycloak SSO |
| `20261109-cleanup-modular-compose` | 1.0 | Cleanup and Modular Compose |
| `20261109-data-product-airflow-bundles` | 1.0 | Data Product Airflow Bundles |
| `20261109-data-product-and-user-scripts` | 1.0 | Data Product and User Scripts |
| `20261109-starrocks-integration` | 1.0 | StarRocks Integration |
| `20261109-starrocks-ldap-login` | 1.0 | StarRocks LDAP Login |
| `20261110-data-product-jenkins-pipelines` | 1.0 | Data Product Jenkins Pipelines |
| `20261110-platform-dag-factory` | 1.0 | Platform DAG Factory |
| `20261110-platform-spark-session-helper` | 1.0 | Platform Spark Session Helper |
| `20261110-repository-rename` | 1.0 | Repository Rename |
| `20261110-shared-workload-requirements` | 1.0 | Shared Workload Requirements |
| `20261111-airflow-task-params` | 1.0 | Airflow Task Parameters |
| `20261111-data-products-reference` | 1.0 | Data Products Reference |
| `20261111-documentation-restructure` | 1.0 | Documentation Restructure |
| `20261111-mv-promotion` | 1.0 | Materialized View Promotion |
| `20261111-reconciler-starrocks-recovery` | 1.0 | Reconciler and StarRocks Recovery |
| `20261111-spark-s3-checkpoints` | 1.0 | Spark S3 Checkpoints |
| `20261111-starrocks-metadata-access` | 1.0 | StarRocks Metadata Access |
| `20261111-workflow-subprojects` | 1.0 | Workflow Subprojects |
| `20261112-archive-manifests` | 1.0 | Archived Manifests Hidden from Dependabot |
| `20261112-built-image-os-upgrades` | 1.0 | Built Image OS Upgrades |
| `20261112-infra-vulnerability-coverage` | 1.0 | Infra Vulnerability Coverage |
| `20261112-jupyter-vulnerabilities` | 1.0 | Jupyter Vulnerabilities |
| `20261112-scan-alert-locations` | 1.0 | Scan Alert Locations |
| `20261112-scan-fixable-only` | 1.0 | Code Scanning Fixable Findings Only |
| `20261112-scan-stale-targets` | 1.0 | Scan Stale Targets |
| `20261112-spark-base-image` | 1.0 | Spark Base Image |
| `20261112-spark-image-hardening` | 1.0 | Spark Image Hardening and Built-Image Scanning |
| `20261112-stop-reconciler` | 1.0 | Stop and Start the Scheduled Reconciler |
| `20261113-airflow-python-packages` | 1.0 | Airflow and Broker Python Packages |
| `20261125-starrocks-audit-capture` | 1.1 | StarRocks Audit Capture |
| `20261126-polaris-audit-capture` | 1.1 | Polaris Audit Capture |
| `20261130-airflow-audit-exposure` | 1.1 | Airflow Audit Exposure |
| `20261130-airflow-run-hygiene` | 1.1 | Airflow Run Hygiene |
| `20261130-apk-version-pins` | 1.1 | APK Version Pins |
| `20261202-spark-openlineage-capture` | 1.1 | Spark OpenLineage Capture |
| `20261203-dag-one-active-run` | 1.2 | DAG One Active Run |
| `20261203-observability-docs` | 1.1 | Observability Docs |
| `20261203-starrocks-fe-memory` | 1.2 | StarRocks FE Memory |
| `20261205-broker-run-reconcile` | 1.2 | Broker Run Reconcile |
| `20261206-dag-processor-callback-stats` | 1.2 | DAG Processor Callback Stats |
| `20261208-librechat-semantic-agent` | 1.2 | LibreChat Semantic Agent |
| `20261209-metabase-bi` | 1.2 | Metabase BI |

## Changes between releases (upgrade notes)

### 1.0 to 1.1
- `.env.example`: no new keys.
- New `lakehouse.sh` command: `rotate-lineage-keys`.
- New services:
  - `polaris-audit-export-init` and `polaris-audit-purge` (core);
  - `airflow-audit-export-init` and `airflow-log-cleanup` (Airflow).
- New networks `polaris-audit` and `airflow-audit`; new volumes `airflow-logs` and `starrocks-fe-plugins`.
- From the deploy documents:
  - **StarRocks audit capture**: `start` rebuilds the Spark runtime, Jupyter single-user and JupyterHub images and recreates the StarRocks FE (briefly unavailable) and JupyterHub. `create-data-product.sh data-products/audit.yaml` creates the audit product. `start-airflow` recreates the Airflow containers. Users restart their Jupyter servers to get the StarRocks settings.
  - **Polaris audit capture**: `start` restarts `polaris-db` (now TLS) and Polaris and creates the export, the purge, the `polaris_audit` catalog and its grants; then `start-airflow`. Before a future Polaris upgrade, drop the `audit_export` schema first.
  - **Airflow audit exposure**: `start-airflow` brings `airflow-postgres` up with TLS, drops and re-applies the audit views around the migration, and creates the `airflow_audit` catalog.
  - **Airflow run hygiene**: task logs are kept in the `airflow-logs` volume from then on.
  - **apk version pins**: LDAP and the reconciler are rebuilt and recreated.
  - **Spark lineage**: the bucket `lakehouse-lineage` and per-product-environment write keys are created by `start`, and `rotate-lineage-keys` rotates them.

### 1.1 to 1.2
- `.env.example`:
  - new keys `STARROCKS_AGENT_SUBNET` (10.250.250.0/24), `STARROCKS_BI_SUBNET` (10.250.251.0/24), `LIBRECHAT_HOST_PORT` (3080) and `METABASE_HOST_PORT` (3000);
  - `STARROCKS_FE_MEMORY_LIMIT` default 2g to 3g.
- New `lakehouse.sh` commands: `start-librechat`, `stop-librechat`, `librechat-status`, `start-metabase`, `stop-metabase`, `metabase-status [--sync-now]`.
- New Compose files:
  - `compose.librechat.yml`: services `librechat`, `librechat-mongodb`, `semantic-models-mcp`, `starrocks-mcp`;
  - `compose.metabase.yml`: services `metabase`, `metabase-db`, `metabase-sync`.
- New networks:
  - LibreChat: `librechat`, `librechat-egress`, `librechat-identity`;
  - Metabase: `metabase`, `metabase-egress`, `metabase-identity`, `metabase-web`;
  - StarRocks: `starrocks-agent`, `starrocks-bi`.
- New volumes: `librechat-mongodb`, `semantic-models-cache`, `metabase-db-data`, `metabase-models-cache`.
- From the deploy documents:
  - **FE memory**: recreate `starrocks-fe` once so it gets the 3 GiB limit (`start` does this when the limit changes).
  - **Broker run reconcile**: with no run in flight, `start-airflow` rebuilds and recreates the token broker.
  - **DAG processor callback stats**: with no run in flight, `start-airflow` rebuilds Airflow with the patch.
  - **DAG one active run**: no restart (`lakehouse_dags` is a directory mount).
  - **LibreChat**:
    - the Anthropic API key is an input, in `.runtime/credentials/anthropic-api-key` (0600);
    - `start` creates the StarRocks OAuth2 client secret, restarts the FE with `oauth2_*` settings and creates the agent logins;
    - `start-librechat` starts the module.
  - **Metabase**:
    - the first `start-metabase` recreates LDAP, Keycloak and the StarRocks FE once, so they join the module's networks;
    - it creates the Keycloak client `metabase-sync`, the LDAP entry `cn=metabase`, and the BI users and roles.
- **All releases**: stop the platform before switching the main checkout's branch (single-file mounts).

## Companion repositories (by date; they have no release branches)
| Release | `opensource-lakehouse-sample-dp` | `opensource-lakehouse-audit-dp` |
|---|---|---|
| 1.0 | `20261111-tpch-medallion` (TPC-H bronze and silver), `notebook-task-args`, `silver-lookback-trigger`, `sample-dependency-alerts` | none (started 2026-11-25) |
| 1.1 | `20261202-tpch-silver-lineage` (silver merge in one pass, for lineage) | the four audit sources: `starrocks-query-audit` (11-25), `polaris-catalog-audit` (11-26), `airflow-job-audit` (11-30), `spark-lineage-audit` (12-02) |
| 1.2 | the tpch Apache Ossie model (`semantic_models/tpch/tpch.yml`, 2026-12-02, on uat and main 12-03; intent `20261130-tpch-semantic-model` open at its Deploy handoff) | `20261203-audit-semantic-models` (Ossie models for the four sources), `20261203-observability-product-docs`, `20261204-airflow-silver-drop-copy-task` |
