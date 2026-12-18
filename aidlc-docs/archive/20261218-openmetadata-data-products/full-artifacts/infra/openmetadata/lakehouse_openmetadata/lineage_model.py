"""Latest lineage, pure part (BR-6, BR-7): gold rows -> OpenMetadata lineage edges.

The audit product's gold tables hold, per table, its latest write (``lineage_table_latest``)
and, per column, the input columns of the latest run that reported lineage for it
(``lineage_column_latest``). Names are joined by ``", "``: input tables as
``catalog.namespace.table`` and input columns as ``catalog.namespace.table.column``.

Nothing here does I/O; ``lineage.py`` reads the rows and calls OpenMetadata.
"""

from __future__ import annotations

from dataclasses import dataclass, field

SEPARATOR = ", "
# The platform marks the edges it publishes with this lineage source and description prefix,
# and only ever removes edges that carry both (BR-7.3).
SOURCE = "SparkLineage"
MARKER = "lakehouse-latest-lineage"


@dataclass(frozen=True)
class TableName:
    catalog: str
    namespace: str
    table: str

    @property
    def dotted(self) -> str:
        return f"{self.catalog}.{self.namespace}.{self.table}"


@dataclass(frozen=True)
class TableRow:
    """One row of ``lineage_table_latest`` (only the fields the publish uses)."""

    catalog: str
    namespace: str
    table_name: str
    last_dag_id: str | None = None
    last_task_id: str | None = None
    last_run_id: str | None = None
    last_written_at: str | None = None
    input_tables: str | None = None


@dataclass(frozen=True)
class ColumnRow:
    """One row of ``lineage_column_latest``."""

    catalog: str
    namespace: str
    table_name: str
    column_name: str
    input_columns: str | None = None
    transformations: str | None = None


@dataclass(frozen=True)
class ColumnLineage:
    from_columns: tuple[str, ...]  # input column names (of the edge's input table)
    to_column: str
    function: str | None


@dataclass(frozen=True)
class Edge:
    """A platform edge between two tables, by name; resolved to IDs later."""

    from_table: TableName
    to_table: TableName
    columns: tuple[ColumnLineage, ...] = ()
    pipeline: str | None = None  # Airflow DAG id
    description: str = MARKER

    @property
    def key(self) -> tuple[str, str]:
        return (self.from_table.dotted, self.to_table.dotted)


@dataclass
class MappingReport:
    ignored_rows: int = 0  # rows outside the prod and uat namespaces of the products
    skipped_inputs: list[str] = field(default_factory=list)  # inputs outside scope (for example dev)


def split_names(value: str | None) -> tuple[str, ...]:
    """The gold join format back to its names; empty and missing give ()."""
    if not value:
        return ()
    return tuple(part for part in (item.strip() for item in value.split(SEPARATOR)) if part)


def parse_table(name: str) -> TableName | None:
    parts = name.split(".")
    if len(parts) != 3 or not all(parts):
        return None
    return TableName(*parts)


def parse_column(name: str) -> tuple[TableName, str] | None:
    parts = name.split(".")
    if len(parts) != 4 or not all(parts):
        return None
    return TableName(*parts[:3]), parts[3]


def to_edges(
    tables: list[TableRow],
    columns: list[ColumnRow],
    in_scope: frozenset[tuple[str, str]],
) -> tuple[list[Edge], MappingReport]:
    """The latest edges (BR-6).

    ``in_scope`` holds the ``(catalog, namespace)`` pairs of the products' prod and uat
    namespaces. A row whose target is out of scope is ignored; an input out of scope is
    skipped. One edge per (input table, target table); its column lineage holds, for each
    target column, the input columns that belong to that input table. The result is sorted,
    so the order of the rows doesn't matter (BR-6.7).
    """
    report = MappingReport()
    by_target: dict[str, list[ColumnRow]] = {}
    for row in columns:
        by_target.setdefault(TableName(row.catalog, row.namespace, row.table_name).dotted, []).append(row)

    edges: dict[tuple[str, str], Edge] = {}
    skipped: set[str] = set()
    for row in tables:
        target = TableName(row.catalog, row.namespace, row.table_name)
        if (target.catalog, target.namespace) not in in_scope:
            report.ignored_rows += 1
            continue
        for name in split_names(row.input_tables):
            source = parse_table(name)
            if source is None or (source.catalog, source.namespace) not in in_scope:
                skipped.add(name)
                continue
            if source == target:
                continue  # never a self edge (the gold tables already leave these out)
            pairs = []
            for column in sorted(by_target.get(target.dotted, []), key=lambda c: c.column_name):
                parsed = [parse_column(name) for name in split_names(column.input_columns)]
                inputs = sorted({col for table, col in filter(None, parsed) if table == source})
                if inputs:
                    pairs.append(ColumnLineage(tuple(inputs), column.column_name, column.transformations or None))
            edge = Edge(source, target, tuple(pairs), row.last_dag_id or None, _description(row))
            edges[edge.key] = edge
    report.skipped_inputs = sorted(skipped)
    return [edges[key] for key in sorted(edges)], report


def _description(row: TableRow) -> str:
    details = [f"task {row.last_task_id}" if row.last_task_id else "",
               f"run {row.last_run_id}" if row.last_run_id else "",
               f"written {row.last_written_at}" if row.last_written_at else ""]
    return "; ".join([MARKER, *[d for d in details if d]])


def is_platform_edge(source: str | None, description: str | None) -> bool:
    return source == SOURCE and (description or "").startswith(MARKER)


def stale_edges(published: list[tuple[str, str]], latest: list[Edge]) -> list[tuple[str, str]]:
    """Platform-published edge keys that the latest lineage no longer contains (BR-7.2).

    ``published`` holds only edges carrying the platform marker. A published edge is stale
    when its target's latest write doesn't include its input, or when its target is no longer
    in the latest lineage at all.
    """
    current = {edge.key for edge in latest}
    return sorted({key for key in published if key not in current})
