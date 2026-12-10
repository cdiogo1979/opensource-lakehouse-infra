# Platform evolution

For anyone who wants to know why the platform looks the way it does. The big picture only; what each release changed is in the [Changelog](../CHANGELOG.md), and every change has a full record in `aidlc-docs/archive/`. Back to the [README](../README.md).

## The method: AI-DLC

The platform has been built with the **AI-DLC** (AI-Driven Development Life Cycle) workflow (`.claude/skills/aidlc-workflows`), an adaptation of AWS's AI-DLC workflows, version 1 ([awslabs/aidlc-workflows](https://github.com/awslabs/aidlc-workflows)), with an AI assistant doing the work and a person approving each step.

- **Intents**: every change is an *intent*, such as "add streaming checkpoints". An intent goes through stages: inception (workspace detection, reverse engineering, requirements, workflow planning, design), construction (functional design, code generation, build and test), and a deploy handoff. Stages that add nothing are skipped.
- **Approvals**: each stage ends with a review; nothing moves on without an explicit approval. Questions are asked as multiple choice, with a recommended option.
- **Probes**: when a design depends on behavior nobody has verified (a token flow, a storage permission), a short, reversible experiment settles it before anything is built.
- **Records**: `aidlc-docs/current/` holds the open intent's documents, its state (`aidlc-state.md`) and its audit (`audit.md`, every input and decision with a timestamp).
- **Knowledge**: when an intent closes, what is now true is written into the canonical design in `aidlc-docs/knowledge/` (one application design, one functional design per component), and the full intent is archived in `aidlc-docs/archive/<intent-id>/` with a short summary. `scripts/aidlc_intent.py compact` does the closing.

The same method runs in the data product repository (`opensource-lakehouse-sample-dp`). How to use it today: [AI-DLC: the change workflow](reference/aidlc.md).

## Releases

| Release | Phases | Branch and tag |
|---|---|---|
| [1.0: Initial stack](../CHANGELOG.md#10-initial-stack-2026-11-13) | 1 to 5 (2026-10-23 to 11-13) | `release-1.0`, `v1.0` |
| [1.1: Observability enablement](../CHANGELOG.md#11-observability-enablement-2026-12-03) | 6 (2026-11-25 to 12-03) | `release-1.1`, `v1.1` |
| [1.2: Semantic models, agents and BI](../CHANGELOG.md#12-semantic-models-agents-and-bi-2026-12-10) | 7 (2026-12-03 to 12-10) | `release-1.2`, `v1.2` |

## Phase 1 — First stack: Hive, Kerberos, Dremio (2026-10-23 to 10-27)

The starting point was a Nessie-based lakehouse. The first intents tried a classic enterprise stack, which taught what the platform needed but proved heavy to run locally.

| Intent | Outcome |
|---|---|
| [Hive, Dremio and Kerberos](../aidlc-docs/archive/20261023-hive-dremio-kerberos/intent-summary.md) | Hive Metastore replaced Nessie, with Kerberos identities and Dremio on top |
| [StarRocks OSS](../aidlc-docs/archive/20261024-integrate-starrocks-oss/intent-summary.md) | StarRocks as the analytical SQL engine over Hive and Iceberg |
| [Dremio removed](../aidlc-docs/archive/20261024-remove-dremio-cleanup/intent-summary.md) | One SQL engine fewer; the Hive, RustFS, Spark and Jupyter core kept |
| [Airflow, Jenkins and Spark](../aidlc-docs/archive/20261026-integrate-airflow-jenkins-spark/intent-summary.md) | Airflow 3 Git DAG bundles with ephemeral Spark containers, and Jenkins validation |
| [Central identity with FreeIPA](../aidlc-docs/archive/20261027-central-identity-environment-roles/intent-summary.md) | Environment-scoped roles for storage and Spark through FreeIPA |

## Phase 2 — The v2 rebuild: Keycloak, Polaris, RustFS (2026-10-28 to 10-31)

Kerberos and FreeIPA were replaced by OIDC tokens, and Hive by a REST catalog that checks permissions and hands out short-lived storage credentials. This is the architecture the platform still has.

| Intent | Outcome |
|---|---|
| [Keycloak, Polaris and the catalog bootstrap](../aidlc-docs/archive/20261028-keycloak-polaris-catalog-bootstrap/intent-summary.md) | Keycloak, Apache Polaris, RustFS and Spark replace FreeIPA and Hive, with a platform-admin journey |
| [Catalog and path layout](../aidlc-docs/archive/20261028-polaris-database-path-layout/intent-summary.md) | The catalogs `lakehouse`, `lakehouse_uat`, `lakehouse_dev` and `<bucket>/<catalog>/<database>/<table>` paths |
| [JupyterHub with user tokens](../aidlc-docs/archive/20261028-jupyterhub-polaris-developer-token/intent-summary.md) | Notebooks read and write as the signed-in user through Polaris |
| [Airflow writer tokens](../aidlc-docs/archive/20261029-airflow-polaris-writer/intent-summary.md) | A private token broker: runs write as a service identity without seeing its credentials |
| [RustFS console sign-in](../aidlc-docs/archive/20261030-rustfs-keycloak-oidc/intent-summary.md) | Console access by Keycloak group |
| [Airflow sign-in](../aidlc-docs/archive/20261029-airflow-keycloak-sso/intent-summary.md) and [Jenkins with Keycloak](../aidlc-docs/archive/20261031-jenkins-keycloak-sso/intent-summary.md) | Browser sign-in through Keycloak for Airflow, and Jenkins brought into the stack with group-based permissions |
| [Environment reset and bootstrap users](../aidlc-docs/archive/20261031-environment-reset-bootstrap-users/intent-summary.md) | A tested reset and the two-step start with five default users |

## Phase 3 — A multi-product platform (2026-11-09 to 11-10)

The platform went from one hard-wired product to any number of **data products**, each defined by one YAML file, and moved DAG building out of product repositories.

| Intent | Outcome |
|---|---|
| [Modular Compose](../aidlc-docs/archive/20261109-cleanup-modular-compose/intent-summary.md) | Core plus optional jupyter, jenkins, airflow and starrocks modules |
| [Data product and user scripts](../aidlc-docs/archive/20261109-data-product-and-user-scripts/intent-summary.md) | Create, change and remove products from their files; create users |
| [Per-product Airflow bundles](../aidlc-docs/archive/20261109-data-product-airflow-bundles/intent-summary.md) | Each product names its repository and gets `<name>-main` and `<name>-uat` bundles and its own writer |
| [StarRocks on Polaris](../aidlc-docs/archive/20261109-starrocks-integration/intent-summary.md) and [LDAP logins](../aidlc-docs/archive/20261109-starrocks-ldap-login/intent-summary.md) | StarRocks catalogs on Polaris with product-aligned roles; one LDAP password for every app and StarRocks |
| [Per-product Jenkins pipelines](../aidlc-docs/archive/20261110-data-product-jenkins-pipelines/intent-summary.md) | A folder per product with CI and pull-request pipelines |
| [Platform DAG factory](../aidlc-docs/archive/20261110-platform-dag-factory/intent-summary.md), [Spark session helper](../aidlc-docs/archive/20261110-platform-spark-session-helper/intent-summary.md) and [shared workload environment](../aidlc-docs/archive/20261110-shared-workload-requirements/intent-summary.md) | Repositories hold only workflow JSON, notebooks and configs; the platform builds the DAGs, owns the Spark session, and pins one Python 3.10 environment for Airflow and Jupyter |
| [Repository rename](../aidlc-docs/archive/20261110-repository-rename/intent-summary.md) | The workload repository became `opensource-lakehouse-sample-dp`, and this one `opensource-lakehouse-infra` |

## Phase 4 — Workload capabilities and hardening (2026-11-11)

The first real medallion workload (TPC-H bronze and silver, in the sample data product repository) drove the platform's next capabilities and exposed operational gaps.

| Intent | Outcome |
|---|---|
| [Workflow subprojects](../aidlc-docs/archive/20261111-workflow-subprojects/intent-summary.md) | Workflows grouped by subproject, notebooks in medallion layer folders |
| [Streaming checkpoints](../aidlc-docs/archive/20261111-spark-s3-checkpoints/intent-summary.md) | Durable Structured Streaming checkpoints in each product's bucket (`s3ckpt://`, per-bucket keys) |
| [StarRocks metadata access](../aidlc-docs/archive/20261111-starrocks-metadata-access/intent-summary.md) | SQL clients such as DBeaver can list tables, with no access beyond each role |
| [Reconciler recovery](../aidlc-docs/archive/20261111-reconciler-starrocks-recovery/intent-summary.md) | The scheduled sync runs current code, restores StarRocks logins after a restart, and reports its health |
| [Task parameters](../aidlc-docs/archive/20261111-airflow-task-params/intent-summary.md) | Values chosen when a DAG is triggered reach the tasks as arguments |
| [Materialized view promotion](../aidlc-docs/archive/20261111-mv-promotion/intent-summary.md) | Views developed in dev reach UAT and prod through branches, CI and Airflow |
| [Documentation restructure](../aidlc-docs/archive/20261111-documentation-restructure/intent-summary.md) and [data products reference](../aidlc-docs/archive/20261111-data-products-reference/intent-summary.md) | One journey per role, the data product definition, security, evolution, limitations and future work |

## Phase 5 — Hardening and supply chain (2026-11-12 to 11-13, release 1.0)

With the workload running, the images and their dependencies became the risk: what is in them, whether a fix exists, and whether anyone hears about it. These intents complete [release 1.0](../CHANGELOG.md#10-initial-stack-2026-11-13).

| Intent | Outcome |
|---|---|
| [Infra vulnerability coverage](../aidlc-docs/archive/20261112-infra-vulnerability-coverage/intent-summary.md) and [archived manifests](../aidlc-docs/archive/20261112-archive-manifests/intent-summary.md) | A weekly Trivy scan of every image, Dependabot on the workload lock, and no alerts from archived files |
| [Spark image hardening](../aidlc-docs/archive/20261112-spark-image-hardening/intent-summary.md) and [Spark base image](../aidlc-docs/archive/20261112-spark-base-image/intent-summary.md) | Built images scanned as built; the Spark runtime on the official Apache Spark image, without compilers or unused jars |
| [Built image OS upgrades](../aidlc-docs/archive/20261112-built-image-os-upgrades/intent-summary.md), [Jupyter vulnerabilities](../aidlc-docs/archive/20261112-jupyter-vulnerabilities/intent-summary.md) and [Airflow Python packages](../aidlc-docs/archive/20261113-airflow-python-packages/intent-summary.md) | OS packages upgraded at build, the Jupyter findings closed, and Airflow on the slim image with only the providers it uses |
| [Fixable findings only](../aidlc-docs/archive/20261112-scan-fixable-only/intent-summary.md), [alert locations](../aidlc-docs/archive/20261112-scan-alert-locations/intent-summary.md) and [stale targets](../aidlc-docs/archive/20261112-scan-stale-targets/intent-summary.md) | Code scanning shows only what can be fixed, at the line that pins it, and closes alerts of retired images |
| [Stop and start the reconciler](../aidlc-docs/archive/20261112-stop-reconciler/intent-summary.md) | The scheduled reconciler starts and stops with the platform |

## Phase 6 — Observability (2026-11-25 to 12-03, release 1.1)

To answer "who did what, and what did it touch", the platform started recording its own activity, and a new audit data product (`opensource-lakehouse-audit-dp`) loads it into tables. Running those hourly loads exposed what host sleep and leftover containers do to Airflow. This is [release 1.1](../CHANGELOG.md#11-observability-enablement-2026-12-03).

| Intent | Outcome |
|---|---|
| [StarRocks audit capture](../aidlc-docs/archive/20261125-starrocks-audit-capture/intent-summary.md) | Every statement in a 7-day staging table, and `lakehouse_starrocks.connect()` for workload code |
| [Polaris audit capture](../aidlc-docs/archive/20261126-polaris-audit-capture/intent-summary.md) | Catalog events and Iceberg reports kept 30 days, read over TLS through the `polaris_audit` catalog |
| [Airflow audit exposure](../aidlc-docs/archive/20261130-airflow-audit-exposure/intent-summary.md) | Read-only views over runs, tries and the audit log, through the `airflow_audit` catalog |
| [Airflow run hygiene](../aidlc-docs/archive/20261130-airflow-run-hygiene/intent-summary.md) | Task logs kept across recreation, no leftover Spark containers, and a status line for storage credential refusals |
| [APK version pins](../aidlc-docs/archive/20261130-apk-version-pins/intent-summary.md) | Alpine packages pinned to a version series, so the scan keeps building when Alpine publishes a fix |
| [Spark OpenLineage capture](../aidlc-docs/archive/20261202-spark-openlineage-capture/intent-summary.md) | Table and column lineage of every Spark session in a platform bucket, with no extra service |
| [Observability docs](../aidlc-docs/archive/20261203-observability-docs/intent-summary.md) | One reference for every signal, how they join, and how to investigate |

## Phase 7 — Semantic models, agent and BI (2026-12-03 to 12-10, release 1.2)

The products' repositories gained semantic models (Apache Ossie files describing tables, joins and metrics), and the platform put them to use in two optional modules: a chat agent and Metabase. Both query StarRocks without widening anyone's access. The same weeks fixed what long-running Airflow loads still hit. This is [release 1.2](../CHANGELOG.md#12-semantic-models-agents-and-bi-2026-12-10).

| Intent | Outcome |
|---|---|
| [DAG one active run](../aidlc-docs/archive/20261203-dag-one-active-run/intent-summary.md) | Two runs of a workflow never share a streaming checkpoint |
| [StarRocks FE memory](../aidlc-docs/archive/20261203-starrocks-fe-memory/intent-summary.md) | A 3 GiB FE limit that fits its real footprint |
| [Broker run reconcile](../aidlc-docs/archive/20261205-broker-run-reconcile/intent-summary.md) and [DAG processor callback stats](../aidlc-docs/archive/20261206-dag-processor-callback-stats/intent-summary.md) | Airflow recovers on its own after the host sleeps |
| [LibreChat semantic agent](../aidlc-docs/archive/20261208-librechat-semantic-agent/intent-summary.md) | A chat agent that writes SQL from the semantic models and runs it as the person asking |
| [Metabase BI](../aidlc-docs/archive/20261209-metabase-bi/intent-summary.md) | Dashboards on the products' tables, with the models' metrics, access from the product files |
| [Release change log](../aidlc-docs/archive/20261210-release-changelog/intent-summary.md) | Release branches and tags, the [change log](../CHANGELOG.md), and the documentation reviewed against the code |

## What's next

See [Future work](future-work.md): governance with OpenMetadata, an observability stack, Kubernetes, and the follow-ups still open. What each release changed: [Changelog](../CHANGELOG.md).
