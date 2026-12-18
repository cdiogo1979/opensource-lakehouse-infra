"""Lineage publish (C5; BR-6, BR-7): the audit product's gold "latest" tables -> OpenMetadata edges.

Reads ``lineage_table_latest`` and ``lineage_column_latest`` from the audit product's prod
namespace through StarRocks as ``srv-openmetadata-lineage`` (TLS), maps them to edges
(``lineage_model.to_edges``), adds the latest edges and removes platform edges that are no longer
latest. Only edges carrying the platform marker are ever removed (BR-7.3). If the gold read
fails or returns nothing, nothing changes and the task fails (BR-7.4).
"""

from __future__ import annotations

import time

import logging

from . import lineage_model as lm
from .om_client import OpenMetadata, OpenMetadataError, quote_fqn

LOGGER = logging.getLogger("lakehouse_openmetadata.lineage")
AUDIT_PRODUCT = "audit"
LINEAGE_USER = "srv-openmetadata-lineage"
# A busy FE refused one login in Build and Test (2026-12-17); retry before failing the task.
CONNECT_ATTEMPTS, CONNECT_BACKOFF_SECONDS = 3, 10
TABLE_COLUMNS = ("catalog", "namespace", "table_name", "last_dag_id", "last_task_id", "last_run_id", "last_written_at", "input_tables")
COLUMN_COLUMNS = ("catalog", "namespace", "table_name", "column_name", "input_columns", "transformations")


class LineageError(Exception):
    pass


def gold_location(products) -> tuple[str, str]:
    """(catalog, namespace) of the audit product's prod gold tables."""
    for product in products:
        if product.name == AUDIT_PRODUCT:
            env = next(e for e in product.environments if e.key == "prod")
            return env.catalog, env.namespace
    raise LineageError("the audit product is not defined, so there are no gold lineage tables to read")


def in_scope(products) -> frozenset[tuple[str, str]]:
    return frozenset((e.catalog, e.namespace) for p in products for e in p.environments if e.key in ("prod", "uat"))


def environment_of(products) -> dict[str, str]:
    """StarRocks catalog -> environment key, for the products' prod and uat catalogs."""
    return {e.catalog: e.key for p in products for e in p.environments if e.key in ("prod", "uat")}


def fqn(name: lm.TableName, environments: dict[str, str]) -> str:
    """OpenMetadata's name of a StarRocks external-catalog table (trial T-2, BR-6.6)."""
    return f"starrocks_{environments[name.catalog]}.{name.catalog}.{name.namespace}.{name.table}"


def read_gold(products, host: str, port: int, password: str, ca: str) -> tuple[list[lm.TableRow], list[lm.ColumnRow]]:
    import pymysql  # in the ingestion image (StarRocks connector)

    catalog, namespace = gold_location(products)
    connection = None
    for attempt in range(CONNECT_ATTEMPTS):
        try:
            connection = pymysql.connect(host=host, port=port, user=LINEAGE_USER, password=password, connect_timeout=30,
                                         read_timeout=300, ssl={"ca": ca, "check_hostname": True})
            break
        except Exception as error:  # never echo the connection arguments; the MySQL error code is safe
            code = error.args[0] if getattr(error, "args", None) and isinstance(error.args[0], int) else "-"
            if attempt + 1 == CONNECT_ATTEMPTS:
                raise LineageError(f"StarRocks login as {LINEAGE_USER} failed ({type(error).__name__} {code})") from None
            time.sleep(CONNECT_BACKOFF_SECONDS)
    try:
        with connection.cursor() as cursor:
            cursor.execute(f"SELECT {', '.join(TABLE_COLUMNS)} FROM `{catalog}`.`{namespace}`.`lineage_table_latest`")
            tables = [lm.TableRow(*[None if v is None else str(v) for v in row]) for row in cursor.fetchall()]
            cursor.execute(f"SELECT {', '.join(COLUMN_COLUMNS)} FROM `{catalog}`.`{namespace}`.`lineage_column_latest`")
            columns = [lm.ColumnRow(*[None if v is None else str(v) for v in row]) for row in cursor.fetchall()]
    except Exception as error:
        raise LineageError(f"reading the gold lineage tables failed ({type(error).__name__})") from None
    finally:
        connection.close()
    return tables, columns


def _edge_body(edge: lm.Edge, ids: dict[str, str], names: dict[str, str], pipelines: dict[str, str]) -> dict:
    source, target = names[edge.from_table.dotted], names[edge.to_table.dotted]
    details: dict = {"source": lm.SOURCE, "description": edge.description,
                     "columnsLineage": [{"fromColumns": [f"{source}.{c}" for c in pair.from_columns],
                                         "toColumn": f"{target}.{pair.to_column}",
                                         **({"function": pair.function} if pair.function else {})} for pair in edge.columns]}
    if edge.pipeline and edge.pipeline in pipelines:
        details["pipeline"] = {"id": pipelines[edge.pipeline], "type": "pipeline"}
    return {"edge": {"fromEntity": {"id": ids[edge.from_table.dotted], "type": "table"},
                     "toEntity": {"id": ids[edge.to_table.dotted], "type": "table"}, "lineageDetails": details}}


def publish(om: OpenMetadata, products, tables: list[lm.TableRow], columns: list[lm.ColumnRow]) -> dict[str, object]:
    if not tables:
        raise LineageError("the gold table lineage_table_latest returned no rows; nothing was changed")
    edges, report = lm.to_edges(tables, columns, in_scope(products))
    environments = environment_of(products)

    # OpenMetadata ids of every in-scope table (by dotted StarRocks name).
    ids: dict[str, str] = {}
    names: dict[str, str] = {}
    by_id: dict[str, str] = {}
    scope = in_scope(products)
    for environment in ("prod", "uat"):
        for table in om.list_all("/v1/tables", service=f"starrocks_{environment}"):
            parts = table["fullyQualifiedName"].split(".")
            if len(parts) == 4 and (parts[1], parts[2]) in scope:
                dotted = ".".join(parts[1:])
                ids[dotted], names[dotted], by_id[table["id"]] = table["id"], table["fullyQualifiedName"], dotted
    pipelines = {p["name"]: p["id"] for p in om.list_all("/v1/pipelines", service="airflow")}

    missing = sorted({t.dotted for e in edges for t in (e.from_table, e.to_table) if t.dotted not in ids})
    latest = [e for e in edges if e.from_table.dotted in ids and e.to_table.dotted in ids]

    # Platform edges published earlier, into every in-scope table (BR-7.2, BR-7.3).
    published: list[tuple[str, str]] = []
    for dotted, table_id in sorted(ids.items()):
        graph = om.get(f"/v1/lineage/table/{table_id}", upstreamDepth=1, downstreamDepth=0)
        for edge in graph.get("upstreamEdges") or []:  # type: ignore[union-attr]
            details = edge.get("lineageDetails") or {}
            if edge.get("toEntity") == table_id and lm.is_platform_edge(details.get("source"), details.get("description")):
                source = by_id.get(edge.get("fromEntity"))
                if source:
                    published.append((source, dotted))

    added = 0
    for edge in latest:
        om.put("/v1/lineage", _edge_body(edge, ids, names, pipelines))
        added += 1
    removed = 0
    for source, target in lm.stale_edges(published, latest):
        try:
            om.delete(f"/v1/lineage/table/{ids[source]}/table/{ids[target]}")
            removed += 1
        except OpenMetadataError as error:
            if error.status != 404:
                raise
    LOGGER.info("Lineage: %d edges published, %d stale removed, %d rows ignored, %d inputs skipped, %d tables not yet in OpenMetadata.",
                added, removed, report.ignored_rows, len(report.skipped_inputs), len(missing))
    return {"published": added, "removed": removed, "ignored_rows": report.ignored_rows,
            "skipped_inputs": report.skipped_inputs[:20], "missing_tables": missing[:20]}


def table_id(om: OpenMetadata, name: str) -> str | None:
    found = om.get_or_none(f"/v1/tables/name/{quote_fqn(name)}")
    return found["id"] if found else None
