# Changelog

What changed in each release of the platform, newest first. Each release is a branch, `release-x.y`, with a tag, `vx.y`; `main` carries the next release. Each line links the intent that made the change, where the design and test record live. Why the platform looks the way it does: [Platform evolution](docs/evolution.md). How entries are added: [AI-DLC](docs/reference/aidlc.md#the-change-log).

Changes are grouped as Added, Changed, Fixed, Security and Removed. Each release ends with upgrade steps and what the companion repositories delivered for it:
- [opensource-lakehouse-sample-dp](https://github.com/cdiogo1979/opensource-lakehouse-sample-dp), the sample data product;
- [opensource-lakehouse-audit-dp](https://github.com/cdiogo1979/opensource-lakehouse-audit-dp), the audit (observability) data product.

## Unreleased

### Added
- **OpenMetadata catalog**, an optional module (`compose.openmetadata.yml`; `start-openmetadata`, `stop-openmetadata`, `openmetadata-status [--sync-now]`):
  - OpenMetadata 2.1.1 with its own Postgres and OpenSearch, on `localhost:8585`, with Keycloak sign-in;
  - a daily platform DAG, `platform-openmetadata_sync`, ingests the products' StarRocks tables, views and MVs (prod and uat), Metabase dashboards and charts, and every Airflow DAG with its runs, plus profiles and sample rows of the tables that changed since their last profile (all of them weekly);
  - it publishes the latest table and column lineage from the audit product's gold lineage tables, and the lineage of views and MVs from their definitions;
  - domains, teams, admins, owners and who sees data values follow the product files and Keycloak groups.

  ([OpenMetadata](aidlc-docs/archive/20261217-openmetadata/intent-summary.md))
- **Data products in the catalog**: each product is an OpenMetadata data product, in the domain named by a new optional `domain` field of its product file (a display name such as `Sales & Supply Chain`; several products may share it; the product name when absent). `create-data-product.sh` and `remove-data-product.sh` update the catalog as their last step (`scripts/operations/openmetadata-product-sync.py`), and skip it with a notice when OpenMetadata is not running; the daily sync keeps it converged. `default` is in `Sales & Supply Chain` and `audit` in `Platform Observability`. A domain keeps the display name it was created with: OpenMetadata 2.1.1 ignores later respellings, which the sync reports as a note. ([OpenMetadata data products](aidlc-docs/archive/20261218-openmetadata-data-products/intent-summary.md))
- **Schemas in data products**: each product's namespaces and MV databases (OpenMetadata schemas) join its domain and data product, with its owner and tags, and developers may edit them. Databases are StarRocks catalogs shared by all products and stay unassigned. ([OpenMetadata data products](aidlc-docs/archive/20261218-openmetadata-data-products/intent-summary.md))
- **A glossary per domain in OpenMetadata**, named and linked like the domain. The owners of the domain's products manage its terms (role `lakehouse-glossary-owner`); everyone reads it. A glossary with terms is never deleted by the platform. ([OpenMetadata data products](aidlc-docs/archive/20261218-openmetadata-data-products/intent-summary.md))
- **StarRocks access grants in OpenMetadata**: each product schema, table and MV (prod and uat) shows an "Access grants" property read daily from StarRocks, hand-made grants included: grantee, Keycloak group and team, privileges, origin (`product`, `platform`, `manual`) and whether it is grantable. A new task `grants` in `platform-openmetadata_sync` reads them as `srv-openmetadata-grants`, which may only read StarRocks' grant views; `openmetadata-status` counts the `manual` rows. ([OpenMetadata StarRocks grants](aidlc-docs/archive/20261218-openmetadata-starrocks-grants/intent-summary.md))
- **Glossary Steward**, a second agent in the LibreChat module for data product owners: it onboards each table (layer, lifecycle and a description in the owner's words), builds the domain's glossary in OpenMetadata (typed terms with relations), maps every column to a term or marks it not relevant or obsolete, proposes terms along column lineage, scores coverage, and changes the glossary (improve, move, replace, combine, split, remove) with the impact on the mapped columns resolved first. It works as the signed-in person through OpenMetadata's MCP server and writes only change sets the owner approved; the rules come from the new `glossary-mcp` server. `glossary-certify <product>` certifies the tables that meet the rules. ([OpenMetadata glossary stewardship](aidlc-docs/archive/20261221-openmetadata-glossary-stewardship/intent-summary.md))
- **Glossary setup in OpenMetadata**: the access sync adds the relation types (`identifies`, `measureOf`, `replacedBy`, with inverses), term properties (`termType`, `coreOf`, `defaultAggregation`, `formula`, `allowedValues`), the tags `LakehouseColumnStatus`, `LakehouseLayer`, `LakehouseLifecycle` and `Certification.Certified`, and a step in OpenMetadata's glossary approval workflow that deprecates a term replaced by another; `openmetadata-status` shows a `Glossary setup` line. ([OpenMetadata glossary stewardship](aidlc-docs/archive/20261221-openmetadata-glossary-stewardship/intent-summary.md))
- **Platform DAG bundle**: a local bundle `platform` (`infra/airflow/platform_dags/`), always first in Airflow's bundle list, for DAGs the platform itself runs.

### Changed
- **Everyone reads tables fully in OpenMetadata**, so a schema's page lists its tables (role `lakehouse-table-read`). A deny rule keeps sample rows and profiles to the users whose value role matches the table. ([OpenMetadata data products](aidlc-docs/archive/20261218-openmetadata-data-products/intent-summary.md))
- **Everyone reads all of OpenMetadata's metadata**, including domain and data product pages (which needed OpenMetadata's full read): the role `lakehouse-read-all` on Organization. Data values (sample rows, profiles) stay limited by product and environment; admin entities and query texts keep the narrower views. ([OpenMetadata data products](aidlc-docs/archive/20261218-openmetadata-data-products/intent-summary.md))
- **OpenMetadata teams are access groups only**: `<product>-owner`, `-developer` and `-analyst` sit under Organization with no domain, and the per-product Department teams are gone. Which team works on which data products is kept outside the platform. ([OpenMetadata data products](aidlc-docs/archive/20261218-openmetadata-data-products/intent-summary.md))

### Fixed
- **OpenMetadata value roles per kind**: a product whose role teams read different kinds of asset in one environment (audit in prod: analysts the MVs only, owners and developers tables too) got one role `<product>-values-<env>` whose policy was overwritten by the last kind written, so audit's developers saw no prod raw-table values. Each kind now has its own role (`-tables`, `-mvs`); the old ones are removed by the next sync. ([OpenMetadata data products](aidlc-docs/archive/20261218-openmetadata-data-products/intent-summary.md))

### Upgrade
- Restart the Airflow scheduler and API server, the Polaris group reconciler and JupyterHub (if running) after updating a running platform, so they read the new `infra/products/data_products.py` (a single-file mount keeps the old copy).
- The first OpenMetadata sync after the upgrade moves `default` and `audit` into their new domains, deletes the domains `default` and `audit`, and replaces the Department teams; nothing to do by hand.
- Copy the new `OPENMETADATA_HOST_PORT` and `OPENMETADATA_INGEST_SUBNET` lines from `.env.example` into `.env` if you need other values (the defaults apply otherwise).
- `start-airflow` (and `start-openmetadata`) recreates the Airflow scheduler and DAG processor once, for the platform bundle's mount.
- The first `start-openmetadata` recreates Keycloak, the StarRocks FE, Airflow's API server and Metabase once, so they join the `openmetadata-ingest` and `openmetadata-identity` networks; sign-ins, queries and runs pause for about a minute.
- Give Docker at least 20 GiB of memory if you run OpenMetadata with the rest of the platform.
- With OpenMetadata already running, run `./scripts/lakehouse.sh start-openmetadata` once more: it creates the password file and the StarRocks user `srv-openmetadata-grants` for the new `grants` task.

## 1.2: Semantic models, agents and BI (2026-12-10)

Branch `release-1.2`, tag `v1.2`.

The data products' semantic models (Apache Ossie files in their repositories) now drive two optional modules: a chat agent that answers questions with SQL run in StarRocks as the person asking, and Metabase for dashboards with the models' metrics and descriptions. Airflow runs also recover after the host sleeps, and the StarRocks FE has the memory it needs.

### Added
- **LibreChat data agent**, an optional module (`compose.librechat.yml`; `start-librechat`, `stop-librechat`, `librechat-status`):
  - one agent on Claude, through the Anthropic API, that writes SQL from the products' semantic models;
  - it runs the SQL in StarRocks, read only, as the signed-in person, through StarRocks' OAuth2 login with Keycloak;
  - everyone in the realm can sign in.

  ([LibreChat Semantic Agent](aidlc-docs/archive/20261208-librechat-semantic-agent/intent-summary.md))
- **Semantic models server**: reads `semantic_models/**/*.yml` from each product's uat and prod branches every 15 minutes and serves them with the names of each environment. The agent and Metabase both use it. ([LibreChat Semantic Agent](aidlc-docs/archive/20261208-librechat-semantic-agent/intent-summary.md))
- **Metabase BI**, an optional module (`compose.metabase.yml`; `start-metabase`, `stop-metabase`, `metabase-status [--sync-now]`):
  - Metabase OSS 0.65.6 with LDAP sign-in;
  - one connection per product and environment, queried as read-only BI users;
  - groups, permissions and collections follow the product files and Keycloak groups;
  - every 15 minutes, the semantic models become table and field descriptions, foreign keys and metric cards.

  ([Metabase BI](aidlc-docs/archive/20261209-metabase-bi/intent-summary.md))
- **This change log**, release branches and tags, and a rule that every intent adds its lines here. ([Release Change Log](aidlc-docs/archive/20261210-release-changelog/intent-summary.md))

### Changed
- **StarRocks FE memory**: the default limit is now 3 GiB (`STARROCKS_FE_MEMORY_LIMIT`), so the FE is no longer OOM-killed when its heap fills. ([StarRocks FE Memory](aidlc-docs/archive/20261203-starrocks-fe-memory/intent-summary.md))
- **One active run per DAG**: every DAG the platform builds allows one active run, so two runs of a workflow never write through the same streaming checkpoint. ([DAG One Active Run](aidlc-docs/archive/20261203-dag-one-active-run/intent-summary.md))
- **Documentation**:
  - reviewed against the code;
  - [Platform evolution](docs/evolution.md) brought up to date;
  - the README diagram shows the new modules;
  - [Future work](docs/future-work.md) is the one list of follow-ups.

  ([Release Change Log](aidlc-docs/archive/20261210-release-changelog/intent-summary.md))

### Fixed
- **Token broker after host sleep**: the broker frees a run's slot once Airflow reports the run finished, and checks every 300 s and before refusing for capacity. Runs that never return their tokens (host sleep, heartbeat timeouts) no longer block all loading. ([Broker Run Reconcile](aidlc-docs/archive/20261205-broker-run-reconcile/intent-summary.md))
- **DAG processor after host sleep**: a task-failure callback after a Mac sleep no longer makes it re-parse a bundle file nonstop. ([DAG Processor Callback Stats](aidlc-docs/archive/20261206-dag-processor-callback-stats/intent-summary.md))

### Security
- **The agent's queries**: they run with the person's own StarRocks roles, through OAuth2 logins accepted only from the agent's network. There is no shared agent account. ([LibreChat Semantic Agent](aidlc-docs/archive/20261208-librechat-semantic-agent/intent-summary.md))
- **Metabase's queries**: they run as read-only BI users, reachable only from the BI network. Metabase has no outbound internet access, and Metabase's sample database is removed. ([Metabase BI](aidlc-docs/archive/20261209-metabase-bi/intent-summary.md))

### Upgrading from 1.1
1. Stop the platform before switching the checkout, because files mounted into containers change: `./scripts/lakehouse.sh stop`, then switch to `release-1.2` (or pull `main`).
2. `.env`:
   - The new keys (`STARROCKS_AGENT_SUBNET`, `STARROCKS_BI_SUBNET`, `LIBRECHAT_HOST_PORT`, `METABASE_HOST_PORT`) have defaults; set them only to change them. The two subnets must not overlap any other Docker network.
   - If your `.env` sets `STARROCKS_FE_MEMORY_LIMIT=2g` (the old example), change it to `3g`.
3. `./scripts/lakehouse.sh start`. It recreates the StarRocks FE with the new memory limit and OAuth2 settings, and creates the agent logins.
4. With no Airflow run in flight, `./scripts/lakehouse.sh start-airflow`. It rebuilds Airflow (the DAG processor fix) and the token broker.
5. Optional modules:
   - **LibreChat**: put an Anthropic API key in `.runtime/credentials/anthropic-api-key` (mode 0600), then run `./scripts/lakehouse.sh start-librechat`.
   - **Metabase**: run `./scripts/lakehouse.sh start-metabase`. Its first start recreates LDAP, Keycloak and the StarRocks FE once, so sign-ins and queries pause for about a minute.

### Companion repositories
- **sample-dp**: the tpch semantic model (`semantic_models/tpch/tpch.yml`), which the agent and Metabase use.
- **audit-dp**:
  - semantic models for the four audit sources (StarRocks, Polaris, Airflow, lineage);
  - a page on the audit product as a whole;
  - `copy_task` removed from the Airflow silver tables.

## 1.1: Observability enablement (2026-12-03)

Branch `release-1.1`, tag `v1.1`.

The platform records its own activity and hands it to the audit data product:
- every StarRocks statement;
- every Polaris catalog event and Iceberg scan or commit;
- every Airflow run, task try and audit log entry;
- the table and column lineage of every Spark session.

One reference page explains these signals, and Airflow runs leave less behind.

### Added
- **StarRocks audit capture**: StarRocks' AuditLoader plugin writes every statement into a 7-day staging table. The platform also adds `platform_sources` grants for the audit product, and `lakehouse_starrocks.connect()` for workload code in Airflow runs and Jupyter. ([StarRocks Audit Capture](aidlc-docs/archive/20261125-starrocks-audit-capture/intent-summary.md))
- **Polaris audit capture**: Polaris keeps its catalog events and Iceberg scan and commit reports for 30 days, behind read-only export views reached over TLS through the StarRocks catalog `polaris_audit`. ([Polaris Audit Capture](aidlc-docs/archive/20261126-polaris-audit-capture/intent-summary.md))
- **Airflow audit exposure**: read-only views over Airflow's DAG runs, task instances, task history and audit log, read by a TLS-only user through the StarRocks catalog `airflow_audit`. ([Airflow Audit Exposure](aidlc-docs/archive/20261130-airflow-audit-exposure/intent-summary.md))
- **Spark lineage**: every Spark session records OpenLineage events, with column lineage, in the platform bucket `lakehouse-lineage`. Write keys are per product and environment, and `rotate-lineage-keys` replaces them; reading goes through `platform_sources.spark_lineage`. ([Spark OpenLineage Capture](aidlc-docs/archive/20261202-spark-openlineage-capture/intent-summary.md))
- **Observability reference** ([docs/reference/observability.md](docs/reference/observability.md)): every signal, its retention and grants, how the signals join, the status lines, and investigation runbooks. ([Observability Docs](aidlc-docs/archive/20261203-observability-docs/intent-summary.md))
- **New `status` lines**: StarRocks audit capture, the Polaris audit purge, the `polaris_audit` and `airflow_audit` catalogs, lineage, and storage credential refusals (`rustfs-auth`). ([StarRocks Audit Capture](aidlc-docs/archive/20261125-starrocks-audit-capture/intent-summary.md), [Polaris Audit Capture](aidlc-docs/archive/20261126-polaris-audit-capture/intent-summary.md), [Airflow Run Hygiene](aidlc-docs/archive/20261130-airflow-run-hygiene/intent-summary.md), [Spark OpenLineage Capture](aidlc-docs/archive/20261202-spark-openlineage-capture/intent-summary.md))

### Changed
- **Airflow run hygiene**: task logs survive container recreation (volume `airflow-logs`, kept 30 days), and Spark run containers are no longer left behind. The failures of the first audit loads were diagnosed: host sleep and storage credential refusals. ([Airflow Run Hygiene](aidlc-docs/archive/20261130-airflow-run-hygiene/intent-summary.md))
- **TLS for the databases the audit reads**: `polaris-db` and `airflow-postgres` accept TLS connections, which the audit readers must use. ([Polaris Audit Capture](aidlc-docs/archive/20261126-polaris-audit-capture/intent-summary.md), [Airflow Audit Exposure](aidlc-docs/archive/20261130-airflow-audit-exposure/intent-summary.md))

### Fixed
- **Vulnerability scan**: images built here pin Alpine packages to a version series instead of an exact revision, which Alpine removes when it publishes a fix. ([APK Version Pins](aidlc-docs/archive/20261130-apk-version-pins/intent-summary.md))

### Upgrading from 1.0
1. Stop the platform before switching the checkout: `./scripts/lakehouse.sh stop`, then switch to `release-1.1`. There are no new `.env` keys.
2. `./scripts/lakehouse.sh start`. Among other things, it:
   - rebuilds the Spark runtime, the Jupyter images, LDAP and the reconciler;
   - recreates the StarRocks FE (briefly unavailable) and JupyterHub;
   - restarts `polaris-db` (now with TLS) and Polaris;
   - creates the lineage bucket and keys, the Polaris export and purge, and the audit catalogs and grants.
3. Create the audit data product: `scripts/operations/create-data-product.sh data-products/audit.yaml` (use `--dry-run` first).
4. With no Airflow run in flight, run `./scripts/lakehouse.sh start-airflow`. It switches `airflow-postgres` to TLS, sets up the audit views, and uses the rebuilt Spark image.
5. Jupyter users restart their servers (File → Hub Control Panel) to get the StarRocks settings.

### Companion repositories
- **audit-dp**, new: the audit data product, loading the StarRocks, Polaris, Airflow and Spark lineage sources hourly into bronze, silver and masked gold tables.
- **sample-dp**: the tpch silver job merges each micro-batch in one pass, so Spark lineage records its bronze source with column lineage.

## 1.0: Initial stack (2026-11-13)

Branch `release-1.0`, tag `v1.0`.

The first release: a local, single-machine lakehouse on Docker Compose that hosts data products. Each product gets storage, catalog namespaces, permissions, notebooks, scheduled workloads, CI and SQL access from one YAML file and one set of Keycloak groups.

### Added
- **Identity**:
  - the Keycloak realm `lakehouse`, with four groups per product and `role-platform-admin`, and LDAP as the password store, so each person has one password for every app and StarRocks;
  - browser sign-in to JupyterHub, Airflow, the RustFS console and Jenkins.

  ([Keycloak and Polaris bootstrap](aidlc-docs/archive/20261028-keycloak-polaris-catalog-bootstrap/intent-summary.md), [StarRocks LDAP Login](aidlc-docs/archive/20261109-starrocks-ldap-login/intent-summary.md), [Airflow Keycloak SSO](aidlc-docs/archive/20261029-airflow-keycloak-sso/intent-summary.md), [RustFS Keycloak OIDC](aidlc-docs/archive/20261030-rustfs-keycloak-oidc/intent-summary.md), [Jenkins Keycloak SSO](aidlc-docs/archive/20261031-jenkins-keycloak-sso/intent-summary.md))
- **Catalog and storage**:
  - Apache Polaris, with the catalogs `lakehouse`, `lakehouse_uat` and `lakehouse_dev`, checks every table access against the product's grants and hands out short-lived storage credentials;
  - RustFS holds three buckets per product, with paths `<bucket>/<catalog>/<database>/<table>`.

  ([Keycloak and Polaris bootstrap](aidlc-docs/archive/20261028-keycloak-polaris-catalog-bootstrap/intent-summary.md), [Polaris Database Path Layout](aidlc-docs/archive/20261028-polaris-database-path-layout/intent-summary.md))
- **Data products**:
  - each product is one YAML file, and scripts create, change and remove products and create users;
  - a product with a repository gets its own Airflow bundles (`<name>-main`, `<name>-uat`), writer identity, and Jenkins folder and pipelines.

  ([Data Product and User Scripts](aidlc-docs/archive/20261109-data-product-and-user-scripts/intent-summary.md), [Data Product Airflow Bundles](aidlc-docs/archive/20261109-data-product-airflow-bundles/intent-summary.md), [Data Product Jenkins Pipelines](aidlc-docs/archive/20261110-data-product-jenkins-pipelines/intent-summary.md))
- **Notebooks**: JupyterHub with a Spark server per person that reads and writes as that person. ([JupyterHub Developer and Analyst Access](aidlc-docs/archive/20261028-jupyterhub-polaris-developer-token/intent-summary.md))
- **Scheduled workloads**: Airflow 3.
  - The platform builds the DAGs from each repository's workflow files and runs each task in a Spark container.
  - Runs write as the product's writer through a private token broker.
  - Workflows can be grouped into subprojects, and values chosen at trigger time become task arguments.

  ([Airflow Polaris Writer](aidlc-docs/archive/20261029-airflow-polaris-writer/intent-summary.md), [Platform DAG Factory](aidlc-docs/archive/20261110-platform-dag-factory/intent-summary.md), [Workflow Subprojects](aidlc-docs/archive/20261111-workflow-subprojects/intent-summary.md), [Airflow Task Parameters](aidlc-docs/archive/20261111-airflow-task-params/intent-summary.md))
- **Workload code**:
  - one pinned Python 3.10 environment in Airflow and Jupyter, plus a product's own extra packages;
  - the platform Spark session `lakehouse_spark`;
  - durable streaming checkpoints in each product's bucket (`s3ckpt://`).

  ([Shared Workload Requirements](aidlc-docs/archive/20261110-shared-workload-requirements/intent-summary.md), [Platform Spark Session Helper](aidlc-docs/archive/20261110-platform-spark-session-helper/intent-summary.md), [Spark S3 Checkpoints](aidlc-docs/archive/20261111-spark-s3-checkpoints/intent-summary.md))
- **SQL**:
  - StarRocks catalogs on Polaris, with roles that follow the product groups;
  - SQL clients such as DBeaver can list tables;
  - materialized views are developed in dev and promoted to UAT and prod through branches, CI and Airflow.

  ([StarRocks Integration](aidlc-docs/archive/20261109-starrocks-integration/intent-summary.md), [StarRocks Metadata Access](aidlc-docs/archive/20261111-starrocks-metadata-access/intent-summary.md), [Materialized View Promotion](aidlc-docs/archive/20261111-mv-promotion/intent-summary.md))
- **Operations**:
  - core plus optional Compose modules (Jupyter, Jenkins, StarRocks, Airflow);
  - a two-step start with five default users, and a tested reset;
  - a scheduled reconciler every five minutes, which recovers StarRocks logins after a restart and starts and stops with the platform.

  ([Modular Compose](aidlc-docs/archive/20261109-cleanup-modular-compose/intent-summary.md), [Environment Reset and Bootstrap Users](aidlc-docs/archive/20261031-environment-reset-bootstrap-users/intent-summary.md), [Reconciler and StarRocks Recovery](aidlc-docs/archive/20261111-reconciler-starrocks-recovery/intent-summary.md), [Stop and Start the Reconciler](aidlc-docs/archive/20261112-stop-reconciler/intent-summary.md))
- **Documentation**: the README, components, one journey per role, security, platform evolution, the reference pages, and the AI-DLC change workflow. ([Documentation Restructure](aidlc-docs/archive/20261111-documentation-restructure/intent-summary.md), [Data Products Reference](aidlc-docs/archive/20261111-data-products-reference/intent-summary.md))

### Security
- **Weekly vulnerability scan**: Trivy scans every external image and every image built here. Only findings with a released fix reach Code scanning, each pointing at its pinning line, and alerts close when an image leaves the scan. Dependabot covers the workload Python lock, and archived manifests are hidden from it. ([Infra Vulnerability Coverage](aidlc-docs/archive/20261112-infra-vulnerability-coverage/intent-summary.md), [Spark Image Hardening](aidlc-docs/archive/20261112-spark-image-hardening/intent-summary.md), [Code Scanning Fixable Findings Only](aidlc-docs/archive/20261112-scan-fixable-only/intent-summary.md), [Scan Alert Locations](aidlc-docs/archive/20261112-scan-alert-locations/intent-summary.md), [Scan Stale Targets](aidlc-docs/archive/20261112-scan-stale-targets/intent-summary.md), [Archived Manifests Hidden from Dependabot](aidlc-docs/archive/20261112-archive-manifests/intent-summary.md))
- **Hardened images**:
  - images built here upgrade their OS packages at build;
  - the Spark runtime is based on the official Apache Spark image, without a compiler toolchain or unused jars;
  - the Jupyter images' reported vulnerabilities are closed;
  - Airflow is built on the slim image with only the providers it uses.

  ([Built Image OS Upgrades](aidlc-docs/archive/20261112-built-image-os-upgrades/intent-summary.md), [Spark Base Image](aidlc-docs/archive/20261112-spark-base-image/intent-summary.md), [Jupyter Vulnerabilities](aidlc-docs/archive/20261112-jupyter-vulnerabilities/intent-summary.md), [Airflow and Broker Python Packages](aidlc-docs/archive/20261113-airflow-python-packages/intent-summary.md))

### Before 1.0
The first stack (Hive Metastore, Kerberos, Dremio and FreeIPA) was tried and replaced before this release by Keycloak, Polaris and RustFS. The story is in [Platform evolution](docs/evolution.md).

### Installing
A fresh install follows the [README quick start](README.md#quick-start).

### Companion repositories
- **sample-dp**: the TPC-H medallion workload: bronze generated with DuckDB into Iceberg, and silver as a streaming merge, with notebook parameters and lookback triggers.
