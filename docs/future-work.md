# Future work

For everyone: components and improvements under consideration. These are **proposals, not decisions**; each would become its own AI-DLC intent with requirements, probes and approvals ([Platform evolution](evolution.md)). Back to the [README](../README.md).

## New components

### Governance on OpenMetadata

What exists today ([OpenMetadata catalog](reference/openmetadata.md)): an optional module with a catalog of the products' StarRocks tables, Metabase dashboards and Airflow DAGs, profiles and sample rows, the latest table and column lineage from Spark, and domains with their data products and one glossary each, teams, owners and value access from the product files and Keycloak groups, and the live StarRocks access grants on each product schema and table. What it would add next:

| What it would add | How it would fit |
|---|---|
| The glossary as code (the [Glossary Steward](reference/glossary-steward.md) keeps it in OpenMetadata today) | Terms, relations and column mappings exported to each product repository, versioned like the semantic models; OpenMetadata 2.1 exposes the glossary as an RDF knowledge graph |
| The semantic models' metrics and descriptions on the catalog's tables and columns | Read from the semantic models server, as Metabase does |
| Data quality tests and their results next to each table | Tests per product, alongside its workflows, run by the platform DAG |
| Classifications such as personal data | Auto-classification is off today (it reads data values); turn it on per product once value access is settled |
| The Iceberg tables as Polaris sees them, including dev | A Polaris (Iceberg REST) ingestion, once the catalog can read it without a root credential |
| The LibreChat data agent in the catalog (**next intent**, agreed 2026-12-18): its two MCP servers with their tools, resources and prompts, and the agent as an AI application with its model | An `mcp` sync task with OpenMetadata's MCP connector (streamable HTTP; skipped when LibreChat isn't running; needs a network path to the MCP servers and `tools/list` without a person on the StarRocks server), and a push of `aiApplication` and `llmModel` entities from `librechat.yaml`, in the platform domain. Agent and MCP runs stay out: they would hold people's questions and SQL |
| OpenMetadata's MCP server for the LibreChat data agent | So the agent can search the catalog, glossary and lineage; it needs a per-person token, like the StarRocks one |
| Lineage history, not only the latest write | Today an edge shows only each table's latest write |

### Observability

What exists today ([Observability](reference/observability.md)): the platform records every StarRocks statement, Polaris catalog call and Iceberg scan or commit, Airflow run, try and user action, and the table and column lineage of every Spark session, and the audit data product loads them into queryable tables; each service has its own logs and health checks, Airflow keeps task logs 30 days, and `./scripts/lakehouse.sh status` and `airflow-status` show health and capture status. What is missing is time-series metrics, dashboards, alerts, searchable logs across containers, and traces. A shared observability stack would add:

| What it would add | Candidate |
|---|---|
| Metrics: service health, Spark and Airflow run durations, broker renewals, StarRocks queries, storage use | Prometheus (the Airflow token broker already exposes Prometheus metrics) |
| Dashboards and alerts, for example a failed reconciler cycle, an unhealthy RustFS, or a run near its memory limit | Grafana |
| Central, searchable logs from every container and Spark run, with the same redaction as today | Loki (or OpenSearch) |
| Traces across Airflow, Spark, Polaris and RustFS | OpenTelemetry |

Questions to settle first: the memory budget next to Spark and StarRocks, and keeping secrets out of collected logs and metrics.

#### Proposal (2026-11-13)

Grafana, Prometheus and Loki, with Grafana Alloy as the single collector, as an optional Compose module (`compose.observability.yml`, enabled like the Jupyter and Jenkins modules). An outline, not yet prototyped.

- **Sources**: most components already expose Prometheus metrics or have a standard exporter, to be enabled rather than built: Keycloak and Polaris (Quarkus metrics), StarRocks FE and BE, JupyterHub, Jenkins (Prometheus plugin), Airflow (StatsD or OpenTelemetry metrics), Postgres (`postgres_exporter`), containers (cAdvisor), the host (`node_exporter`), and the Airflow token broker (already exposed).
- **Collector**: Alloy scrapes the metrics and ships container logs; it also speaks OpenTelemetry, so traces can be added without another agent, and it can send everything to a managed service unchanged if the platform moves to a cloud provider.
- **Sign-in and secrets**: Grafana signs in through Keycloak like the other apps, with `role-platform-admin` as Grafana admin; collected logs keep today's redaction rules.

Phases:

| Phase | What it gives |
|---|---|
| 1. Health and resources | Every service's health, CPU and memory per container, volume and RustFS disk use, Spark containers near their memory limit (the cause of exit 137 in [Known limitations](reference/limitations.md)) |
| 2. Logs and security alerts | Searchable logs from every container and DAG run; alerts on Keycloak login failures and admin events and on failed reconciler cycles (the "no detection" row of [Security](security.md#risk-on-a-cloud-provider)) |
| 3. Pipeline metrics | Airflow run durations and failures per product, broker token renewals, StarRocks query times and materialized-view refresh failures |
| 4. Traces, if needed | OpenTelemetry across Airflow, Spark and Polaris; the most effort for the least day-to-day value here |

Phases 1 and 2 together are a medium intent.

Costs and caveats:
- **Memory**: roughly 1 to 1.5 GB for the module with about 15 days of local retention, which is why it stays optional.
- **Docker access for logs**: collecting container logs needs read access to Docker; use a read-only socket proxy or Docker's Loki logging driver rather than the socket itself.
- **Licenses**: Grafana and Loki are AGPLv3, Prometheus is Apache 2.0; fine to run, worth knowing if the platform is redistributed.

Alternatives considered: SigNoz or OpenObserve (one OpenTelemetry-native UI; OpenObserve is light, but there are far fewer ready dashboards for these components); OpenSearch or Elastic (strong log search, too heavy for one machine); Netdata (instant host and container dashboards, weak for platform-specific metrics and alerts).

### Running on Kubernetes

Today the platform is one Docker Compose project on one machine, so every component shares its CPU and memory, and Spark runs in one container per Airflow run or Jupyter server. Moving to Kubernetes would let the components scale:

| What it would add | How it would fit |
|---|---|
| Spark that scales with the work: executors started per job and released after it | Spark on Kubernetes (driver and executor pods), instead of `local[*]` in one container; this also removes the shared-container memory limit of a DAG run. The Spark runtime image would need Spark's Kubernetes jars back (removed as unused) |
| Airflow tasks as separate pods | Airflow's Kubernetes executor, so tasks no longer compete inside the scheduler |
| Jupyter servers with their own resource requests and limits | JupyterHub's KubeSpawner |
| Horizontal scaling of stateless services and StarRocks | Replicas and autoscalers for Polaris, Keycloak, the token brokers and StarRocks compute nodes; cluster autoscaling for the nodes |
| Managed configuration and secrets | Helm charts or an operator per component; Kubernetes Secrets or an external secrets manager instead of `.runtime/credentials/` |

Questions to settle first: what stays the same contract for data products (product files, workflow JSON, `lakehouse_spark`), how the token brokers and checkpoint keys map to pods and service accounts, storage for RustFS and the databases (or a managed object store), TLS and ingress for the browser sign-ins (which would also end the local-only HTTP limit), and whether a local cluster (kind, k3d, Rancher Desktop) remains the development setup.

#### Effort analysis (2026-11-13)

An estimate from the repository's structure, not from a prototype. What ties the platform to one machine today:

| Coupling | Where | What it needs on several machines |
|---|---|---|
| The Docker socket: Airflow starts each run's Spark container through it, and JupyterHub starts each user's server | `infra/airflow/lakehouse_dags/factory.py`, `infra/jupyter/hub/lakehouse_spawner.py` | Pods instead: Airflow's KubernetesPodOperator and JupyterHub's KubeSpawner. The largest rework, and it removes the Docker-socket risk ([Security](security.md#risk-on-a-cloud-provider)) |
| About 70 host bind mounts: secrets, certificates, configuration, Airflow's bundle checkouts, the reconciler's code | the five Compose files | Kubernetes Secrets and ConfigMaps, code built into the images, and a shared volume or per-pod clone for the bundles |
| Orchestration on the host: `scripts/lakehouse.sh`, about 28 host scripts calling `localhost` ports, 13 calling `docker` directly | `scripts/`, `infra/*/bootstrap-*` | Bootstrap and reconcile as in-cluster Jobs or Helm hooks; the checks through `kubectl` or Jobs |
| Local state: three Postgres databases, single-node RustFS, LDAP, StarRocks FE and BE, Jenkins and JupyterHub volumes | named volumes | Managed Postgres (or an operator), object storage (distributed RustFS or the provider's), the StarRocks operator, persistent volumes |
| Local names: `keycloak.localhost` (the token issuer Polaris checks), `rustfs:9000`, locally built `local/...` images | Compose network aliases, Polaris and Keycloak settings | DNS and ingress with TLS (cert-manager), the issuer on the public host name, images pushed to a registry (the vulnerability scan workflow already builds them) |
| Spark in one container per run (`local[*]`) | the Spark runtime image | `local` inside a pod (simplest), or Spark on Kubernetes with its jars back |

Options, by effort:

| Option | What it is | Effort | Trade-off |
|---|---|---|---|
| 1. One larger cloud VM | The same Compose stack, with the cloud mitigations in [Security](security.md#risk-on-a-cloud-provider) (private ports, a TLS proxy, MFA) | Small: one or two intents | Scales only vertically; the fastest safe start in the cloud |
| 2. Hybrid | The control plane (Keycloak, Polaris, Airflow, JupyterHub) on one VM; Postgres and object storage managed; Spark runs and Jupyter servers on a Kubernetes cluster | Medium: about 4 to 6 intents | Most of the scaling benefit for less rework; two systems to run; leaving RustFS means redoing the checkpoint keys (RustFS STS and policies) |
| 3. Everything on Kubernetes | Managed (EKS, GKE, AKS) or self-managed, with existing charts and operators: the Airflow Helm chart, Zero to JupyterHub, the Keycloak operator, Polaris's Helm chart, the StarRocks operator, CloudNativePG or managed Postgres, the Jenkins chart, under one umbrella chart | Large: roughly 10 to 15 intents | The custom parts carry the effort: Airflow's container launcher (token broker, checkpoint keys, read-only bundles), the Jupyter spawner and its broker, the bootstrap and reconcilers as Jobs, the Compose network separation as NetworkPolicies, and the verification scripts |

Suggested path: option 1 first, then toward option 3 in steps, lowest risk and highest value first:
1. Images to a registry and managed Postgres.
2. Spark runs as pods (the main scaling gain).
3. Jupyter on KubeSpawner.
4. The remaining services on Helm charts and operators.
5. Object storage last, since the checkpoint keys depend on it.

## Platform improvements already identified

This is the platform's one list of follow-ups: smaller improvements recorded by earlier intents, each checked against the code on 2026-12-10. An intent that delivers one removes it here and names it in the [Changelog](../CHANGELOG.md).

| Improvement | Why | Recorded by |
|---|---|---|
| Harmonize the LibreChat agents' names: every model spec ends in `-agent` (`glossary-steward` becomes `glossary-steward-agent`; `lakehouse-data-agent` stays), and each agent's page and skills folder take its spec name (`docs/reference/lakehouse-data-agent.md`, `docs/reference/glossary-steward-agent.md`, `infra/librechat/skills/glossary-steward-agent/`); the names shown in LibreChat stay. Touches `librechat.yaml` (spec name, instruction markers), `assemble-agent-instructions.py` (`AGENT`), the `glossary-steward sign-in` status label, `tests/librechat/`, the docs and links, and the canonical knowledge; state the rule in `docs/reference/librechat.md` (Changing an agent) | One naming rule for agents, their pages and skills, so a new agent's names follow from its spec. Steward conversations started under the old spec name may no longer continue (they stay readable) | OpenMetadata glossary stewardship closure, 2026-12-23 |
| Run the Glossary Steward's remaining live acceptance through LibreChat: batch onboarding, propagation, the reply without an approval code, and glossary management in conversation | LibreChat had no model credits at the end of Build and Test; the tools passed in tests and, for glossary management, live at tool level | OpenMetadata glossary stewardship, 2026-12-22 |
| A permanent memory limit for `librechat-mongodb` | It was raised by hand during the Steward's tests and is lost when the container is recreated | OpenMetadata glossary stewardship, 2026-12-22 |
| A per-workflow parallelism limit and per-job Spark memory | A run's tasks share one Spark container; too many at once run it out of memory | Documentation restructure, 2026-11-11 (from earlier intents) |
| A higher Jupyter memory limit | Each Spark notebook holds 1 to 1.5 GiB of a server's 2 GiB | Documentation restructure, 2026-11-11 (from earlier intents) |
| Verify storage-credential refresh for long writes | A single Iceberg write over about 50 minutes is not verified | Documentation restructure, 2026-11-11 (from earlier intents) |
| A least-privilege identity for the reconcilers | They sign in to Keycloak as its administrator (`admin-cli`) | Documentation restructure, 2026-11-11; again by Metabase BI, 2026-12-09 |
| Restart JupyterHub when the product model changes | The Hub keeps the product model it started with | Shared workload requirements, 2026-11-10 |
| Metabase Models from the semantic models: one per dataset, plus joined Models for composite relationships | Metabase gets table metadata and metric cards only, so Browse → Models is empty and composite relationships are skipped | Metabase BI, 2026-12-09 |
| Delete the volume `starrocks-fe-plugins` in `reset` | `scripts/operations/reset-lakehouse.py` doesn't list it, so a reset leaves the old AuditLoader package behind | Release change log review, 2026-12-10 |
| Refuse a non-ASCII-digit StarRocks port cleanly in `lakehouse_starrocks` | A port such as `¹` passes `str.isdigit()` and then fails with a ValueError instead of a clear refusal | Airflow audit exposure, 2026-11-30 |
| Add `api_key` to the Spark redaction pattern | `REDACTION_REGEX` in `lakehouse_spark.py` hides secrets, passwords, tokens, access keys and credentials, but not API keys | Airflow run hygiene, 2026-11-30 |
| Make `test_workflow_spec` pass on case-insensitive file systems | One property test fails on macOS (two workflow names differing only in case) | Airflow run hygiene, 2026-11-30 |
| Run the Spark runtime image as a non-root user | It runs as root today | Spark base image, 2026-11-12 |
| Adopt the first RustFS release that bundles console v0.1.38 or later | The console's bucket list reloads in a loop for Keycloak users ([rustfs/console#271](https://github.com/rustfs/console/issues/271)) | RustFS Keycloak OIDC |
| Propose upstream that Iceberg write `offsets/0` through the checkpoint's file system | It would make the dedicated `s3ckpt://` scheme unnecessary | Spark S3 checkpoints, 2026-11-11 |
