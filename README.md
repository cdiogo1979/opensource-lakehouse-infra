# Open Source Lakehouse Infrastructure

## Contents

1. [Objective](#objective)
2. [Architecture](#architecture)
3. [Components](#components)
4. [Quick start](#quick-start)
5. [Data products](#data-products): what a data product is
6. [User journeys](#user-journeys)
   - [Platform admin](docs/journeys/platform-admin.md)
   - [Data product owner](docs/journeys/data-product-owner.md)
   - [Data product developer](docs/journeys/data-product-developer.md)
   - [Data analyst or BI user](docs/journeys/data-analyst.md)
7. [Security](#security) ([full page](docs/security.md))
8. [All documentation](#all-documentation)
   - [Components in depth](docs/components.md)
   - Reference: [Data products](docs/reference/data-products.md), [AI-DLC](docs/reference/aidlc.md), [Identity](docs/reference/identity.md), [Polaris](docs/reference/polaris.md), [RustFS](docs/reference/rustfs.md), [JupyterHub](docs/reference/jupyterhub.md), [Airflow](docs/reference/airflow.md), [StarRocks](docs/reference/starrocks.md), [LibreChat](docs/reference/librechat.md), [Glossary Steward](docs/reference/glossary-steward.md), [Jenkins](docs/reference/jenkins.md), [Metabase BI](docs/reference/metabase.md), [OpenMetadata catalog](docs/reference/openmetadata.md), [Workload Python](docs/reference/workload-python.md), [Streaming checkpoints](docs/reference/streaming-checkpoints.md), [Spark lineage](docs/reference/spark-lineage.md), [Observability](docs/reference/observability.md), [Operations](docs/reference/operations.md), [Scripts](docs/reference/scripts.md), [Vulnerability alerts](docs/reference/vulnerability-alerts.md), [Known limitations](docs/reference/limitations.md)
   - [Changelog](CHANGELOG.md) and [Platform evolution](docs/evolution.md)
9. [Known limitations](#known-limitations) ([full list](docs/reference/limitations.md))
10. [Future work](#future-work) ([details](docs/future-work.md))

## Objective

Provide a local, single-machine lakehouse platform on Docker Compose that hosts **[data products](#data-products)** securely: each product gets its own storage, catalog namespaces, permissions, notebooks, scheduled workloads, CI and SQL access, all driven by one YAML file and one set of Keycloak groups. Everything binds to `127.0.0.1` and is meant for local development only.

## Architecture

```mermaid
flowchart TB
    subgraph Access["Who and what connects"]
        Browser["Browser<br/>people"]
        SQLClient["SQL and BI clients<br/>DBeaver, JDBC, ODBC"]
        Git["Data product Git repositories<br/>workflows, notebooks, configs"]
    end

    subgraph Apps["Applications"]
        direction LR
        subgraph JH["JupyterHub"]
            Hub["Hub and user token broker"]
            UserSrv["Per-user server<br/>Lakehouse kernel and Spark"]
        end
        subgraph AF["Airflow"]
            Sched["Scheduler and DAG factory"]
            Broker["Writer token broker"]
            RunCt["Per-run Spark container"]
        end
        SR["StarRocks FE and BE<br/>SQL and materialized views"]
        JK["Jenkins<br/>one folder per product"]
    end

    subgraph Opt["Optional modules"]
        direction LR
        subgraph LCM["LibreChat data agent"]
            LC["LibreChat<br/>two agents, Claude"]
            MCP["MCP servers<br/>semantic models, StarRocks, glossary"]
        end
        subgraph MBM["Metabase BI"]
            MB["Metabase<br/>dashboards, metrics"]
            MBSync["Metabase sync<br/>access and models"]
        end
        subgraph OMM["OpenMetadata catalog"]
            OM["OpenMetadata<br/>catalog, lineage, owners"]
            OMSync["Daily sync DAG<br/>StarRocks, Metabase, Airflow, lineage"]
        end
    end

    subgraph Ident["Identity"]
        KC["Keycloak<br/>realm lakehouse, product groups"]
        LDAP[("LDAP<br/>users and passwords")]
        Rec["Scheduled reconciler<br/>every 5 minutes"]
    end

    subgraph Cat["Catalog"]
        Polaris["Apache Polaris<br/>catalogs lakehouse, lakehouse_uat, lakehouse_dev"]
    end

    subgraph Store["Storage"]
        RustFS[("RustFS<br/>three buckets per product<br/>tables and checkpoints")]
    end

    Config[["Platform configuration<br/>data-products/*.yaml and bootstrap scripts"]]
    AIDLC[["AI-DLC change workflow<br/>intents, approvals, knowledge, archive"]]

    Browser --> Hub
    Browser --> Sched
    Browser --> JK
    SQLClient --> SR
    Git -->|"bundles main, uat"| Sched
    Git -->|"CI and pull requests"| JK
    Git -->|"semantic models, uat and prod"| MCP
    Git -->|"semantic models, uat and prod"| MBSync
    Browser --> LC
    Browser --> MB
    LC --> MCP
    MCP -->|"SQL as the person, read only"| SR
    MB -->|"SQL as the product's BI user"| SR
    MBSync -->|"groups, permissions, metadata, metrics"| MB
    LC -.->|"single sign-on"| KC
    MB -->|"sign-in"| LDAP
    MBSync -->|"reads groups"| KC
    Browser --> OM
    OMSync -->|"tables, profiles, lineage"| SR
    OMSync -->|"dashboards"| MB
    OMSync -->|"DAGs and runs"| Sched
    OMSync -->|"reads groups"| KC
    OMSync -->|"catalog, access"| OM
    OM -.->|"single sign-on"| KC
    Hub --> UserSrv
    Sched --> RunCt
    Broker -->|"writer token"| RunCt
    Hub -.->|"user token"| UserSrv
    KC --- LDAP
    SR -->|"password check"| LDAP
    Apps -.->|"single sign-on"| KC
    Rec -->|"principals and roles"| Polaris
    Rec -->|"users and roles"| SR
    Rec -->|"reads groups"| KC
    UserSrv -->|"tables as the user"| Polaris
    RunCt -->|"tables as the product writer"| Polaris
    SR -->|"tables as srv-starrocks"| Polaris
    Polaris -->|"short-lived table credentials"| RustFS
    UserSrv -->|"data and dev checkpoints"| RustFS
    RunCt -->|"data and checkpoints"| RustFS
    SR -->|"data"| RustFS
    Config -->|"groups, buckets, grants, roles, folders, bundles"| Ident
    Config --> Polaris
    Config --> RustFS
    Config --> SR
    Config --> JK
    AIDLC -->|"changes the platform code and configuration"| Config
    Config --> Sched
```

Text alternative, by layer:
- **Access**: people use JupyterHub, Airflow and Jenkins in the browser, and the optional LibreChat, Metabase and OpenMetadata; SQL and BI clients connect to StarRocks; each data product's Git repository feeds Airflow (its `main` and `uat` bundles) and Jenkins (CI and pull requests).
- **Applications**: JupyterHub starts a server per user, whose Spark session uses the user's own token from the Hub's broker. Airflow's scheduler builds each product's DAGs with the platform DAG factory and starts one Spark container per run, which gets the product writer's token from the writer token broker. StarRocks serves SQL and materialized views. Jenkins has one folder per product.
- **Optional modules**, started on demand:
  - **LibreChat data agent**: an agent that writes SQL from the products' semantic models (read by its MCP server from each repository's uat and prod branches) and runs it in StarRocks, read only, as the signed-in person; and the Glossary Steward, which keeps each domain's glossary in OpenMetadata and maps columns to terms, as the owner and only with their approval. People sign in through Keycloak. Both agents: [LibreChat](docs/reference/librechat.md).
  - **Metabase BI**: Metabase queries StarRocks as each product's read-only BI user, and people sign in with their LDAP password. Its sync keeps groups and permissions in line with the product files and Keycloak groups, and turns the semantic models into metadata and metric cards.
  - **OpenMetadata catalog**: a searchable catalog of the products' StarRocks tables, Metabase dashboards and Airflow DAGs, with the latest table and column lineage from Spark. A daily platform DAG fills it and keeps domains, data products, owners and who sees data values in line with the product files and Keycloak groups; creating or removing a product updates the catalog right away when it runs. People sign in through Keycloak.
- **Identity**: every application signs in through Keycloak, whose users and passwords live in LDAP (StarRocks and Metabase check passwords there directly). A scheduled reconciler reads the Keycloak groups every five minutes and keeps Polaris principals and StarRocks users and roles in line.
- **Catalog**: Apache Polaris holds the three shared Iceberg catalogs and checks every table access: as the user (Jupyter), as the product's writer (Airflow) or as `srv-starrocks` (StarRocks, which applies each user's own roles). It hands out short-lived, table-scoped storage credentials.
- **Storage**: RustFS holds three buckets per product with the tables and, under `checkpoints/`, the streaming checkpoints (reached with per-bucket checkpoint keys).
- **Platform configuration**: the data product files and bootstrap scripts create and keep in line the Keycloak groups, buckets and policies, Polaris catalogs and grants, StarRocks roles, Jenkins folders and Airflow bundles.
- **Change workflow**: AI-DLC plans, approves and records every change to the platform's code and configuration, and keeps the canonical design current.

Each journey page has its own diagram of how that role moves through the platform.

## Components

| Component | What it does | URL | Compose module |
|---|---|---|---|
| Keycloak 26.8 | Groups and single sign-on (realm `lakehouse`); keeps users in the LDAP directory | <http://127.0.0.1:8080> | core |
| OpenLDAP 2.6 | The users and passwords, shared by Keycloak and StarRocks (LDAPS only, internal) | none (not published) | core |
| Apache Polaris 1.8 | Iceberg REST catalog; enforces data permissions and issues short-lived storage credentials | <http://127.0.0.1:8181> | core |
| RustFS 1.0.4 | S3-compatible object storage, with a web console | S3 <http://127.0.0.1:9000>, console <http://127.0.0.1:9001/rustfs/console/> | core |
| JupyterHub 6.1 | Notebooks with Spark, signed in as yourself | <http://jupyterhub.localhost:8000> | jupyter |
| Airflow 3.3 | Scheduled Spark workloads from Git DAG bundles | <http://127.0.0.1:8085> | airflow (optional) |
| StarRocks 4.1.7 | Interactive SQL over the Iceberg tables, with materialized views for acceleration | `127.0.0.1:9030` (MySQL protocol) | starrocks |
| Jenkins 2.580 | CI for each data product's repository, one folder per product | <http://127.0.0.1:8090> | jenkins |
| LibreChat 0.8.9 | Data agent: answers questions with SQL written from the products' semantic models, run in StarRocks as you (read only) | <http://127.0.0.1:3080> | librechat (optional, `start-librechat`) |
| Metabase 0.65 | Dashboards and questions on the products' StarRocks tables, with the semantic models' metrics and field descriptions; access from the product files | <http://127.0.0.1:3000> | metabase (optional, `start-metabase`) |
| OpenMetadata 2.1 | Catalog of the products' tables, dashboards and DAGs, with the latest lineage, owners and domains; access from the product files | <http://localhost:8585> | openmetadata (optional, `start-openmetadata`) |
| AI-DLC | The change workflow, adapted from AWS's AI-DLC workflows v1: every platform change is a planned, approved and recorded intent, and the canonical design stays current | none (in the repository: `.claude/skills/aidlc-workflows`, `aidlc-docs/`) | — |

How they fit together: [Components](docs/components.md).

## Quick start

Requirements: an arm64 machine (Apple silicon; see [Known limitations](#known-limitations)), Docker with Compose V2, Python 3, and OpenSSL. StarRocks needs about 7 GiB of memory (FE 3 GiB, BE 4 GiB); turn it off if your machine is small (see [Compose modules](docs/components.md#compose-modules)).

```sh
cp .env.example .env                    # first time only
./scripts/lakehouse.sh start            # 1. start core and the enabled modules
./scripts/bootstrap-default-product.sh  # 2. create realm, users, and every data product
./scripts/lakehouse.sh start-airflow    # optional: Airflow
./scripts/lakehouse.sh start-librechat  # optional: the LibreChat data agent (needs an Anthropic API key)
./scripts/lakehouse.sh start-metabase   # optional: Metabase BI
./scripts/lakehouse.sh start-openmetadata  # optional: OpenMetadata catalog (needs StarRocks and Airflow)
```

Then sign in as one of the [bootstrap users](docs/reference/identity.md#bootstrap-users) with the password `ChangeM3!`. Details of both steps: [Platform admin journey](docs/journeys/platform-admin.md#1-start-the-platform).

## Data products

A **data product** is the unit the platform is built around: a set of data that **one team owns and delivers for others to use**, together with everything needed to build, run, secure and serve it. On this platform a data product is:

| Part | What it is | For `default` |
|---|---|---|
| **A definition** | One YAML file in `data-products/` that declares everything below; every component reads it, so it is the single place to look at or change the product | `data-products/default.yaml` |
| **Data, in three environments** | Iceberg tables in its own namespace in each shared catalog, stored in its own bucket: production, UAT and dev | `default_lh`, `default_lhuat`, `default_lhdev`; `bucket-default`, `-uat`, `-dev` |
| **People, in four roles** | Keycloak groups: **owners** (accountable; manage everything), **developers** (build in dev, read UAT and prod), **analysts** (consume production), and a **writer** service user (the identity its scheduled runs write as) | `role-default-owner`, `-developer`, `-analyst`, `-writer` |
| **Code** | An optional Git repository with its workflows, notebooks and configs; changes reach UAT and production through its `uat` and `main` branches | `opensource-lakehouse-sample-dp` |
| **Services** | Everything the platform provisions for it: Polaris grants, StarRocks roles and materialized-view databases, RustFS policies and checkpoint keys, a Jenkins folder with CI and pull-request pipelines, and Airflow bundles with its own writer | created by `create-data-product.sh` |

What makes it a *product*:
- **Owned**: one team is accountable for it, and its owners decide who gets which access.
- **Isolated**: its roles reach only its own namespaces, buckets and databases; other products can't see its tables.
- **Consumable**: analysts and BI tools query its production tables with SQL, accelerated by materialized views.
- **Promoted, not edited in place**: work happens in dev, is checked in UAT, and reaches production through reviewed branches.
- **Declared**: creating, changing or removing it is one file and one command for the platform admin, and the same rules apply to every product.

The platform starts with one product, `default`, and can host any number side by side ([create one](docs/journeys/platform-admin.md#3-create-change-or-remove-a-data-product), [file format](docs/reference/data-products.md#data-product-file)).

## User journeys

| You are | You want to | Read |
|---|---|---|
| **Platform admin** (`platform-admin`) | run the platform, create data products and users, operate and recover | [Platform admin journey](docs/journeys/platform-admin.md) |
| **Data product owner** (`role-<product>-owner`) | decide who gets which access, own the product's repository, promote changes to production | [Data product owner journey](docs/journeys/data-product-owner.md) |
| **Data product developer** (`role-<product>-developer`) | build notebooks and workflows, run them in Jupyter and Airflow, author materialized views | [Data product developer journey](docs/journeys/data-product-developer.md) |
| **Data analyst or BI user** (`role-<product>-analyst`) | query the product's tables with SQL, from DBeaver or a BI tool | [Data analyst journey](docs/journeys/data-analyst.md) |

## Security

The platform is secured end to end:
- **one identity per person**: Keycloak single sign-on for every app, with passwords in LDAP over LDAPS;
- **least privilege everywhere**: per product and environment, derived from the product groups, with hand-made grants revoked;
- **no storage keys in workloads**: Polaris issues short-lived, table-scoped credentials;
- **isolated runs**: run-scoped writer tokens, with product code never running in the scheduler;
- **credentials kept out of code and logs**, and **TLS** wherever passwords or tokens travel.

It's meant for one machine: see [Security](docs/security.md) for every layer, the checks that prove it, and its limits.

## All documentation

- **Overview**: [Components](docs/components.md) (how the parts fit together, Compose modules).
- **Journeys**: [Platform admin](docs/journeys/platform-admin.md), [Data product owner](docs/journeys/data-product-owner.md), [Data product developer](docs/journeys/data-product-developer.md), [Data analyst](docs/journeys/data-analyst.md).
- **Reference**:
  - [Data products: data layout, product file, access levels, materialized views](docs/reference/data-products.md)
  - [Identity: Keycloak, LDAP, users and groups](docs/reference/identity.md)
  - [Polaris](docs/reference/polaris.md), [RustFS](docs/reference/rustfs.md)
  - [JupyterHub](docs/reference/jupyterhub.md), [Airflow and the DAG factory](docs/reference/airflow.md), [StarRocks](docs/reference/starrocks.md), [Jenkins](docs/reference/jenkins.md)
  - [LibreChat: the agent host (agents, MCP servers and tools, sign-in, changing an agent)](docs/reference/librechat.md)
    - [Lakehouse Data Agent: questions answered from the semantic models, queried as you](docs/reference/data-agent.md)
    - [Glossary Steward: glossary terms and column mapping in OpenMetadata, as you](docs/reference/glossary-steward.md)
  - [Metabase BI: dashboards on the products' tables, metrics from the semantic models](docs/reference/metabase.md)
  - [OpenMetadata catalog: tables, dashboards, DAGs and the latest lineage](docs/reference/openmetadata.md)
  - [Workload Python environment](docs/reference/workload-python.md), [Streaming checkpoints](docs/reference/streaming-checkpoints.md), [Spark lineage](docs/reference/spark-lineage.md)
  - [AI-DLC: the change workflow](docs/reference/aidlc.md)
  - [Observability: what the platform records about itself, status lines, investigation](docs/reference/observability.md)
  - [Operations](docs/reference/operations.md), [Scripts](docs/reference/scripts.md), [Vulnerability alerts](docs/reference/vulnerability-alerts.md), [Known limitations](docs/reference/limitations.md)
- **Security**: [Security](docs/security.md) (identity, authorization, data access, workload isolation, transport, secrets, supply chain, verification, limits).
- **History and plans**: [Changelog](CHANGELOG.md) (what each release changed, with upgrade steps), [Platform evolution](docs/evolution.md) (the AI-DLC method and how the platform got here) and [Future work](docs/future-work.md).
- **Design knowledge** (canonical, kept by AI-DLC): `aidlc-docs/knowledge/opensource-lakehouse-infra/`.

## Known limitations

The most important ones; all of them, with workarounds, are in [Known limitations](docs/reference/limitations.md).

- **Local only**: browser logins use plain HTTP and the default password `ChangeM3!` is published. Do not expose this stack beyond your machine.
- **Pinned to arm64 (Apple silicon)**: the workload Python environment accepts only aarch64 wheels; the images and the Java path are architecture-neutral. Running on x86_64 needs the wheel tags changed and the lock regenerated ([details](docs/reference/limitations.md)).
- **Memory on one machine**: all of an Airflow run's tasks share one Spark container (no per-workflow parallelism limit; order heavy tasks with `runs_after`), and a Jupyter server has 2 GiB (one Spark notebook at a time).
- **Credential lifetimes**: an Airflow run renews its tokens for up to 24 hours, a Jupyter session follows its Keycloak sign-in (at most 10 hours), and a single Iceberg write should finish within about 50 minutes.
- **Airflow**: roles are platform-wide, not per product; task arguments are fixed in the workflow file; adding or removing a product with a `repo` block restarts Airflow.
- **StarRocks**: no Iceberg table drops through it; after a restart, password logins recover within five minutes; a materialized view stops refreshing if its author leaves every product group.
- **Repositories and packages**: product repositories must be public; a product's extra packages come from public PyPI on every run and need aarch64 wheels.
- **Jenkins**: no webhooks (scans every 5 and 30 minutes), and pull request discovery is github.com only and unauthenticated.
- **LibreChat data agent**: questions, models, SQL and the rows it reads go to the Anthropic API; open it at `127.0.0.1`, not `localhost`; it needs StarRocks and about 1.75 GiB. Its Glossary Steward needs OpenMetadata and writes only what the owner approves.
- **Metabase BI**: it queries StarRocks as one service user per product and environment, not as you (each query is tagged with the Metabase user); Metabase's own password sign-in stays on; it needs StarRocks and about 2.2 GiB.
- **OpenMetadata catalog**: it is refreshed once a day (or on demand), so it lags the platform; lineage shows only each table's latest write; it needs StarRocks, Airflow, about 2.8 GiB at rest plus 1.5 GiB while syncing, and an 8 GB image download.
- **RustFS console**: the bucket-list page keeps reloading for Keycloak users (upstream bug); open a bucket directly.

## Future work

Proposals under consideration, each a future AI-DLC intent ([details](docs/future-work.md)):
- **Governance on OpenMetadata**: the catalog module exists; next are a glossary and ontology per product, data quality tests and their results, classifications such as personal data, and OpenMetadata's MCP server for the data agent.
- **Observability**: today the platform records every StarRocks statement, Polaris catalog call and Iceberg scan or commit, Airflow run and user action, and the lineage of every Spark session, and the audit data product turns them into tables ([Observability](docs/reference/observability.md)). Proposed next: metrics (Prometheus), dashboards and alerts (Grafana), central logs (Loki or OpenSearch), and traces (OpenTelemetry) across the services and Spark runs.
- **Running on Kubernetes**: autoscaling Spark executors per job, Airflow tasks and Jupyter servers as pods, replicas for the stateless services and StarRocks compute, and managed secrets and TLS.
- **Platform improvements already identified** (the one list of follow-ups): a per-workflow parallelism limit, more Jupyter memory, long-write credential refresh, a least-privilege reconciler identity, restarting JupyterHub when the product model changes, Metabase Models, a non-root Spark image, a RustFS console fix, and smaller code fixes found by reviews.
