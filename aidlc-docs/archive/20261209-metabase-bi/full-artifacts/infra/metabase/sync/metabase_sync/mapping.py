"""Ossie models -> desired Metabase metadata and metrics for one connection (BR-4.2, BR-4.3, BR-5, pure).

Models arrive already rewritten to the connection's environment. A dataset whose source is
not ``<catalog>.<database>.<table>`` of the connection is skipped; when two models name the
same table, the first by file path wins.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .access import ConnectionRef
from . import metric_compiler

_BARE_COLUMN = re.compile(r"`?([A-Za-z_][A-Za-z0-9_]*)`?")
DETAILS_LABEL = "Details"
FK_CARDINALITIES = ("ManyToOne", "OneToOne")


@dataclass(frozen=True)
class Skip:
    key: str
    reason: str


@dataclass(frozen=True)
class DesiredTable:
    table: str
    description: str


@dataclass(frozen=True)
class DesiredField:
    table: str
    column: str
    display_name: str
    description: str
    semantic_type: str | None          # type/PK, type/FK, or None (Metabase's own inference stays)
    fk_target: tuple[str, str] | None  # (table, column)
    visibility: str                    # normal | details-only


@dataclass(frozen=True)
class MetricSpec:
    key: str        # <model>.<dataset>.<metric>
    name: str
    description: str
    table: str
    sql: str


@dataclass
class ModelPlan:
    tables: list[DesiredTable] = field(default_factory=list)
    fields: list[DesiredField] = field(default_factory=list)
    metrics: list[MetricSpec] = field(default_factory=list)
    skips: list[Skip] = field(default_factory=list)


def text(value: Any) -> str:
    """Whitespace-normalised text; '' for a missing value."""
    return " ".join(str(value).split()) if value is not None else ""


def source_table(source: str, connection: ConnectionRef) -> str | None:
    """The table of a ``catalog.database.table`` source in this connection, else None."""
    parts = [part.strip().strip("`") for part in source.strip().split(".")]
    if len(parts) != 3:
        return None
    catalog, database, table = parts
    if catalog.lower() != connection.catalog.lower() or database.lower() != connection.database.lower():
        return None
    return table


def bare_column(expression: Any) -> str | None:
    sql = (expression or {}).get("sql") if isinstance(expression, dict) else None
    match = _BARE_COLUMN.fullmatch(str(sql or "").strip())
    return match.group(1) if match else None


def map_models(models: list[tuple[str, str, dict]], connection: ConnectionRef) -> ModelPlan:
    """``models`` are (model name, file path, rewritten document), in any order."""
    plan = ModelPlan()
    claimed: dict[str, str] = {}  # table -> model that claimed it
    for name, path, document in sorted(models, key=lambda item: item[1]):
        tables: dict[str, str] = {}  # dataset name -> table, for this model's relationships
        datasets = []
        for dataset in document.get("datasets") or []:
            key = f"{name}.{dataset['name']}"
            table = source_table(dataset.get("source", ""), connection)
            if table is None:
                plan.skips.append(Skip(key, f"source outside the connection {connection.name}"))
                continue
            if table in claimed:
                plan.skips.append(Skip(key, f"table {table} is already described by model {claimed[table]}"))
                continue
            claimed[table] = name
            tables[dataset["name"]] = table
            datasets.append((key, table, dataset))
        foreign_keys, fk_skips = _foreign_keys(name, document, tables)
        plan.skips += fk_skips
        for key, table, dataset in datasets:
            _map_dataset(plan, name, key, table, dataset, foreign_keys)
    return plan


def _foreign_keys(model: str, document: dict, tables: dict[str, str]) -> tuple[dict[tuple[str, str], tuple[str, str]], list[Skip]]:
    keys: dict[tuple[str, str], tuple[str, str]] = {}
    skips: list[Skip] = []
    for relation in document.get("relationships") or []:
        key = f"{model}.{relation.get('name') or relation['from'] + '->' + relation['to']}"
        if relation["from"] not in tables or relation["to"] not in tables:
            continue  # a dataset outside the connection, already skipped
        if len(relation["from_columns"]) != 1 or len(relation["to_columns"]) != 1:
            skips.append(Skip(key, "composite relationship: not expressible in Metabase"))
            continue
        if relation.get("cardinality", "ManyToOne") not in FK_CARDINALITIES:
            skips.append(Skip(key, f"cardinality {relation.get('cardinality')} has no foreign key side"))
            continue
        source = (tables[relation["from"]], relation["from_columns"][0])
        keys[source] = (tables[relation["to"]], relation["to_columns"][0])
    return keys, skips


def _map_dataset(plan: ModelPlan, model: str, key: str, table: str, dataset: dict, foreign_keys: dict) -> None:
    plan.tables.append(DesiredTable(table, text(dataset.get("description"))))
    primary = dataset.get("primary_key") or []
    columns: set[str] = set()
    for item in dataset.get("fields") or []:
        column = bare_column(item.get("expression"))
        if column is None:
            plan.skips.append(Skip(f"{key}.{item['name']}", "computed field: Metabase metadata attaches only to columns"))
            continue
        columns.add(column)
        target = foreign_keys.get((table, column))
        if len(primary) == 1 and primary[0] == column:
            semantic, target = "type/PK", None  # a key that is also a reference stays the entity key
        elif target is not None:
            semantic = "type/FK"
        else:
            semantic = None
        labels = ((item.get("extended_metadata") or {}).get("group_labels")) or []
        plan.fields.append(DesiredField(
            table, column, text(item.get("display_name")) or item["name"], text(item.get("description")), semantic, target,
            "details-only" if DETAILS_LABEL in labels else "normal",
        ))
    for metric in dataset.get("metrics") or []:
        metric_key = f"{key}.{metric['name']}"
        sql = ((metric.get("expression") or {}).get("sql")) or ""
        try:
            tree = metric_compiler.parse(sql)
        except metric_compiler.CompileError as error:
            plan.skips.append(Skip(metric_key, f"metric not translatable: {error}"))
            continue
        unknown = sorted(metric_compiler.columns_of(tree) - columns)
        if unknown:
            plan.skips.append(Skip(metric_key, f"metric uses columns not in the dataset: {', '.join(unknown)}"))
            continue
        plan.metrics.append(MetricSpec(metric_key, text(metric.get("display_name")) or metric["name"], text(metric.get("description")),
                                       table, sql))
