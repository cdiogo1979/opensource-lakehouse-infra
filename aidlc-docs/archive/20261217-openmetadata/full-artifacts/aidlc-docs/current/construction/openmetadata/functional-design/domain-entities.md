# Domain Entities: `openmetadata`

Inputs are the platform's product files and Keycloak; outputs are OpenMetadata entities. Names in `code` are the values the platform writes.

## Inputs

| Entity | Source | Fields used |
|---|---|---|
| **Product** | `data-products/*.yaml` (parsed by `infra/products/data_products.py`) | `name`; `environments.{prod,uat}.{catalog, namespace, mv_database}`; `groups.{owner, developer, analyst, writer}`; `access.<role>.<env>` (none, read, write, manage); `materialized_views.<role>.<env>`; `repo` (bundle names `<name>-main`, `<name>-uat`) |
| **Environment** | fixed | `prod` → catalog `lakehouse`, service `starrocks_prod`; `uat` → catalog `lakehouse_uat`, service `starrocks_uat`. `dev` is never ingested |
| **Keycloak group membership** | Keycloak admin API (`openmetadata-sync`) | group name → set of users (username, first and last name, email, enabled) |
| **Platform admins** | Keycloak group `role-platform-admin` | users |
| **Latest table row** | audit prod gold `lineage_table_latest` | `catalog, namespace, table_name, product, environment, last_written_at, last_run_id, last_job_name, last_dag_id, last_task_id, last_state, columns, input_tables` (`catalog.namespace.table` joined by `, `) |
| **Latest column row** | audit prod gold `lineage_column_latest` | `catalog, namespace, table_name, column_name, input_columns` (`catalog.namespace.table.column` joined by `, `), `transformations` (joined by `, `), `lineage_run_id` |
| **Secrets** | files staged for the ingestion containers | bot token, `srv-openmetadata` and `srv-openmetadata-lineage` passwords, Metabase and Airflow ingestion passwords, `openmetadata-sync` client secret, CAs |

## OpenMetadata entities written by the platform

| Entity | Name | Owner | Notes |
|---|---|---|---|
| **Database service** | `starrocks_prod`, `starrocks_uat` | admins | One per environment |
| **Dashboard service** | `metabase` | admins | Only the products' collections |
| **Pipeline service** | `airflow` | admins | Every DAG |
| **Domain** | `<product>` | team `<product>` | Holds the product's assets |
| **Team** `<product>` (type Department) | `<product>` | none | Parent of the role teams |
| **Team** `<product>-<role>` (type Group) | for `owner`, `developer`, `analyst` | none | Members: the role's Keycloak group members. `writer` groups hold service users and get no team |
| **User** | Keycloak username | none | Created by the sync for group members who haven't signed in yet (Q3) |
| **Classification** `LakehouseEnvironment` with tags `prod`, `uat` | | | Applied to every table, view and MV by environment |
| **Role** `<product>-editor` | | | Edit descriptions, tags and owners of the product's domain assets; given to `<product>-owner` and `<product>-developer` |
| **Role** `<product>-values-<env>` | | | View sample data and profiles of the product's assets in `<env>`; given to each role team whose access for `<env>` isn't `none` |
| **Lineage edge** (platform-published) | from table → to table | | Column lineage, pipeline, and the platform's source marker |

## Derived models (pure)

- **AccessModel**: domains, teams with members, roles with their teams, admins, users to create. Built from Products and Keycloak memberships; compared with the same read from OpenMetadata.
- **Change**: `create | update | remove` of one entity or one membership, with a reason; removals only for entities and memberships the platform manages (marked by name pattern and a description marker).
- **Edge**: `(from_fqn, to_fqn, column_pairs: list[(from_columns, to_column, function)], pipeline_fqn | None, source = platform marker)`, keyed by `(from_fqn, to_fqn)`.
- **TaskResult**: `done | skipped(reason) | failed(reason)` with counts (entities seen, created, updated, removed), warnings and missing names.
