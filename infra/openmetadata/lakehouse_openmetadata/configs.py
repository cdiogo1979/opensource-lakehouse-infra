"""Ingestion workflow configurations, built at run time (BR-1, BR-2; pure).

Nothing is written to disk: the runner passes these dictionaries to OpenMetadata's workflow
classes. Secrets arrive in a ``Secrets`` object read from mounted files and are only placed
where the workflow needs them.

Lineage of views and MVs (BR-6.7): the ``starrocks-lineage`` source parses the definitions the
metadata workflow stored (an MV's ``CREATE MATERIALIZED VIEW ... AS SELECT``) and adds
table-to-MV edges (source ``ViewLineage``). Only views that are new or whose definition changed
are parsed (``incrementalLineageProcessing``); query-log and stored-procedure lineage stay off.

StarRocks: the OpenMetadata connector reads one catalog per connection (its databases from
``SHOW DATABASES``, its tables from that catalog's ``information_schema``). Each environment
is one database service (``starrocks_<env>``) with two databases in OpenMetadata, named after
the StarRocks catalogs they come from: the environment's Iceberg catalog (the products'
namespaces) and ``default_catalog`` (the products' MV databases). A connection selects its
catalog with ``SET CATALOG`` when it opens (trial T-2).

Data values come from two workflows (trial T-8): the profiler (a 10% sample, an explicit metric
list: median, quartiles and histograms name tables without their database and fail on
StarRocks external catalogs) and AutoClassification, which only stores 20 sample rows.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

ENVIRONMENTS = ("prod", "uat")
DEFAULT_CATALOG = "default_catalog"
SAMPLE_ROWS = 20          # functional design Q1
PROFILE_SAMPLE_PERCENT = 10  # functional design Q2
PROFILER_THREADS = 1
PROFILE_TIMEOUT_SECONDS = 600
AIRFLOW_RUN_HISTORY = 10
STARROCKS_MODES = ("metadata", "profiler", "samples", "lineage")
VIEW_LINEAGE_TIMEOUT_SECONDS = 300
# Metrics that run on StarRocks external catalogs (trial T-8). Left out: median, firstQuartile,
# thirdQuartile, interQuartileRange, histogram.
PROFILER_METRICS = (
    "rowCount", "columnCount", "columnNames", "valuesCount", "nullCount", "nullProportion",
    "distinctCount", "distinctProportion", "uniqueCount", "uniqueProportion", "duplicateCount",
    "min", "max", "mean", "sum", "stddev", "minLength", "maxLength",
)


@dataclass(frozen=True)
class Endpoints:
    openmetadata: str = "http://openmetadata:8585/api"
    starrocks: str = "starrocks-fe:9030"
    starrocks_ca: str = "/run/lakehouse/openmetadata/starrocks-ca.crt"
    airflow: str = "http://airflow-api-server:8080"
    metabase: str = "http://metabase:3000"


@dataclass(frozen=True)
class Secrets:
    bot_token: str
    starrocks_password: str = ""
    metabase_api_key: str = ""
    airflow_password: str = ""

    def __repr__(self) -> str:  # never show values (BR-10)
        return "Secrets(<redacted>)"


STARROCKS_USER = "srv-openmetadata"
AIRFLOW_USER = "openmetadata-ingest"


def service_name(environment: str) -> str:
    return f"starrocks_{environment}"


def _exact(names) -> list[str]:
    """Anchored patterns that match exactly these names and nothing else (BR-2.3)."""
    return [f"^{re.escape(name)}$" for name in sorted(set(names))]


def scope(products, environment: str) -> dict[str, list[str]]:
    """StarRocks catalog -> the product databases (schemas in OpenMetadata) to ingest (BR-1.2)."""
    namespaces: dict[str, set[str]] = {}
    for product in products:
        env = next(e for e in product.environments if e.key == environment)
        namespaces.setdefault(env.catalog, set()).add(env.namespace)
        namespaces.setdefault(DEFAULT_CATALOG, set()).add(env.mv_database)
    return {catalog: sorted(names) for catalog, names in sorted(namespaces.items())}


def _server(endpoints: Endpoints, secrets: Secrets) -> dict:
    return {"hostPort": endpoints.openmetadata, "authProvider": "openmetadata",
            "securityConfig": {"jwtToken": secrets.bot_token}}


def _starrocks_connection(catalog: str, endpoints: Endpoints, secrets: Secrets) -> dict:
    return {
        "type": "StarRocks",
        "username": STARROCKS_USER,
        "password": secrets.starrocks_password,
        "hostPort": endpoints.starrocks,
        "databaseName": catalog,
        "connectionArguments": {
            "init_command": f"SET CATALOG `{catalog}`",
            "ssl": {"ca": endpoints.starrocks_ca, "check_hostname": True},
        },
    }


def _source_config(mode: str, schemas: list[str], catalog: str, service: str = "", tables: list[str] | None = None) -> dict:
    # The database filter keeps each catalog's workflow to its own catalog: the profiler and
    # sampler walk the service's tables in OpenMetadata, which hold both catalogs (Build and Test).
    filters = {"databaseFilterPattern": {"includes": _exact([catalog])}, "schemaFilterPattern": {"includes": _exact(schemas)}}
    if tables is not None:  # only these tables (BR-2.6): every pattern is then matched against FQNs
        filters = {"useFqnForFiltering": True,
                   "databaseFilterPattern": {"includes": _exact([f"{service}.{catalog}"])},
                   "schemaFilterPattern": {"includes": _exact(f"{service}.{catalog}.{schema}" for schema in schemas)},
                   "tableFilterPattern": {"includes": _exact(tables)}}
    if mode == "metadata":
        return {"type": "DatabaseMetadata", **filters, "includeTables": True, "includeViews": True, "markDeletedTables": True}
    if mode == "profiler":
        return {"type": "Profiler", **filters,
                "profileSampleConfig": {"sampleConfigType": "STATIC",
                                        "config": {"profileSample": PROFILE_SAMPLE_PERCENT, "profileSampleType": "PERCENTAGE"}},
                "computeTableMetrics": True, "computeColumnMetrics": True,
                "metrics": list(PROFILER_METRICS), "timeoutSeconds": PROFILE_TIMEOUT_SECONDS,
                # One table at a time: five threads with the audit product's hourly Spark runs
                # overloaded a 16 GiB machine in Build and Test.
                "threadCount": PROFILER_THREADS}
    return {"type": "AutoClassification", **filters, "storeSampleData": True, "sampleDataCount": SAMPLE_ROWS,
            "enableAutoClassification": False}


def starrocks_configs(products, environment: str, mode: str, secrets: Secrets, endpoints: Endpoints = Endpoints(),
                      tables: dict[str, list[str]] | None = None) -> list[dict]:
    """One metadata, profiler or samples workflow per StarRocks catalog of one environment (BR-2).

    ``tables`` (profiler and samples): catalog -> the FQNs to read; a catalog with none is left
    out. ``None`` reads every table in scope. Lineage is one workflow per environment.
    """
    if environment not in ENVIRONMENTS or mode not in STARROCKS_MODES:
        raise ValueError(f"unsupported StarRocks workflow: {environment} {mode}")
    if mode == "lineage":
        return [view_lineage_config(products, environment, secrets, endpoints)]
    configs = []
    for catalog, schemas in scope(products, environment).items():
        selected = None if tables is None else tables.get(catalog, [])
        if selected == []:
            continue  # nothing in this catalog changed since its latest profile
        source_config = _source_config(mode, schemas, catalog, service_name(environment), selected)
        config = {
            "source": {"type": "starrocks", "serviceName": service_name(environment),
                       "serviceConnection": {"config": _starrocks_connection(catalog, endpoints, secrets)},
                       "sourceConfig": {"config": source_config}},
            "sink": {"type": "metadata-rest", "config": {}},
            "workflowConfig": {"loggerLevel": "INFO", "openMetadataServerConfig": _server(endpoints, secrets)},
        }
        if mode == "profiler":
            config["processor"] = {"type": "orm-profiler", "config": {}}
        configs.append(config)
    return configs


def view_lineage_config(products, environment: str, secrets: Secrets, endpoints: Endpoints = Endpoints()) -> dict:
    """View and MV lineage of one environment from the stored definitions (BR-6.7).

    The definitions come from OpenMetadata, not from StarRocks; the connection (to the MV
    catalog) is only opened by the source's setup.
    """
    catalogs = scope(products, environment)
    return {
        "source": {"type": "starrocks-lineage", "serviceName": service_name(environment),
                   "serviceConnection": {"config": _starrocks_connection(DEFAULT_CATALOG, endpoints, secrets)},
                   "sourceConfig": {"config": {"type": "DatabaseLineage",
                                               "databaseFilterPattern": {"includes": _exact(catalogs)},
                                               "schemaFilterPattern": {"includes": _exact(s for names in catalogs.values() for s in names)},
                                               "processViewLineage": True, "incrementalLineageProcessing": True,
                                               "overrideViewLineage": True, "processQueryLineage": False,
                                               "processStoredProcedureLineage": False, "processCrossDatabaseLineage": False,
                                               "parsingTimeoutLimit": VIEW_LINEAGE_TIMEOUT_SECONDS, "queryLogDuration": 1}}},
        "sink": {"type": "metadata-rest", "config": {}},
        "workflowConfig": {"loggerLevel": "INFO", "openMetadataServerConfig": _server(endpoints, secrets)},
    }


def metabase_collections(products) -> list[str]:
    """The products' collections (BR-1.3): ``<product>`` and its sub-collections."""
    return sorted(product.name for product in products)


def metabase_config(products, secrets: Secrets, endpoints: Endpoints = Endpoints()) -> dict:
    return {
        "source": {"type": "metabase", "serviceName": "metabase",
                   # An API key of the group "OpenMetadata ingestion" (infra/metabase/bootstrap-metabase.py).
                   "serviceConnection": {"config": {"type": "Metabase", "apiKey": secrets.metabase_api_key,
                                                    "hostPort": endpoints.metabase}},
                   "sourceConfig": {"config": {"type": "DashboardMetadata", "includeOwners": False,
                                               "markDeletedDashboards": True, "markDeletedCharts": True,
                                               "markDeletedDataModels": True, "includeDataModels": True,
                                               "projectFilterPattern": {"includes": _exact(metabase_collections(products))},
                                               "lineageInformation": {"dbServicePrefixes": [service_name(env) for env in ENVIRONMENTS]}}}},
        "sink": {"type": "metadata-rest", "config": {}},
        "workflowConfig": {"loggerLevel": "INFO", "openMetadataServerConfig": _server(endpoints, secrets)},
    }


def mcp_config(connection: dict, secrets: Secrets, endpoints: Endpoints = Endpoints()) -> dict:
    """OpenMetadata's MCP connector on the LibreChat MCP servers (BR-A1): no key, no person's header (BR-A2)."""
    return {
        "source": {"type": "mcp", "serviceName": "librechat_mcp",
                   "serviceConnection": {"config": connection},
                   "sourceConfig": {"config": {"type": "McpMetadata"}}},
        "sink": {"type": "metadata-rest", "config": {}},
        "workflowConfig": {"loggerLevel": "INFO", "openMetadataServerConfig": _server(endpoints, secrets)},
    }


def airflow_config(secrets: Secrets, endpoints: Endpoints = Endpoints()) -> dict:
    return {
        "source": {"type": "airflow", "serviceName": "airflow",
                   "serviceConnection": {"config": {"type": "Airflow", "hostPort": endpoints.airflow,
                                                    "numberOfStatus": AIRFLOW_RUN_HISTORY,
                                                    # Basic auth, exchanged for a JWT at /auth/token (Airflow 3; trial T-4).
                                                    "connection": {"type": "RestAPI", "apiVersion": "v2", "verifySSL": False,
                                                                   "authConfig": {"username": AIRFLOW_USER,
                                                                                  "password": secrets.airflow_password}}}},
                   "sourceConfig": {"config": {"type": "PipelineMetadata", "includeLineage": False,
                                               "markDeletedPipelines": True}}},
        "sink": {"type": "metadata-rest", "config": {}},
        "workflowConfig": {"loggerLevel": "INFO", "openMetadataServerConfig": _server(endpoints, secrets)},
    }
