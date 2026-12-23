# Application Design — Keycloak, Polaris, RustFS, Jenkins, StarRocks, and Console/UI SSO

## Purpose

This project provides a local Docker Compose lakehouse platform. It hosts one or more **data products**, each described by one YAML file in `data-products/` (`default` is the first and cannot be removed). Legacy Hive or FreeIPA state is not migrated. For every product it provisions:

- identity groups and a writer user
- storage buckets
- namespaces in the shared Polaris catalogs
- namespace- and database-scoped authorization grants
- RustFS console policies
- app mappings (JupyterHub, Airflow, Jenkins)

The product bootstrap also creates Spark smoke tables for `default` across production, dev, and UAT.

## Components

- **Keycloak** provides the `lakehouse` OIDC realm, four groups per data product plus `role-platform-admin`, five bootstrap users, one writer user per product, the `lakehouse-writer` workload client, the `srv-starrocks` catalog service account, browser-login clients for JupyterHub, Airflow, the RustFS console, Jenkins and LibreChat (`librechat`, created by `start-librechat`), and `starrocks-oauth2`, the FE's client for the data agent's per-person logins (created while StarRocks is enabled), `metabase-sync`, a client-credentials client whose service account holds only `view-users` and `query-groups` (created by `start-metabase`), and `openmetadata` (confidential, browser sign-in) and `openmetadata-sync` (client credentials, `view-users` and `query-groups`), created by `start-openmetadata`. Users and passwords are stored in the LDAP directory through the writable `lakehouse-ldap` provider; groups stay in Keycloak. See `functional-design/lakehouse-product-access.md`.
- **LDAP directory** (`ldap`, OpenLDAP 2.6.8 from Alpine 3.22 packages pinned to the 2.6.8 series, `infra/ldap/`; images built here never pin an exact Alpine revision, see the [APK Version Pins intent archive](../../archive/20261130-apk-version-pins/intent-summary.md)):
  - **Holds**: the users and passwords shared by Keycloak and StarRocks.
  - **Access**: LDAPS only (636) plus a local `ldapi` socket for the healthcheck, Argon2 password hashes, no host port, on the `core` network only.
  - **Tree**: `dc=lakehouse,dc=local`, with `ou=people` (users, `uid` = username) and `ou=services` (`cn=keycloak`, the only identity allowed to write `ou=people`; `cn=metabase`, which may read only `uid`, `mail` and the name attributes of `ou=people`, seeded from `ldap-metabase-password`). LDAP also joins the internal `metabase-identity` network.
  - **Seeding**: an empty volume is seeded once, and the Keycloak bind hash is refreshed from its protected file at every start.
- **Apache Polaris** provides Iceberg REST and management APIs, catalogs, namespaces, principal roles, grants, and scoped RustFS credential vending. It persists its catalog events and the Iceberg scan and commit reports for the audit data product (see [Polaris audit capture](#polaris-audit-capture)).
- **PostgreSQL** stores Keycloak and Polaris state in separate databases and named volumes. `polaris-db` serves TLS (own CA) and admits the audit export logins only over TLS.
- **RustFS** (1.0.4) provides S3-compatible storage: three environment buckets per data product. Bootstrap creates missing resources and preserves existing objects. Its console accepts Keycloak OIDC sign-in, with root static keys kept as break-glass. Each bucket also has a checkpoint user `ckpt-<bucket>` limited to its `checkpoints/` prefix (see [Streaming checkpoints](#streaming-checkpoints)).
- **Host scripts** (`scripts/`): the entry points `lakehouse.sh` (start, status, stop, reset, StarRocks reconcile, Airflow, LibreChat, Metabase and OpenMetadata commands) and `bootstrap-default-product.sh`, plus helpers grouped by purpose in `setup/`, `bootstrap/`, `operations/`, `clients/`, and `verify/`. `operations/` holds the operator commands `create-data-product.sh`, `remove-data-product.sh`, and `create-user.sh` (see [Data products](#data-products)).
- **Data product model** (`infra/products/`): `data_products.py` loads and validates the product files and derives names. `template.yaml` is the `--init` template, `render_jenkins.py` renders the Jenkins configuration, product folders and jobs, and `product-cli.py` holds the operator helpers. Every component reads the files through this module.
- **Apache Airflow** provides the production/UAT workload control plane and browser UI. It uses FAB authentication through Keycloak, with a local administrator recovery login. The platform DAG factory `infra/airflow/lakehouse_dags` (mounted read-only into the dag-processor and the scheduler) builds every product's DAGs from its repository's `workflows/*.json`; see `functional-design/airflow-workflows.md`. The Airflow image's `airflow_local_settings.py` patches an Airflow 3.3.2 DAG processor bug that re-parsed a bundle file nonstop after a task-failure callback (same file, Failure behavior).
- **Spark** runs on-demand Iceberg workloads using workload-specific OAuth identities and Polaris-vended S3 credentials; Structured Streaming checkpoints use `s3ckpt://` on Hadoop S3A with a per-bucket checkpoint key.
- **JupyterHub** remains a separately supported interactive service with user-bound Spark authentication. Its images start from JupyterHub 6.1.1-7 (multi-architecture digests); JupyterLab and notebook are the base's own, and the single-user install is constrained so extensions can't downgrade them. User servers run as the Jupyter Docker Stacks' fixed user `jovyan`, one container and one `~/work` volume per Hub user; their only kernel is "Lakehouse (Python 3.10)", and they have `git` and JupyterLab Git.
- **Workload Python environment** (`infra/workload-python/`): one pinned Python 3.10 environment, `/opt/lakehouse/venv`, identical in the Spark runtime and Jupyter images; the rules for a product's `requirements.txt` extras in CI, Airflow runs and Jupyter; and the platform's Spark session module `lakehouse_spark` (`infra/workload-python/python/`, at `/opt/lakehouse/python`, on the venv's path through `lakehouse-platform.pth`), the only copy of the Polaris catalog, token-source and redaction settings, and `lakehouse_starrocks` (StarRocks connections for workload code). See `functional-design/workload-python-environment.md`.
- **Jenkins** (2.580.1) runs the CI for each data product: a folder per product, whose owner group is its admin, holding `<name>_ci` (prod and UAT branches) and `<name>_cd` (branches with an open pull request) when the product has a `repo`. It uses Keycloak SSO and runs from `compose.jenkins.yml`. See `functional-design/jenkins-ci-access.md`.
- **StarRocks** (4.1.7, one FE and one BE) is the interactive SQL engine.
  - It runs from its own Compose module, `compose.starrocks.yml`, as part of `start`, unless `STARROCKS_ENABLED=false`.
  - It reads and writes the three Polaris catalogs as `srv-starrocks`, with vended RustFS credentials.
  - People log in with their LDAP password; product writers with a Keycloak token. See `functional-design/starrocks-sql-access.md`.
  - Product repositories declare materialized views in `materialized_views/`; the Airflow DAG factory deploys them to UAT and prod as the writer. See `functional-design/materialized-view-promotion.md`.
  - Its audit log is captured by the vendored AuditLoader plugin into a 7-day staging table for the audit data product (see [StarRocks audit capture](#starrocks-audit-capture)).
- **LibreChat data agent** (optional module `compose.librechat.yml`, since 2026-12-08): LibreChat v0.8.9 with one enforced model spec, the Lakehouse Data Agent (Anthropic `claude-sonnet-5-5`), and two MCP servers built here: `semantic-models-mcp` serves the products' semantic models from their repositories, rewritten per environment, and `starrocks-mcp` runs read-only SQL as the signed-in person through a host-scoped OAuth2 login. Started and stopped on demand; about 1.5 GiB. See `functional-design/librechat-data-agent.md`.
- **Glossary Steward** (in the LibreChat module, since 2026-12-22): a second model spec, `glossary-steward` (Anthropic `claude-sonnet-5-5`), for product owners: it onboards tables (layer, lifecycle, description), builds the domain's glossary in OpenMetadata, maps every column to a term, propagates terms over lineage, scores coverage and changes the glossary with its impact on the mapped columns. It writes through OpenMetadata's own MCP server (`/mcp`) as the signed-in person, only items of a change set the owner approved, and reads the rules from `glossary-mcp` (built here: the glossary rules as tools, run with the person's OpenMetadata token; its one write is a guarded delete of unused terms). The access sync sets up what the rules need in OpenMetadata (relation types, term properties, column status, layer and lifecycle tags, `Certification.Certified`, a deprecation step in `GlossaryTermApprovalWorkflow`); `glossary-certify` certifies tables as a bot. Needs OpenMetadata and LibreChat. See `functional-design/glossary-stewardship.md`.
- **Metabase BI** (optional module `compose.metabase.yml`, since 2026-12-09): Metabase OSS 0.65.6 with the vendored community StarRocks driver and its own Postgres. People sign in through LDAP; each product environment is one connection, queried as `'srv-<product>-bi[-uat]'@'<BI subnet>'` (native password, role `bi_<product>_<env>`). The `metabase-sync` service (built here, sharing `semantic_models_mcp` with the agent) keeps groups `<product>-<role>`, permissions, collections and memberships matching the product files and Keycloak groups, and turns the semantic models into table and field metadata and metric cards, every 15 minutes (no Metabase Models yet: a follow-up). Started and stopped on demand; about 2.2 GiB. See `functional-design/metabase-bi.md` and the intent [Metabase BI](../../archive/20261209-metabase-bi/intent-summary.md).
- **OpenMetadata catalog** (optional module `compose.openmetadata.yml`, since 2026-12-17): OpenMetadata 2.1.1 with its own Postgres and OpenSearch, Keycloak sign-in (`custom-oidc`), on `localhost:${OPENMETADATA_HOST_PORT:-8585}`. The platform DAG `platform-openmetadata_sync` (local bundle `platform`) fills it daily, one ingestion container at a time: StarRocks tables, views and MVs of the products' prod and uat environments as `srv-openmetadata`, with profiles on a 10% sample and 20 sample rows (only for tables written since their last profile, all weekly) and view and MV lineage from their definitions; Metabase dashboards of the product collections; every Airflow DAG; domains (from each product file's `domain`) with one glossary each, owned by the domain's product owners, and data products holding the products' schemas and assets, access groups (teams under Organization, no domain), admins, owners, read roles (everyone reads all metadata; sample rows and profiles only through data-value roles) and data-value roles from the product files and Keycloak, also applied by the product scripts as their last step; the latest table and column lineage from the audit product's gold tables, read as `srv-openmetadata-lineage`; and the live StarRocks access grants of each product schema and table (property "Access grants", origin `product`, `platform` or `manual`), read as `srv-openmetadata-grants`. About 2.8 GiB at rest plus 1.5 GiB while syncing. See `functional-design/openmetadata-catalog.md`.
- **Deferred and retired**: FreeIPA, Hive Metastore, and MIT Kerberos are retired from the target default runtime, as are the FreeIPA-era RustFS identity scripts and the Kerberos, LDAP, and Hive-era StarRocks assets. On 2026-11-09 the following were also removed: the TPC-H generator and loader, the identity provisioner, the old bucket-init image, the one-time catalog path reset, the Ranger test secrets, the Jenkins home migration, the deferred-services inventory, and the root `Jenkinsfile`.

## Supply-chain monitoring

Dependabot alerts cover the repository's manifests. `.github/workflows/vulnerability-scan.yml` (push to `main`, weekly, on demand; `contents: write` and `security-events: write` only) runs `scripts/verify/vulnerability-scan.py`: Trivy (`aquasec/trivy:0.76.1`, pinned by digest) scans what runs, listed by `scripts/verify/list-images.py --targets`: the Compose files' external images as pinned, and the eight images built here (`local/lakehouse-*`), which the job builds on `ubuntu-24.04-arm` with `--build` (from the Compose `build:` blocks and the `docker build` lines of `scripts/lakehouse.sh`) and scans from a `docker save` export, so Trivy has no Docker socket; built images' alerts point at their Dockerfile's last `FROM` line. Base images and build-only stages aren't scanned on their own. Every image built here upgrades its base's OS packages at build (`apt-get upgrade` in Spark runtime, Airflow, Jenkins and the token broker; `apk upgrade` in the reconciler and LDAP; the Jupyter images upgrade the packages their base needs), so a rebuild takes released distribution fixes; a test enforces it. Everything is scanned as `linux/arm64`, with the workload lock once; submits the packages to the dependency graph (Dependabot alerts for language packages) and uploads findings of MEDIUM and above that have a released fix as SARIF to Code scanning (OS packages included, which GitHub's advisory database lacks; unfixed findings are left out and counted in the log, Trivy's full JSON stays in `--out`). Targets that leave the scan get an empty SARIF and an empty dependency snapshot under their old category and correlator, so their alerts close. Intent closure stores archived dependency manifests as `<name>.archived`, so the dependency graph ignores retired components (`scripts/aidlc_intent.py`; existing archives renamed once with `neutralize-archives`). Not covered: Jenkins plugins (Jenkins' own warnings). Known open: Spark-bundled Netty, Avro 1.7.7 and `jackson-mapper-asl` (no fix in Spark 3.5). Details: `docs/reference/vulnerability-alerts.md`.

## Repository independence

This repository runs on its own. The only link to workload repositories (today `opensource-lakehouse-sample-dp`, renamed from `opensource-lakehouse` on 2026-11-10, named in each product's `repo` block) is Airflow cloning their Git Bundles anonymously over HTTPS into this repository's `.runtime/airflow-dag-bundles`. No sibling checkout is mounted or referenced, and there is no `LAKEHOUSE_PROJECT_ROOT` setting. The workload repository supplies workflow declarations (`workflows/*.json`), configuration, notebooks, and workload entry points; the platform builds the DAGs (see `functional-design/airflow-workflows.md`). Its own knowledge documents were retired on 2026-10-31.

## Airflow and shared Spark runtime

The Airflow control plane and writer token broker run in the v2 Compose boundary. For each DAG run, Airflow:
1. resolves the selected Git Bundle revision
2. registers run-scoped broker state
3. creates an ephemeral Spark container with the bundle mounted read-only

Each data product with a `repo` has its own writer identity, its `writer_user` (`srv-<name>-writer`, group `role-<name>-writer`; `srv-default-writer` for `default`). There is no writer field: the writer follows from the product name.

- **Selecting the writer**: a DAG ID starts with its bundle name (`<product>-main-...` or `<product>-uat-...`). The broker takes the product from that prefix, then asks the Airflow API, as the read-only FAB user `lakehouse-broker` (role Viewer, recreated by `airflow-init` at every `start-airflow`; Viewer token cached until 60 s before expiry, and when Airflow refuses it with 401 or 403, as it does for a token of the recreated user, the broker signs in again and retries once), which bundle holds the DAG. It issues a token only when `bundle_name` is `<product>-<env>`, and checks that the token's user and writer group are that product's. Refusals are 403 `unknown_product`, `unknown_dag`, or `bundle_mismatch`; 503 when Airflow cannot answer. Registrations keep their product, so renewals use the same writer.
- **Credentials**: the broker gets tokens through the password grant on the confidential `lakehouse-writer` client. `scripts/setup/stage-airflow-writers.py` stages `writers.json` (product → username, group, password file name) and the writers' passwords into `.runtime/container-mounts/airflow-writers/`, which only the broker mounts read-only. The client secret and passwords never reach Airflow DAG code or Spark; Spark receives an initial access token and a run-scoped renewal capability. Polaris sees the product's writer principal.

Per-run execution contract:
1. Airflow resolves a run against the pinned checkout of the product's production or UAT Bundle.
2. The broker checks the DAG's bundle, gets that product's writer token, associates it with that DAG run, and issues a high-entropy, run-scoped renewal capability.
3. Airflow starts one ephemeral Spark container, mounts the Bundle read-only, and passes only the initial token, broker endpoint and CA, run handle, and capability.
4. The Iceberg `AuthManager` renews the token through the broker over authenticated TLS. Polaris enforces the writer role and vends scoped RustFS credentials.
5. On completion or failure, Airflow removes the container and revokes broker run state. If that revoke never comes (a task killed by a heartbeat timeout, a `create_cluster` killed after registering), the broker releases the run's slot itself once Airflow reports the run `success`, `failed` or gone: it asks the Airflow API, as the Viewer, about each registration older than 60 s, before refusing a run for capacity (`AIRFLOW_BROKER_MAX_ACTIVE_RUNS`, 10) and every `AIRFLOW_BROKER_RECONCILE_SECONDS` (300; 0 = only before a refusal). An Airflow error keeps the slot. Run state still expires after `AIRFLOW_BROKER_MAX_RUN_SECONDS` (24 h) as the last resort. `GET /v1/runs` (control credential) lists held slots (DAG, run, created, expires; no handle, capability or token); `/metrics` has `airflow_broker_active_runs` and `airflow_broker_reconciled_total{reason}`. Since [Broker Run Reconcile](../../archive/20261205-broker-run-reconcile/intent-summary.md) (2026-12-05), after ten never-revoked registrations from a night of host sleep blocked every run for about 23 hours.

Broker registration or renewal failures fail the task; there is no fallback identity.

The shared runtime is built on the official `apache/spark:3.5.9-scala2.12-java17-python3-ubuntu` image (Spark 3.5.9, Java 17 at `/opt/java/openjdk`, run as root) with Iceberg 1.10.2. The image holds no compiler toolchain (the base's `linux-libc-dev` and what depends on it are purged; `netbase` kept; every install is `--only-binary=:all:`) and none of Spark's Hive (except `hive-storage-api`, needed for ORC), Derby, ZooKeeper, Curator, Kubernetes, YARN or Mesos jars; the build fails if the toolchain returns. Spark on Kubernetes would need its jars back. Its JVM `AuthManager` renews access tokens through identity-specific adapters: Airflow uses the run-scoped writer broker, and Jupyter Spark uses the authenticated user's Hub broker. Both start their session through `lakehouse_spark.create_spark_session(app_name, catalog)`, which chooses the adapter from the process environment and never falls back from one to the other; product repositories pass only their config's `catalog_name`. These identities and capabilities are not interchangeable. Polaris remains the authorization and scoped RustFS credential vending point for all table data; no RustFS root credential is handed to Spark. The only static RustFS credentials Spark receives are checkpoint keys (see [Streaming checkpoints](#streaming-checkpoints)).

**Bundles come from the product files.** Every product with a `repo` block (`url`: credential-free https; `prod_branch`; `uat_branch`) gets two GitDagBundles, `<name>-main` tracking its prod branch and `<name>-uat` tracking its UAT branch (`git_conn_id` `lakehouse_git`, refresh 300 s, sparse `dags`, `workflows`, `notebooks`, `configs`, and `subdir` `dags`, so Airflow looks for DAG files only in `dags/`; root files such as `requirements.txt` are always checked out). Airflow applies `sparse_dirs` only at the first clone, so `scripts/setup/sync-bundle-checkouts.py`, run by `start-airflow` before Airflow starts, updates existing `tracking_repo` checkouts. `default` has `default-main` and `default-uat` from `opensource-lakehouse-sample-dp` (`main`, `uat`); the former `lakehouse-main`/`lakehouse-uat` names are retired. `scripts/setup/airflow-bundle-config.py` generates the list (`data_products.bundle_config`), and `infra/airflow/validate-bundle-config.py` checks its shape; with `--host-paths`, which `scripts/lakehouse.sh` passes, it also requires equality with the generated list and that the host Bundle root is this repository's `.runtime/airflow-dag-bundles`. The copy inside the image checks only the shape.

**Workload contract.** A product repository declares DAGs only in `workflows/<name>.json` or, grouped by subproject, `workflows/<project>/<name>.json` (workflow JSON v1; entry points in `notebooks/workload/<project>/`, optionally in a layer folder `bronze`, `silver`, `gold`, `ops`, `deploy` or `other`; names unique per repository) and keeps the fixed stub `dags/lakehouse.py`; it no longer contains DAG code. The platform builds `<bundle>-<name>` with `create_cluster`, `install_requirements` (the repository's optional root `requirements.txt`, constrained by the workload lock, into the run's container), `validate_environment` (the repository's `config_loader`, run inside the Spark container), `submit_<task>` per task (`args` after `--`, optional retries and timeouts), `stop_cluster`, and `verify_workloads_succeeded`. No product repository code runs in the scheduler, which holds the Docker socket and the broker control token, none outside `dags/` is parsed by the DAG processor, and no task renders templates. Workload code runs on the shared Python 3.10 environment plus the repository's extras. The repository's `configs/<product>/<env>.yml` is read before `configs/<env>.yml`, and Jenkins checks the workflows and `requirements.txt` with `lakehouse-validate-workflows`. `opensource-lakehouse-sample-dp` follows this since `9cbd6f8` (2026-11-10), with extras (`duckdb==1.5.6`) and the `generate_tpch` workflow since `8ef716f`; its earlier in-repository factory (`fedf0bc`) is retired.

**Airflow restarts.** Airflow 3.3 reads `dag_bundle_config_list` once per process (`DagBundlesManager`), from an environment variable, and the broker reads its writers at start. So a change to the bundles or writers recreates Airflow, interrupting running DAG runs (LocalExecutor). A fingerprint over the bundle list, the writer set, and password hashes (`stage-airflow-writers.py --fingerprint`) is recorded in `.runtime/state/airflow-bundles.json` after a successful `start-airflow`; the product commands recreate Airflow only when it differs and Airflow is running. Alternatives (broker hot reload with idle-only restart; one local platform bundle; other orchestrators) were discussed on 2026-11-09 and not adopted for product DAGs. Since 2026-12-17 a local bundle `platform` holds platform-owned DAGs only (`infra/airflow/platform_dags/`, first in the list; see `functional-design/airflow-workflows.md`); product DAGs still come only from Git bundles. The writer client has a one-hour access-token lifetime override; human JupyterHub token lifetimes remain unchanged.

## Streaming checkpoints

Spark Structured Streaming jobs keep durable checkpoints in their product's own environment bucket, under `checkpoints/`, in Airflow runs and in Jupyter (since 2026-11-11). Details: `functional-design/workload-python-environment.md` (session settings and the product contract), `functional-design/lakehouse-product-access.md` (keys, policies, delivery by role, rotation), `functional-design/airflow-workflows.md` (the run container's key).

**Constraints found by probing (2026-11-11)**:
1. The images had no Hadoop S3 filesystem.
2. Polaris vends credentials only for table locations.
3. Iceberg 1.10.2's streaming source reads and writes `<checkpoint>/sources/0/offsets/0` through the **source table's** FileIO (`InitialOffsetStore` uses `Table.io()`), so with `S3FileIO` any checkpoint outside the table location gets 403. Iceberg PR #18092 only moves that code; no release changes it.
4. RustFS 1.0.4 STS (`AssumeRoleWithWebIdentity`) accepts only tokens whose every audience is trusted, and it trusts only `rustfs`, so the job's own Polaris token is refused.

**Design**:
- **Routing**: every Polaris catalog uses Iceberg's built-in `ResolvingFileIO`. It sends `s3`, `s3a`, `s3n` to `S3FileIO` with vended credentials (prefix and bulk operations and storage credentials kept) and other schemes to `HadoopFileIO`. Checkpoints use the dedicated scheme `s3ckpt://`, mapped to S3A (`hadoop-aws` 3.3.4 and the AWS SDK v1 bundle 1.12.262 in the runtime image). `s3://` and `s3a://` stay unmapped, so table paths never reach S3A. No custom FileIO.
- **Credentials**: one static key per product environment bucket, RustFS user `ckpt-<bucket>` with only the policy `checkpoints-<bucket>`, created by the product bootstrap (`infra/rustfs/bootstrap-checkpoint-keys.py`), stored in `.runtime/credentials/` and staged as files. This is the one bounded exception to "workloads never receive static RustFS credentials": non-root, one bucket, one prefix, no table data.
- **Delivery**: an Airflow run container mounts only its own product environment's key (`prod` or `uat`); a Jupyter server mounts the `dev` keys of the user's owner or developer products, never `uat` or `prod`; analysts get none. `lakehouse_spark` sets S3A per-bucket keys and no global key, so several products work in one kernel and any other bucket fails closed.
- **Contract**: products set `checkpoint_path: s3ckpt://<bucket>/checkpoints` in `configs/<env>.yml`.

**Alternatives considered**:
- **STS with the job's own token** (the first requirement): proven to work with a Keycloak standard token exchange to an `aud=rustfs` token and a session policy limited to `checkpoints/`. It needs the exchange in both brokers and a JVM S3A credentials provider with renewal (credentials last at most an hour). Not chosen because it is the most custom runtime code; it remains the upgrade path, changing only the platform's S3A credential settings, not products' paths or notebooks.
- **Checkpoints inside table folders**: the target table's folder fails (offsets are written with the source's credentials), and the source's folder would be deleted by orphan-file cleanup or a table drop and fails for read-only sources.
- **A FUSE mount of the bucket** (the old Databricks mount pattern): needs host-level FUSE or a volume plugin, emulates renames with copy and delete, and still needs a static key; rejected.
- **A custom routing FileIO in Java**: unnecessary, since `ResolvingFileIO` already routes by scheme.
- **Snapshot bookkeeping instead of streaming**: would work for Iceberg sources only and would not serve future streaming jobs.

**Accepted limits**: shared keys per product environment (code in a Jupyter server can read its dev keys; a notebook and a dev stream with the same path share the checkpoint, accepted because dev is a sandbox); manual rotation with restarts; membership changes at the next server start; about 280 MB more per image; streams from Iceberg tables with delete or overwrite snapshots need the `streaming-skip-*` options; S3 renames are not atomic, so one writer per checkpoint.

**Follow-up**: propose upstream that Iceberg write `offsets/0` through the checkpoint's Hadoop filesystem, which would make the dedicated scheme unnecessary.

## Airflow browser authentication

The Airflow API server uses FAB OIDC with the confidential `airflow` client in the Keycloak `lakehouse` realm.

- **Endpoints**: browser authorization uses the host-reachable Keycloak hostname; token and user-info requests use Docker networking.
- **Token validation**: the configured issuer is validated explicitly. The RS256 JWKS is fetched from the internal Keycloak service address, so Docker loopback resolution does not send the request back to Airflow.
- **Callbacks**: the exact local callback URLs are `http://localhost:8085/auth/oauth-authorized/keycloak` and `http://127.0.0.1:8085/auth/oauth-authorized/keycloak`.
- **Exposure and recovery**: the Airflow service stays loopback-bound. The local FAB password login is a separate recovery route restricted to `AIRFLOW_ADMIN_USERNAME`.

**Role mapping** (since 2026-11-09):
- At each sign-in, `LakehouseSecurityManager` maps the user's groups to Airflow roles from every product file's `apps.airflow`, with `role-platform-admin` always `Admin`. `AUTH_ROLES_MAPPING` is a fixed identity map of the three role names.
- The API server mounts the product model and `data-products/` read-only. Other Airflow services load the module without importing the model.
- Airflow has no per-product permissions, so these roles apply platform-wide.
- An invalid product file fails closed: only the platform administrator signs in.

| Group (default product file) | Airflow role |
|---|---|
| `role-default-owner` | `User` |
| `role-default-developer` | `User` |
| `role-default-analyst` | `User` |
| `role-default-writer` | `Viewer` |
| `role-platform-admin` | `Admin` |

Users without a mapped group are denied OAuth login. The Airflow OIDC integration is browser-only and does not change API or service-account authentication.

Only `role-platform-admin` is Airflow `Admin`. Owners and developers are `User` (decided 2026-11-09; supersedes the Airflow SSO intent's `Admin` for owners and developers). Roles sync at every sign-in (`AUTH_ROLES_SYNC_AT_LOGIN`).

## RustFS console authentication

**Login flow**
- The RustFS console offers Keycloak sign-in through the confidential `rustfs` client in the `lakehouse` realm: Authorization Code with PKCE S256.
- The callback is derived from the browser host: `http://{localhost,127.0.0.1}:<console port>/rustfs/admin/v3/oidc/callback/default`. The console port is `RUSTFS_CONSOLE_HOST_PORT`, default 9001.
- Keycloak registers exactly those two callbacks, plus the post-logout URIs `.../rustfs/console/auth/login`. RustFS rejects static loopback redirect URIs, so the exact Keycloak list is the allowlist. Logins started on the S3 port fail at Keycloak.

**Reaching Keycloak**
- Keycloak advertises `keycloak.localhost:8080` for token, JWKS, and logout endpoints, and that name resolves to loopback inside containers.
- RustFS therefore reaches Keycloak over the internal network `lakehouse-local_rustfs-identity`, where Keycloak carries the alias `keycloak.localhost`. No other service joins that network.
- `RUSTFS_OUTBOUND_ALLOW_ORIGINS` allows exactly `http://keycloak.localhost:8080`.
- The `lakehouse-rustfs-groups` mapper puts `groups` in the ID token.

**Client secret**
- The secret is `.runtime/credentials/rustfs-oidc-client-secret`.
- `infra/rustfs/rustfs-entrypoint.sh` exports it into the RustFS process at start, because RustFS 1.0.4 has no file-based OIDC secret setting.
- It is absent from Compose files and `docker inspect`.

**Authorization and sessions**
- RustFS uses each `groups` value as a policy name. Each product's group policies and the aggregate `role-platform-admin` policy are described in `functional-design/lakehouse-product-access.md`.
- Users with no matching policy are refused a session. Console sessions last one hour.
- Logout is RP-initiated through Keycloak.
- If Keycloak is unavailable, new OIDC logins fail, existing sessions run to expiry, and RustFS retries discovery.

**Root and Polaris**: root static keys remain the break-glass console login and the identity Polaris uses server-side for STS.

**Known upstream limitation**: RustFS 1.0.4 embeds console v0.1.37. Its bucket-list page (`/rustfs/console/browser/`) remounts in a loop for non-admin users, which includes every OIDC user ([rustfs/console#271](https://github.com/rustfs/console/issues/271); fixed in console v0.1.38). Users open a bucket directly at `/rustfs/console/browser?bucket=<name>`. Follow-up: adopt the first RustFS release that bundles console v0.1.38 or later, and re-check the console's metadata-action needs.

## Jenkins CI authentication

**Service**
- Jenkins runs as the service `jenkins` in `compose.jenkins.yml` on `127.0.0.1:${JENKINS_HOST_PORT:-8090}`, unless `JENKINS_ENABLED=false`.
- Its home is `lakehouse-local_jenkins-home`, which holds the build history. Folders and jobs are configuration as code (see below) and are recreated at every start, also after a reset.

**Plugins**
- The image pins exactly 105 plugins in `infra/jenkins/plugins.txt`: the legacy versions plus `oic-auth 4.731.v4932b_506e767`, `nimbus-jose-jwt-api`, and `job-dsl 3732.v9a_c49a_61a_313`.
- The build compares `name:version` from every plugin manifest and fails on any mismatch, and `PLUGINS_FORCE_UPGRADE=true` makes the image authoritative over the home's plugins.

**Configuration as code**
- `infra/jenkins/casc/jenkins.yaml` is the template: the OIDC realm, the project-based matrix with its static entries (`role-platform-admin`, `jenkins-break-glass`), the escape hatch, executors, mode, crumb issuer, and root URL.
- `infra/products/render_jenkins.py` writes three files to `.runtime/container-mounts/`: `jenkins-casc.yaml` (the template plus `Overall/Read` per product group), `jenkins-jobs.groovy` (Job DSL: product folders with their permissions and jobs), and `jenkins-products.json` (the expected folders and jobs).
  - The init hook `infra/jenkins/init.groovy.d/reconcile-data-products.groovy` applies the Job DSL after Jenkins has loaded its jobs, then deletes the marked product folders and jobs that left the expected set. A Job DSL script in CasC would run before job loading and lose new folders.
  - `prepare-runtime.py` renders the files on `start`, and the operator scripts render them and restart Jenkins when one changed.
  - The files are rewritten in place, because a single-file bind mount keeps its inode.
- Endpoints follow the Airflow pattern: browser redirects use `keycloak.localhost:8080`; token, JWKS, and userinfo calls use `keycloak:8080`; the issuer is the canonical one. No network alias is needed.

**Keycloak client and secrets**
- The confidential `jenkins` client uses PKCE S256, exact `finishLogin` callbacks and `/` post-logout URIs for both loopback hosts, and a `groups` claim in the ID token (`lakehouse-jenkins-groups`).
- The client secret and the escape-hatch password are protected files read through `${trim:${readFile:...}}`.

**Builds**: pipelines run on the built-in node without the Docker socket. GitHub is scanned anonymously.

## Resource and data role model

Every data product has three environments in the **shared** Polaris catalogs, each with its own namespace, bucket, and StarRocks MV database. The `default` product:

| Environment | Catalog | Namespace | Bucket |
|---|---|---|---|
| Production | `lakehouse` | `default_lh` | `bucket-default` |
| UAT | `lakehouse_uat` | `default_lhuat` | `bucket-default-uat` |
| Dev | `lakehouse_dev` | `default_lhdev` | `bucket-default-dev` |

- **Paths**: each catalog's default base location is the default product's `<bucket>/<catalog>/`. Its allowed locations add `s3://<bucket>/<catalog>/` for every product.
- **Namespace locations**: a product's namespace has the location `s3://<bucket>/<catalog>/<namespace>/`, so tables resolve beneath `<bucket>/<catalog>/<namespace>/<table>`. For example, the production smoke table is `s3://bucket-default/lakehouse/default_lh/bootstrap_smoke_test/`.
- **Polaris flag**: a namespace outside the catalog's base bucket needs the server-wide Polaris feature `ALLOW_NAMESPACE_CUSTOM_LOCATION` (set in `infra/polaris/oidc.properties`). Polaris 1.8 ignores the per-catalog property and the `behavior-changes` form. Tables stay confined to the allowed locations.
- **OIDC filter**: it is the pattern `^role-[a-z][a-z0-9]{1,19}-(developer|analyst|owner|writer)$`, so new products need no Polaris restart.

Role semantics, Polaris grants, and RustFS console policies are described in `functional-design/lakehouse-product-access.md`. Polaris enforces catalog operations. Polaris-vended credentials constrain object access for workloads, and the group-named RustFS policies constrain direct console access. These data-platform privileges are distinct from the Airflow UI role mapping above. StarRocks adds its own role layer on top of Polaris (see `functional-design/starrocks-sql-access.md`).

## Data products

- **Configuration**: one YAML file per product in `data-products/` (`apiVersion: lakehouse.local/v1`). The file holds the environments, groups, access levels (none, read, write, manage), MV levels (none, read, author, manage), app mappings, and writer user.
- **Validation**: names, the group pattern `role-<token>-<role>`, the shared catalogs, collisions across files, and unknown keys. Names are locked once applied: `.runtime/state/data-products/<name>.json` records them.
- **Component interface**: every product-aware component script takes `--product FILE` (default: every file), `--dry-run`, and, where it holds data or members, `--inventory` and `--remove [--purge-data]`. Each script remains the only writer to its system.
- **Operator commands** (`scripts/operations/`):
  - `create-data-product.sh`: `--init <name>`; apply `<file>` with `[--dry-run] [--no-restart]`. Order: validate, Keycloak, RustFS, Polaris, Polaris sync, StarRocks, StarRocks sync, Jenkins render (folder, permissions, jobs), record state, Airflow, OpenMetadata (`openmetadata-product-sync.py`, skipped with a notice when it isn't running).
  - `remove-data-product.sh <name> [--purge-data] [--yes] [--dry-run]`: refuses `default`, inventories, asks for the typed name, backs up to `.runtime/backups/<time>-remove-<name>/`, then removes in reverse order (Jenkins folder and entries, StarRocks, Polaris roles, Polaris namespaces and locations, RustFS, Keycloak). It syncs and deletes the file, then updates Airflow, so a failed run resumes.
  - `create-user.sh <username> …`: one enabled user, no groups.
  - **Admin sign-in**: all three sign in to the Keycloak `lakehouse` realm as a platform administrator (`--admin-user`, `--admin-password-file`, `LAKEHOUSE_ADMIN_PASSWORD`, or a hidden prompt; never an argument) and refuse non-members of `role-platform-admin`. Polaris, RustFS, and StarRocks use the protected bootstrap credentials.
- **Concurrency**: a lock directory, `.runtime/state/data-products/.lock`, allows one create or remove at a time.
- **Restarts**: Jenkins when its configuration, folders, or jobs change (the dry run prints the folders and jobs to create or delete), and Airflow when the bundles or writers change (a product with a `repo` created or removed, or its `repo` changed): `apply_airflow` in `scripts/operations/lib/data-products.sh` runs `start-airflow` when the fingerprint differs and Airflow is running (`--no-restart` prints the command; `--dry-run` lists the bundles). Sign-in mappings need no restart: JupyterHub, Airflow, and the scheduled sync read the mounted files.

## Compose modules

One Compose project, `lakehouse-local`, split into module files. Resource names are the same as in the former single `docker-compose.yml`.

| File | Services | Selected by |
|---|---|---|
| `compose.core.yml` | keycloak-db, keycloak, ldap, polaris-db, polaris-schema-init, polaris-audit-export-init, polaris-audit-purge, polaris, polaris-group-reconciler, rustfs; networks core, data-access, rustfs-identity, polaris-audit (internal: polaris-db, joined by the StarRocks FE and BE), airflow-audit (internal: airflow-postgres, joined by the StarRocks FE and BE) | always |
| `compose.jupyter.yml` | jupyterhub; network jupyter-user; volume jupyterhub-state | `JUPYTER_ENABLED` (default true) |
| `compose.jenkins.yml` | jenkins; volume jenkins-home | `JENKINS_ENABLED` (default true) |
| `compose.starrocks.yml` | starrocks-fe, starrocks-be; networks starrocks, starrocks-agent (internal, `STARROCKS_AGENT_SUBNET`, the FE and the agent's StarRocks MCP server), starrocks-bi (internal, `STARROCKS_BI_SUBNET`, the FE and Metabase) | `STARROCKS_ENABLED` (default true) |
| `compose.librechat.yml` | librechat, librechat-mongodb, semantic-models-mcp, starrocks-mcp, glossary-mcp (profile `librechat`; LibreChat and glossary-mcp also join `openmetadata-web`); networks librechat (internal), librechat-egress; volumes librechat-mongodb, semantic-models-cache. Keycloak joins `librechat-identity` (core, alias `keycloak.localhost`) | the `start-librechat`, `librechat-status` and `stop-librechat` commands (with StarRocks); `stop` also stops it |
| `compose.metabase.yml` | metabase, metabase-db, metabase-sync (profile `metabase`); networks metabase (internal), metabase-egress, metabase-web (published port only, no outbound NAT); volumes metabase-db-data, metabase-models-cache. LDAP and Keycloak join `metabase-identity` (core, internal); the FE joins `starrocks-bi` | the `start-metabase`, `metabase-status` and `stop-metabase` commands (with StarRocks); `stop` also stops it |
| `compose.openmetadata.yml` | openmetadata, openmetadata-migrate, openmetadata-db, openmetadata-search (profile `openmetadata`); networks openmetadata (internal), openmetadata-web (published port only, no outbound NAT); volumes openmetadata-db-data, openmetadata-search-data. Keycloak joins `openmetadata-identity` (core, internal, alias `keycloak.localhost`); the FE, the Airflow API server and Metabase join `openmetadata-ingest` (core, internal, `OPENMETADATA_INGEST_SUBNET`) | the `start-openmetadata`, `openmetadata-status` and `stop-openmetadata` commands (with StarRocks and Airflow); `stop` also stops it and pauses its DAG |
| `compose.airflow.yml` | Airflow (`airflow-postgres` with TLS), its token broker, the one-shot `airflow-audit-export-init`; networks airflow-internal, airflow-spark | the `start-airflow`, `airflow-status`, and `stop-airflow` commands |

- **One file list**: `scripts/lakehouse.sh` reads the flags from the environment or `.env` (case-insensitive) and builds `COMPOSE` (core plus enabled modules), `AIRFLOW_COMPOSE` (that plus Airflow) and `LIBRECHAT_COMPOSE` (that plus the LibreChat module) `METABASE_COMPOSE` (that plus the Metabase module) and `OPENMETADATA_COMPOSE` (core, StarRocks, Airflow and the OpenMetadata module) in one place. Every other script passes its files explicitly, and no command relies on a default Compose file.
- **Reproducible builds**: both entry scripts export `BUILDX_NO_DEFAULT_ATTESTATIONS=1`. With the containerd image store, BuildKit otherwise adds a timestamped attestation, so every cached build gets a new image ID and running containers are recreated on each start.
- **Orphans**: both entry scripts export `COMPOSE_IGNORE_ORPHANS=true`. A command that passes only some module files would otherwise label the other modules' containers orphans and suggest `--remove-orphans`, which deletes them.

## Startup and bootstrap

**Start.** `scripts/lakehouse.sh start`:
1. creates only missing protected runtime credentials (`scripts/setup/prepare-runtime.py`), including the LDAP admin and bind passwords, the Hub maintenance token, the LDAP and StarRocks TLS material, and Keycloak's `truststore-paths`; builds the shared Spark runtime image
2. if Jupyter is enabled: prepares the Hub broker certificates, checks the user subnet and credentials, and builds the Hub and single-user images
3. starts the core databases (`polaris-db` with TLS), RustFS, and `ldap` (built from `infra/ldap/`), runs the Polaris schema initialization, then starts Keycloak (which waits for `ldap` and trusts its CA) and Polaris (recreated when its generated properties changed), and waits for health
4. runs the Keycloak realm bootstrap:
   - it first ensures and tests the `lakehouse-ldap` provider, so every user created afterwards lands in LDAP
   - it creates `role-platform-admin`, every product's groups (from `data-products/`), the clients, and any missing bootstrap users
   - it gives `role-platform-admin` the `lakehouse` realm's `realm-admin` role, and never changes an existing user
5. runs the Polaris audit export bootstrap (`polaris-audit-export-init`; a failure warns) and starts `polaris-audit-purge`
6. starts each enabled module (JupyterHub, Jenkins, StarRocks with its TLS material and runtime bootstrap, including the catalogs `polaris_audit` and `airflow_audit`), and prints a notice for each disabled one

**Product bootstrap.** `scripts/bootstrap-default-product.sh` provisions provider resources and grants for **every** product file (`default` first), then records the applied names:
1. reruns `start` and the realm bootstrap, then `scripts/bootstrap/bootstrap-users.sh`, which resets the five bootstrap users to their default password and single group
2. creates the buckets, then the RustFS group policies
3. creates catalogs and grants, and reconciles memberships
4. verifies writer authentication
5. runs Spark smoke-table create/write/read checks (`scripts/bootstrap/smoke-spark.sh`) on the shared runtime image `local/lakehouse-spark-runtime:3.5.9_1.10.2`, with explicit OAuth2 catalog authentication
6. runs the StarRocks bootstrap and user reconcile

Reruns preserve bucket objects and do not duplicate smoke rows. The realm and policy bootstraps refuse conflicting existing configuration. The only automatic change to existing configuration is narrow: a policy that exactly equals its previous approved definition is upgraded. `scripts/verify/rustfs-oidc.py` and `scripts/verify/jenkins-oidc.py` check the RustFS and Jenkins OIDC wiring read-only. `scripts/lakehouse.sh stop` stops the enabled modules and core, and preserves named volumes.

**Reset.** `scripts/lakehouse.sh reset` (`scripts/operations/reset-lakehouse.py`) deletes all local platform state:
- `lakehouse-local` containers, plus Jupyter user servers and Airflow Spark runs by runtime-role label
- the ten data volumes (including StarRocks, `ldap-data` and `airflow-logs`) and the `lakehouse-jupyter-home-*` volumes
- the nine networks (including `lakehouse-local_starrocks`, `lakehouse-local_polaris-audit` and `lakehouse-local_airflow-audit`)
- `.runtime/credentials`, `.runtime/container-mounts`, `.runtime/airflow-dag-bundles`, and `.runtime/state` (the applied product names)

It lists what it will delete first. The product files in `data-products/` are kept, and the rebuild recreates every product with empty buckets. It needs the typed word `reset`, or `--yes`, and `--dry-run` only lists. A path guard refuses symlinks and other paths. Images, other projects, other `.runtime` entries such as `backups`, and anything outside the repository are kept. It is irreversible, and a rebuild is `bootstrap-default-product.sh`.

**Airflow.** `scripts/lakehouse.sh start-airflow`:
1. prepares Airflow secrets (including the broker's Viewer password) and certificates
2. stages the product writers and generates and validates the bundle list
3. additively bootstraps the Keycloak Airflow client and group mapper
4. starts `airflow-postgres` (TLS) and drops the audit views (`airflow-audit-export-init drop`), then builds the Airflow images and starts the control plane (`airflow-init` migrates and recreates the `lakehouse-broker` Viewer); recreates the broker when the fingerprint changed
5. waits for service readiness, then re-creates the audit login and views (`airflow-audit-export-init apply`; a failure warns)
6. waits for DAGs from every product bundle (`scripts/verify/airflow-dags.sh`), warning about DAG IDs without their bundle prefix, without running DAGs
7. records the fingerprint

**Airflow run hygiene** (since 2026-11-30, [Airflow Run Hygiene intent archive](../../archive/20261130-airflow-run-hygiene/intent-summary.md)):
- **Heartbeat timeout:** 30 minutes, so tasks frozen while the host sleeps resume.
- **Task logs:** on the named volume `airflow-logs` (scheduler, API server, DAG processor, triggerer), cleaned of files older than 30 days daily by `airflow-log-cleanup` (no network).
- **Leftover run containers:** removed by `create_cluster` after 24 hours.
- **Status lines:** `airflow-status` shows `spark-run-containers`; `status` shows `rustfs-auth`, the storage credential refusals in the last hour.

`scripts/lakehouse.sh stop-airflow` stops Airflow services and Spark runs while preserving provider data, Airflow metadata, and Bundle checkouts. Keycloak clients and mappers are persistent realm configuration and are not removed by stopping services.

**Secrets.** All published host endpoints bind to loopback. Protected credentials remain under `.runtime/credentials/` and must be backed up separately using encrypted storage. No secrets belong in source control, reports, or command output.

## StarRocks SQL engine

**Runtime**
- `compose.starrocks.yml` holds `starrocks-fe` and `starrocks-be`. The upstream `starrocks/fe-ubuntu` and `be-ubuntu` 4.1.7 images are pinned by multi-arch digest, with no custom build.
- **Ports**: SQL on 9030 and HTTP on 8030, bound to loopback.
- **Networks**: `core` (Keycloak, Polaris, the scheduled reconciler), `data-access` (RustFS), and an internal `lakehouse-local_starrocks`.
- **Volumes**: `starrocks-fe-meta` and `starrocks-be-storage`.
- **Memory**: `STARROCKS_FE_MEMORY_LIMIT` (default 3g since 2026-12-03; FE heap 1280 MB) and `STARROCKS_BE_MEMORY_LIMIT` (default 4g). The FE needs about 1 GiB outside its heap (class metadata, ~330 thread stacks, compiled code, GC and network buffers), so its limit is at least the heap plus 1 GiB (a test enforces it); with 2g it was OOM-killed whenever its heap filled from background work. It runs with `-XX:NativeMemoryTracking=summary` (`jcmd <pid> VM.native_memory summary`).
- **Config**: the tracked `infra/starrocks/conf/{fe,be}.conf` is mounted read-only. `infra/starrocks/fe-entrypoint.sh` adds the TLS keystore settings from protected files.
  - **Forced TLS**: `fe.conf` sets `ssl_force_secure_transport = true`, so every MySQL-protocol connection must use TLS.
  - **LDAP**: LDAPS to `ldap:636`, verified with the LDAP CA mounted at `/run/certs/ldap-ca.crt`.
  - **Bind pattern**: `uid=${USER},ou=people,…` is a runtime setting. `fe.conf` would expand `${USER}` as an environment variable and the FE would refuse to start, so it is set by the runtime bootstrap and re-applied by every user sync.

**Lifecycle**
- `scripts/lakehouse.sh` adds `compose.starrocks.yml` to the module file list when enabled (see [Compose modules](#compose-modules)).
- `start` prepares the TLS material, starts FE and BE, and runs `bootstrap-starrocks.py --runtime-only` (root password once, BE registration, LDAP bind pattern).
- The product bootstrap runs `bootstrap-starrocks.py` (catalogs, MV databases, roles) and `reconcile-starrocks-users.py`.
- `status` and `stop` include StarRocks and the scheduled reconciler (stopped first; `start` starts it last once the product bootstrap has set it up), and `reconcile-starrocks [--dry-run]` runs the user sync on demand.
- The reset removes both StarRocks volumes and the network.

**Identities**
- **Catalog identity**: the confidential Keycloak client `srv-starrocks`, whose service account is in every product's writer group. Its Polaris principal, `service-account-srv-starrocks`, is created by the existing group reconciler.
- **People and service users**: they log in with their own username and LDAP password (`authentication_ldap_simple`); the FE binds to LDAP as the user and holds no LDAP secret. The former token login, with the `starrocks` Keycloak client and `starrocks-token.sh`, was retired on 2026-11-09.
- **Secrets**: the root password, the `srv-starrocks` secret, and the TLS keys live in `.runtime/credentials`. The keystore and its password are staged read-only in `.runtime/container-mounts`.

**Interfaces**
- **Iceberg REST**: `http://polaris:8181/api/catalog` with OAuth2 client credentials against `http://keycloak:8080/.../token`, `scope=openid`, and vended credentials.
- **LDAP**: `ldaps://ldap:636`, binding as `uid=<user>,ou=people,dc=lakehouse,dc=local`.
- **SQL and JDBC**: username and password over TLS from the local StarRocks CA.
  - **CLI**: `scripts/clients/starrocks-login.sh` (MySQL 9.7 client, cleartext plugin, `VERIFY_IDENTITY`).
  - **JDBC, DBeaver, and BI tools**: username and password with `sslMode=REQUIRED` or `VERIFY_IDENTITY`. Connector/J 9.3.0 was verified, and a plain-text connection is refused.
- **Scheduled sync**: its MariaDB client connects with `--ssl --ssl-verify-server-cert` and the StarRocks CA.

## StarRocks audit capture

Since 2026-11-26 ([StarRocks Audit Capture intent archive](../../archive/20261125-starrocks-audit-capture/intent-summary.md)).
- **Capture**: StarRocks' AuditLoader plugin 5.0.0 ("for 3.3.11+"), vendored at `infra/starrocks/plugins/auditloader-5.0.0.zip` with `auditloader.lock` (source URL, SHA-256, Apache-2.0) because StarRocks publishes it only at an unversioned URL. `infra/starrocks/audit_capture.py`, run by `bootstrap-starrocks.py` on every start (`--runtime-only`) and before the grants in full runs, creates `starrocks_audit_db__.starrocks_audit_tbl__` (AuditLoader 4.1 columns plus `ScanStats`; one partition per day of `timestamp`, UTC; 7 days), the loader user `srv-auditloader` (native password in `.runtime/credentials/`, `INSERT` on that table only), verifies the package, renders its `plugin.conf` into `.runtime/starrocks-audit/auditloader.zip` (mounted read-only into the FE) and installs it, reinstalling only when the built package changes. The FE keeps installed plugins in the volume `starrocks-fe-plugins`. `fe.conf` sets `audit_log_modules = slow_query,query,connection` (rows with `queryType` `query`, `slow_query`, `connection`, `disconnection`). A capture failure is reported and doesn't stop `start`; `status` prints the capture state.
- **Access**: product files may declare `platform_sources.starrocks_audit` (`none` or `read` per role); `read` is `SELECT ON TABLE` the staging table in `default_catalog`, planned, rendered and parsed by the StarRocks grant planning like every other grant. Only `audit.yaml` declares it (owner, developer, writer).
- **Connections for workload code**: `lakehouse_starrocks.connect()` (PyMySQL, in the lock) over TLS verified with the StarRocks CA: in Airflow runs as the product writer with the run's token (renewed through `POST /v1/runs/token`), in Jupyter as the signed-in user's Keycloak username with a `getpass` password. The DAG factory mounts the CA into run containers and sets `LAKEHOUSE_STARROCKS_HOST`, `_PORT`, `_CA`, `_USER`; the JupyterHub spawner mounts the CA (checked through the Hub's own read-only copy) and sets the same variables, the user from the validated `preferred_username` (JupyterHub's own user name is the Keycloak ID).
- **Start order**: `.runtime/starrocks-audit` is created before StarRocks starts, and the StarRocks certificates before JupyterHub (the Hub mounts the CA; Docker would otherwise create a directory in its place).
- **Verified 2026-11-26**: plugin installed and idempotent; rows within a minute including logins; the loader's password change captured masked by StarRocks (`IDENTIFIED BY '***'`); grants only for the audit product's owner, developer and writer; the audit product's uat loads through the writer's token login; Jupyter password login.

## Polaris audit capture

Since 2026-11-30 ([Polaris Audit Capture intent archive](../../archive/20261126-polaris-audit-capture/intent-summary.md)). Design: `functional-design/polaris-audit-export.md`.
- **Capture**: `prepare-runtime.py` merges the managed keys of `infra/polaris/polaris_audit_events.py` into Polaris's properties: listener `persistence-in-memory-buffer` (5 s / 5 events), an allowlist of every Polaris 1.8.0 event type except `CHECK_EXISTS_TABLE` (147 of 149), `config_response` dropped, reporter `persisting`. `lakehouse_spark` leaves Iceberg's REST metrics reporting on, so Spark sends scan and commit reports; StarRocks' catalogs send scan reports as `service-account-srv-starrocks`.
- **Exposure**: `polaris-audit-export-init` (one-shot, every start) creates the logins `polaris_audit_reader` (read-only, three views) and `polaris_audit_purge` (`DELETE` on the three source tables) and the schema `audit_export` with `polaris_events`, `polaris_scan_reports`, `polaris_commit_reports` (realm `lakehouse`, names resolved, `jsonb` as text), in one transaction. StarRocks reads them through the JDBC catalog `polaris_audit` (vendored PostgreSQL JDBC 42.7.14, SHA-256 locked, `verify-full`), granted by `platform_sources.polaris_audit` (`USAGE` on the catalog and `SELECT` on `audit_export`).
- **Retention**: `polaris-audit-purge` deletes rows older than 30 days hourly, in bounded batches, over TLS; `status` shows it as `audit-purge`.
- **Upgrades**: the views block Polaris schema migrations: drop `audit_export` before upgrading Polaris, and refresh the event-type allowlist from the new image.
- **Verified 2026-11-27/30**: TLS required for the new logins; filter and grants; purge; Spark commit and scan reports; the audit product's uat and production loads. Incidents during the deploy (recorded in the archive): a wrong allowlist key stopped Polaris for 7 minutes; a core-only Compose command recreated `polaris-db` without a module network (hence the core-defined `polaris-audit` network); stale storage credentials after the host slept (restart Polaris; in `limitations.md`).

## Airflow audit exposure

Since 2026-11-30 ([Airflow Audit Exposure intent archive](../../archive/20261130-airflow-audit-exposure/intent-summary.md)). Design: `functional-design/airflow-audit-export.md`.
- **Exposure**:
  - `airflow-audit-export-init apply` creates the login `airflow_audit_reader` (read-only; four views; nothing on `public`) and the schema `audit_export`, in one transaction. Its views are `airflow_dag_runs`, `airflow_task_instances`, `airflow_task_instance_history` and `airflow_log`: every row, timestamps in UTC, `jsonb`/uuid as text, `updated_at_ms`/`dttm_ms` for watermarks.
  - StarRocks reads them through the JDBC catalog `airflow_audit` (same driver and lifecycle as `polaris_audit`, `verify-full`), granted by `platform_sources.airflow_audit`.
- **Transport**:
  - `airflow-postgres` serves TLS with its own CA. `infra/airflow/pg_hba.conf` admits the reader only over `hostssl`; Airflow's own connections are unchanged.
  - The internal network `airflow-audit` (core-defined) is shared only with the StarRocks FE and BE.
- **Upgrades**: `start-airflow` drops the views before `airflow-init` migrates and re-creates them after (views block a migration that changes a used column; verified on a schema copy).
- **Retention**: none (Airflow keeps its rows).
- **Shared code**: `infra/starrocks/audit_catalogs.py` (`CatalogSpec` per catalog) and `scripts/setup/postgres_tls.py` (`TlsTarget` per database) serve both Polaris and Airflow. Polaris properties, fingerprint and files are unchanged (`polaris_audit` stayed `unchanged` live).
- **Verified 2026-11-30**:
  - TLS-only reader, `verify-full`, wrong CA refused, read-only, no access to Airflow's tables;
  - network members; StarRocks types and counts; grants only to the audit product's owner, developer and writer;
  - status lines; audit loads after the change.

  Incident during Build and Test: branch switches while the platform ran broke single-file mounts (audit runs failed 09:50–13:20Z, Polaris purge failed); the containers were recreated (recorded in the archive).

## Spark lineage capture
Every Spark session built by `lakehouse_spark.create_spark_session` (Airflow runs and Jupyter) records OpenLineage events, with column lineage, in the platform bucket `lakehouse-lineage` (RustFS): no database, no service, no dependency on StarRocks. Current since 2026-12-02 (intent [Spark OpenLineage Capture](../../archive/20261202-spark-openlineage-capture/intent-summary.md)); reference `docs/reference/spark-lineage.md`; functional design [`functional-design/spark-lineage-capture.md`](functional-design/spark-lineage-capture.md).

- **Image**: `openlineage-spark_2.12` and `transports-s3` 1.55.0 (SHA-256 lock `infra/spark-runtime/openlineage.lock`) and the platform extension `lakehouse-openlineage-streaming.jar` (`infra/spark-openlineage-streaming`, built in the image's Maven stage).
- **Session settings**: listener; OpenLineage's `transform` transport (`LineageBucketInputs`) around the S3 transport (`http://rustfs:9000`, prefix `<product>/<env>/<yyyy-mm-dd>/<run-uuid>/`); namespace `lakehouse.<product>.<env>`; facets `spark_unknown`, `spark.logicalPlan`, `debug` disabled. No key mounted: no lineage at all.
- **Storage and keys** (`infra/rustfs/bootstrap-lineage.py`, run by `start` and the product scripts): bucket versioned with a 30-day lifecycle; one write key per product environment (`lineage-<product>-<env>`: put and get below its prefix only), given to the driver JVM only (`-Daws.sharedCredentialsFile`); one reader key per product reading `platform_sources.spark_lineage` (S3A key for that bucket only). `rotate-lineage-keys`; `status` line.
- **Airflow**: the DAG factory mounts the run's keys and passes the parent job per task attempt and `LAKEHOUSE_JOB_NAME=<dag_id>.<task_id>` in each submit command's environment.
- **Extension**: column-lineage inputs for streaming reads of catalog tables (`StreamingDataSourceV2Relation`, the `LogicalRDD` of a `foreachBatch` micro-batch over Iceberg partitions) and Python UDF results; merges a lineage-bucket reader's per-file inputs. Follows OpenLineage 1.55's internal API: `scripts/verify/openlineage-streaming-lineage.sh` must pass after an upgrade.
- **Limits**: a DataFrame built from collected rows has no input; a cached micro-batch keeps column lineage but drops its table from the inputs; a UDF result depends on every column the UDF reads.

## Observability
The platform has no metrics, logging or tracing stack (future work). It records its own activity (StarRocks audit, Polaris catalog events and Iceberg reports, Airflow runs and audit log, Spark lineage), keeps task logs 30 days, and reports health and capture status through `status` and `airflow-status`; the audit data product loads the records into tables. One reference for all signals, their retention and grants, the keys that join them, the status lines and investigation runbooks: `docs/reference/observability.md` (intent [Observability Docs](../../archive/20261203-observability-docs/intent-summary.md)).

## Verification status and known limits

**Platform bootstrap.** U1 runtime readiness, U2 writer and negative-token checks, U3 RustFS bucket/STS checks, and the U4 end-to-end bootstrap and four-role positive/negative Spark access matrix passed on the local `linux/arm64` Docker engine. During a Keycloak outage, new token issuance and group reconciliation fail, while already-issued unexpired access tokens may continue until expiry.

**Airflow writer token.** For this intent:
- builds, static checks, and automated suites passed
- the designated main E2E run passed
- the user subsequently reported building the shared image and successful main and UAT DAG runs

Those later run IDs and revisions were not independently retrievable in that session and are recorded as user-confirmed.

**Spark S3 checkpoints (2026-11-11).** Host suite 583 passed, 3 skipped (P1 to P4). Live: three checkpoint keys converged idempotently; key scope 27/27; rotation refused the old secret at once; an Iceberg availableNow stream ran and resumed with no reprocessing in a new session, and a bucket without a key was refused; `default-uat-test_environment` 8/8 with only the uat key mounted; user-confirmed in JupyterHub as `joe-developer`. Not run: a second product, a production run.

**Data product Airflow bundles (2026-11-09).** Suite 393 passed (1 known drift failure); broker tests in its image 11 passed (P4); workload repository 61 passed. Live: `default-main`/`default-uat` registered; Viewer only; `srv-default-writer` and `srv-bttest-writer` selected per product, renewals kept the writer, revoke worked; `unknown_product` and `unknown_dag` refused; a UAT DAG run succeeded end to end; a test product was created (Airflow recreated), re-applied (unchanged), and removed. `bundle_mismatch` is unit-tested only (no real DAG can produce it).

**Airflow Keycloak SSO.** Verification:
- the client contract tests (8) and SSO authorization tests (6) passed after the runtime corrections
- the local Airflow API/UI returned HTTP 200
- both exact callbacks matched
- the running FAB client retrieved the RS256 JWKS
- production/UAT DAG registrations were verified without running a DAG

Successful interactive login and role assignment after the JWKS correction were not verified. The user accepted that verification limitation as a waiver; it is not a successful end-to-end authentication result.

**RustFS console OIDC** (2026-10-30), verification passed:
- the RustFS, Keycloak, and Polaris suites (84 tests, including Hypothesis policy properties)
- `verify-rustfs-oidc.py` (7/7)
- bootstrap idempotency
- the Polaris STS regression check
- a headless login and authorization run with temporary users (19/19: per-role access, refusal without a product group, RP-initiated logout)
- a user-confirmed interactive developer login through a bucket view

The upstream bucket-list loop above is a documented limitation.

**Jenkins onboarding and SSO** (2026-10-31). Passed:
- `verify-jenkins-oidc.py` 9/9, also after a restart
- idempotent bootstrap and migration reruns
- the plugin set equals `plugins.txt`
- a verified home copy
- a headless SSO and permission run with temporary users: owner Administer; developer read and build; analyst read-only; writer and no-group users denied; escape hatch; logout
- RustFS, Airflow, and JupyterHub unaffected
- an interactive login confirmed by the user

**Verification waiver (user-accepted; not a pass)**: no successful workload CI build. `main` #11 and `uat` #4 ran the full pipeline and failed on one `opensource-lakehouse` unit test after commit `00b6623` ("rename dag"), a workload regression outside scope.

**Environment reset and bootstrap users** (2026-10-31). Passed:
- a real reset and a rebuild from nothing
- all five users log in with the default password, with one group each and the right Polaris role
- rerunning `bootstrap-users.sh` restored the defaults after deliberate changes, and left other users alone
- RustFS OIDC and STS, the Polaris negative cases, and the role matrix
- an Airflow broker token as `srv-default-writer`
- platform-admin realm administration: 200 on `lakehouse`, 403 on `master`
- a user-confirmed JupyterHub login

The Jenkins verifier passed 8 of 9; the CI job is absent after the reset. Not run: the Keycloak outage test.

**StarRocks integration** (2026-11-09). Passed:
- runtime, with idempotent reruns
- catalogs and smoke reads through vended credentials
- grant enforcement
- token login over verified TLS for all five bootstrap users
- the full read and write matrix
- MV create, sync refresh, and scheduled refresh
- reconcile drift in both directions, opt-out, and the scheduled sync
- JDBC with Connector/J 9.3.0 (`REQUIRED` and `VERIFY_IDENTITY`)
- memory fit (FE about 0.8 of 2 GiB, BE about 0.45 of 4 GiB)

Not run: load or performance tests, and Power BI.

**Cleanup and modular Compose** (2026-11-09). Passed:
- the product bootstrap end to end, including the Spark smoke tables and the StarRocks steps
- a repeat `start` and a stop and start leave container IDs unchanged
- opt-outs: core-only `status` and `start`, with module containers untouched
- verifiers: RustFS OIDC and STS, Polaris checks, the full role matrix including its Spark part, Airflow DAGs, and a StarRocks login

The Jenkins verifier passed 8 of 9 (the workload CI job is missing).

**Data product and user scripts** (2026-11-09). Passed:
- the `default` migration to namespace-scoped grants: the role matrix was identical before and after, and Polaris and StarRocks converged
- a new product `sales`, created, verified with cross-product isolation both ways, edited and reapplied with additions and revocations, then removed (refused with data, purged, resumed)
- a new user, with duplicate and non-admin refusals, and StarRocks access following the group
- app mappings checked in the running containers, and the rebuilt scheduled sync
- the sign-in verifiers

Not run: interactive browser sign-ins of a new product's users.

**StarRocks LDAP login** (2026-11-09). Passed:
- the LDAP image on its own (seed, verified LDAPS bind, plain LDAP refused, anonymous reads denied, restart)
- a start with the federation created and tested
- migration of the five existing users: Keycloak database backed up; entries written with known passwords (Argon2) and verified; users imported and restored; a Jupyter home copied and verified, the old volume and Hub user deleted; the token client removed; JWT StarRocks users switched in place; a rerun was empty
- Keycloak sign-ins
- StarRocks password logins for people and a service user, with exact roles; wrong-password and plain-text refusals
- a password change reaching StarRocks at once
- a new user and a product writer created in LDAP and logging in
- Connector/J with `REQUIRED` and `VERIFY_IDENTITY`
- writer token, role matrix, RustFS OIDC, and the scheduled sync over TLS
- self-heal of the bind pattern

Not run: interactive JupyterHub and Airflow sign-ins of migrated users (DBeaver and BI-tool logins were later user-confirmed, 2026-11-09); a destructive reset and fresh install; an Airflow DAG run.

**Data product Jenkins pipelines** (2026-11-10). Passed:
- the suite (422 passed, 2 skipped, Hypothesis P1 to P5) and the image's plugin version check
- `jenkins-oidc.py` 10/10, including the product folder check
- `default_ci` built `main` and `uat`; `default_cd` scanned unauthenticated
- the ACL for every group, with cross-product isolation both ways
- a test product created, its `repo` removed, removed, re-created from scratch, and re-applied unchanged (no restart)

Not run: a `_cd` build of a real pull request, a `reset`, interactive per-role Jenkins logins.

**Platform DAG factory** (2026-11-10). Passed:
- host suite 458 passed (Hypothesis P1, P3, P4), Airflow-image suite 49 passed (P2), workload repository 36 passed (P5)
- the old DAGs kept working with the platform side live; after the push both `default` DAGs come from the stub with unchanged IDs
- a UAT run 7/7 (one earlier run lost a task to a transient "dubious ownership" bundle refresh, not reproduced)
- Jenkins `default_ci` `main` and `uat` with the validation stage

Not run: a production run, a CI refusal of a pushed invalid branch, interactive `task_args()` in Jupyter.

**Shared workload requirements** (2026-11-10). Passed:
- host suite 517 passed, Airflow image 51 passed, broker image 13 passed, workload repository 51 passed with DuckDB
- both images built with their lock checks; the parity verifier
- `default-uat-test_environment` 8/8 without extras; `default-uat-generate_tpch` 13/13 with `duckdb==1.5.6` and the TPC-H counts checked
- a run after `start-airflow` without a broker restart (the Viewer token re-sign-in); the DAG processor parsing only `dags/lakehouse.py`
- Jenkins `default_ci` `main` and `uat` with the extras check; a user-confirmed JupyterHub kernel, `git clone`, extras command and notebook

Not run: a production run of `generate_tpch`; a CI refusal of a pushed invalid `requirements.txt`.

**Platform Spark session helper** (2026-11-10). Passed:
- host suite 530 passed, Airflow image 51 passed, workload repository 85 passed (84 on Python 3.10 in the image)
- both images with the lock and `lakehouse_spark` import checks; the parity verifier
- the previous workload code on the new images, then `ad1ca8d`, `41ee812`, `42de0f3`: UAT `test_environment` 8/8 and `generate_tpch` 13/13 each; Jenkins `default_ci` `main` and `uat` for each
- a kernel of the new Jupyter image: widgets, `parse_task_args`, the resolver's refusal without a token source

- an interactive JupyterHub run on the new image, user-confirmed after closure ("interactive run completed correctly", 2026-11-10)

Not run: a production run.

**Not run anywhere**: performance testing (vulnerability scanning runs in `.github/workflows/vulnerability-scan.yml`).

**Other known limits.**
- The prior bootstrap intent's closure was user-approved with a verification waiver. For that intent, the human PKCE callback browser flow and some reconciliation failure-path diagnostics were not tested.
- The reconciler and the realm bootstrap use a protected Keycloak bootstrap administrator. Replace it with a least-privilege identity before shared deployment.
- The approved Polaris `require-header=false` setting was specific to the single configured realm and earlier Iceberg 1.8.1 behavior. Reassess strict realm-header enforcement before adding realms.
- Concurrent workload, resilience, and live role-matrix checks remain unverified where noted in their respective intent records.
- StarRocks owners and platform admins cannot drop Iceberg tables through StarRocks: Polaris refuses `TABLE_DROP` for the writer-level `srv-starrocks`. Owners drop through Spark or Polaris.
- Every product's namespace **names** are visible to anyone with access to a shared catalog (`NAMESPACE_LIST` is catalog-level); contents are not.
- A new product becomes readable through StarRocks within about five minutes, when the shared catalogs renew their `srv-starrocks` token with the new writer group.
- Airflow rights from any product file apply platform-wide. Jenkins rights apply to the product's folder only.
- Product repositories can still add `.py` files under `dags/` that Airflow would parse; CI refuses them, and an enforcing bundle class is a later phase. Airflow scans nothing outside `dags/`. Workflow `args` are never templated.
- `./scripts/lakehouse.sh start` and `start-airflow` don't recreate the databases or the scheduled Polaris reconciler; after moving this workspace's folder they need a forced recreation (see the Repository Rename intent's deploy instructions).
- JupyterHub imports `infra/products/data_products.py` once, at start: after that module changes, the Hub fails closed on newer product files (admitting only platform admins) until it restarts.
- Jupyter extras (`lakehouse-install-requirements`) last one server session, because only `~/work` is a volume. Product extras come from public PyPI on every run and need prebuilt aarch64 wheels.
- Workload code from `opensource-lakehouse` `ad1ca8d` on needs `lakehouse_spark` in the images; rebuild the images before updating a product repository to it. In Jupyter every notebook starts a Spark session in its Initialization, also when it doesn't use one.
- Jenkins has no webhooks: it scans every 5 minutes (`_ci`) and 30 minutes (`_cd`), and pull request discovery is unauthenticated (60 GitHub API requests per hour) and github.com only.
- While `ldap` is down, Keycloak sign-ins of federated users and StarRocks password logins fail; client service accounts, issued tokens, and open sessions keep working. LDAP is a single local node.
- After an FE restart outside `lakehouse.sh start`, StarRocks password logins fail until the next user sync re-applies the bind pattern (at most five minutes).
- `lakehouse.sh start` replaces staged files in `.runtime/container-mounts/` atomically; running containers with single-file mounts see the new content only after a restart.
- This local single-node setup is not a production, HA, or multi-host certification.

## Operational entry points

Documentation is organized for navigation: `README.md` is the landing page (objective, architecture, components, quick start, the data product definition, user journeys, security, known limitations, future work); `docs/components.md` describes how the components fit together and the Compose modules; `docs/reference/data-products.md` holds the data layout, the data product file, access levels and materialized views; `docs/journeys/` holds one journey per role (platform admin, data product owner, data product developer, data analyst or BI user); `docs/reference/` holds per-service and operations reference pages (including data products, AI-DLC, scripts, and the full known limitations); AI-DLC is documented as an adaptation of AWS's AI-DLC workflows v1, most of it from a source that can no longer be identified; `docs/security.md`, `docs/evolution.md` and `docs/future-work.md` cover the security layers, the platform history (phases 1 to 7, with a releases table) and planned work; `docs/future-work.md` is the one list of follow-ups (the pointer to `aidlc-state.md` was removed 2026-12-10). `scripts/verify/docs-links.py` checks every relative link and anchor in `README.md` and `docs/`. `CHANGELOG.md` at the root lists each release newest first (Added, Changed, Fixed, Security, Removed, each line linking its intent summary, then upgrade steps and the companion repositories' part), with an "Unreleased" heading that every intent fills before it closes; the AI-DLC Deploy reference asks for those lines in the pull request description, and `docs/reference/aidlc.md#the-change-log` describes cutting a release. Releases are branches `release-x.y` with tags `vx.y`: 1.0 initial stack (2026-11-13, 9635342), 1.1 observability enablement (2026-12-03, 1508f03), 1.2 semantic models, agents and BI (2026-12-10); branches and tags are created by the user after the merge. Every intent is linked by phase in `docs/evolution.md` and by release in `CHANGELOG.md`; detailed designs and test reports are in the intent archives (intent [Release Change Log](../../archive/20261210-release-changelog/intent-summary.md)).
