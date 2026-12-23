# Components

For everyone: how the platform's parts fit together and which Compose modules run them. Back to the [README](../README.md).

## How the parts fit together

| Concern | Component | In one line |
|---|---|---|
| Identity | **Keycloak** with **LDAP** | One set of groups and one password per person for every app; see [Identity](reference/identity.md) |
| Catalog and permissions | **Apache Polaris** | The Iceberg REST catalog; checks every table access against the product's grants and hands out short-lived storage credentials; see [Polaris](reference/polaris.md) |
| Storage | **RustFS** | S3-compatible buckets, three per product; no workload gets root keys; see [RustFS](reference/rustfs.md) |
| Interactive compute | **JupyterHub** with Spark | Notebooks that read and write as the signed-in user; see [JupyterHub](reference/jupyterhub.md) |
| Scheduled compute | **Airflow** with Spark | DAGs the platform builds from each product repository's workflow files; each run writes as the product's writer; see [Airflow](reference/airflow.md) |
| SQL and BI | **StarRocks** | SQL over the same Iceberg tables, with each user's own permissions, and materialized views that accelerate queries; its audit log is captured into a staging table for the audit data product; see [StarRocks](reference/starrocks.md) |
| Data agent (optional module) | **LibreChat** with two MCP servers | A chat agent that writes SQL from the products' semantic models and runs it in StarRocks as the signed-in person, read only; started on demand; see [LibreChat](reference/librechat.md). A second agent, the **Glossary Steward**, maps product columns to glossary terms in OpenMetadata as the owner, with a rules server (`glossary-mcp`); see [Glossary Steward](reference/glossary-steward.md) Both agents: [LibreChat](reference/librechat.md). |
| BI (optional module) | **Metabase** OSS with a sync service | Dashboards and questions on the products' StarRocks tables; groups, permissions and the semantic models' metrics and field metadata are synced from the product files and Keycloak; started on demand; see [Metabase BI](reference/metabase.md) |
| Catalog (optional module) | **OpenMetadata** with a daily platform DAG | A searchable catalog of the products' StarRocks tables, Metabase dashboards and Airflow DAGs, with the latest lineage; domains, data products, owners and who sees data values follow the product files and Keycloak; started on demand; see [OpenMetadata catalog](reference/openmetadata.md) |
| Platform records | **StarRocks audit loader**, **Polaris** events, **Airflow** audit views, **Spark lineage** | What the platform records about itself (statements, catalog events, runs, lineage), loaded into tables by the audit data product; see [Observability](reference/observability.md) |
| CI | **Jenkins** | One folder per product, building its repository's prod and UAT branches and its pull requests; see [Jenkins](reference/jenkins.md) |
| Change workflow | **AI-DLC** | Every change to the platform is an intent: planned, approved stage by stage, recorded, and closed into the canonical design; see [AI-DLC](reference/aidlc.md) |
| Workload code | the **workload Python environment** and `lakehouse_spark` | The same Python 3.10 packages in Airflow and Jupyter, and the platform's Spark session; see [Workload Python environment](reference/workload-python.md) |

**Access everywhere follows the same Keycloak groups** (the whole security model: [Security](security.md)). A group change reaches Polaris and StarRocks through the scheduled reconciler (every five minutes), and JupyterHub, Airflow and Jenkins at the next sign-in.

## Compose modules

The stack is one Compose project, `lakehouse-local`, split into module files. `scripts/lakehouse.sh` combines them.

| File | Module | Services | Runs |
|---|---|---|---|
| `compose.core.yml` | Core | Keycloak, its database and LDAP, Polaris and its database, schema init, the Polaris audit export init and purge, the scheduled group reconciler, RustFS | always |
| `compose.jupyter.yml` | Jupyter | JupyterHub and per-user Spark servers | unless `JUPYTER_ENABLED=false` |
| `compose.jenkins.yml` | Jenkins | Jenkins | unless `JENKINS_ENABLED=false` |
| `compose.starrocks.yml` | StarRocks | StarRocks FE and BE | unless `STARROCKS_ENABLED=false` |
| `compose.airflow.yml` | Airflow | Airflow and its writer token broker | through `start-airflow`, `airflow-status`, and `stop-airflow` |
| `compose.librechat.yml` | LibreChat data agent | LibreChat, its MongoDB, the semantic-models MCP server and the StarRocks MCP server | through `start-librechat`, `librechat-status`, and `stop-librechat`; needs StarRocks |
| `compose.metabase.yml` | Metabase BI | Metabase, its Postgres and the Metabase sync | through `start-metabase`, `metabase-status`, and `stop-metabase`; needs StarRocks |
| `compose.openmetadata.yml` | OpenMetadata catalog | OpenMetadata, its Postgres, OpenSearch and the schema migration; the sync runs as the platform DAG `platform-openmetadata_sync` | through `start-openmetadata`, `openmetadata-status`, and `stop-openmetadata`; needs StarRocks and Airflow |

- **Opt-outs**: set the flags in `.env`. A disabled module is not started, shown in `status`, or stopped, and its volumes are kept.
- **Core dependency**: every module needs core. When you run Compose yourself, always pass `compose.core.yml` first:

  ```sh
  docker compose -f compose.core.yml -f compose.jenkins.yml logs -f jenkins
  docker compose -f compose.core.yml -f compose.starrocks.yml ps
  ```

  Airflow, LibreChat and Metabase services belong to a Compose profile, so name it too. LibreChat and Metabase also need the StarRocks file:

  ```sh
  docker compose -f compose.core.yml -f compose.airflow.yml --profile airflow ps
  docker compose -f compose.core.yml -f compose.starrocks.yml -f compose.metabase.yml --profile metabase logs -f metabase-sync
  ```

- **Orphan warnings and rebuilds**: a manual command that leaves out some modules makes Compose call the other modules' containers "orphans". **Never** add `--remove-orphans`, because it deletes them. Set `COMPOSE_IGNORE_ORPHANS=true` to hide the warning. If you rebuild images by hand, set `BUILDX_NO_DEFAULT_ATTESTATIONS=1`, as the scripts do, so unchanged images keep their ID and containers are not recreated.
- **Other settings**: ports, memory limits, and the startup timeout (`STARTUP_TIMEOUT_SECONDS`, default 600) are in `.env.example`.

## Data products

Where each product's data lives, the product file, access levels and materialized views: [Data products](reference/data-products.md).
