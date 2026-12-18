# Component Dependencies: OpenMetadata Catalog

## Dependency matrix

| From | To | Protocol | Identity |
|---|---|---|---|
| Browser | C1 `openmetadata` | HTTP, `127.0.0.1:8585` | Keycloak OIDC |
| C1 `openmetadata` | Keycloak | HTTPS (JWKS, discovery) over `openmetadata-identity` | none |
| C1 `openmetadata` | `openmetadata-db`, `openmetadata-search` | Postgres, HTTP over `openmetadata` | generated passwords |
| C2 bootstrap (host, through `docker compose exec` or the published port) | C1 API; Airflow API | HTTP | break-glass admin; Airflow admin |
| C6 DAG (Airflow scheduler) | Docker daemon | Docker socket (already mounted) | none |
| C3 ingestion container | C1 API | HTTP over `openmetadata-ingest` | ingestion bot token |
| C3 (StarRocks tasks) | StarRocks FE | MySQL protocol, TLS verified, over `openmetadata-ingest` | `srv-openmetadata` |
| C3 (Airflow task) | Airflow API server | HTTP over `openmetadata-ingest` | Viewer `openmetadata-ingest` |
| C3 (Metabase task) | Metabase | HTTP over `openmetadata-ingest` | Metabase ingestion account |
| C4 access sync | Keycloak admin API | HTTPS over `openmetadata-identity` | client `openmetadata-sync` |
| C5 lineage | StarRocks FE | MySQL protocol, TLS verified | `srv-openmetadata-lineage` |
| C5 lineage | C1 lineage API | HTTP | bot token |

No component of the module needs internet access; images are pulled by the Docker daemon.

## Data flow

```mermaid
flowchart LR
    KC[Keycloak]
    SR[StarRocks FE]
    AF[Airflow API server]
    MB[Metabase]
    SCH[Airflow scheduler: platform-openmetadata_sync]
    ING[Ingestion containers: lakehouse_openmetadata]
    OM[OpenMetadata server]
    DB[(openmetadata-db)]
    OS[(openmetadata-search)]
    GOLD[(audit prod gold: lineage_table_latest, lineage_column_latest)]
    U[Browser]

    SCH -->|Docker socket| ING
    ING -->|metadata, profiler, samples| SR
    ING -->|DAGs, tasks, runs| AF
    ING -->|dashboards, questions| MB
    ING -->|groups| KC
    SR --- GOLD
    ING -->|entities, lineage, teams, policies| OM
    OM --> DB
    OM --> OS
    U -->|sign-in| KC
    U --> OM
    OM -->|JWKS| KC
```

Text alternative: the Airflow scheduler starts ingestion containers through the Docker socket. They read metadata, statistics and samples from StarRocks, DAGs and runs from the Airflow API, dashboards and questions from Metabase, groups from Keycloak, and the audit product's latest-lineage gold tables through StarRocks, and write entities, lineage, teams and policies to the OpenMetadata server, which stores them in its Postgres and indexes them in OpenSearch. People sign in through Keycloak; the server checks tokens with Keycloak's keys.

## Coupling notes
- The module depends on core, StarRocks and Airflow; nothing in them depends on the module (the core networks exist whatever its state, the DAG is paused, the service users exist only while it is enabled).
- The audit data product is read only; a change to its gold table contracts breaks C5, which is detected by a schema check at the start of the task (fails with the missing columns).
- Metabase is optional: its absence is a skip, not a failure.
