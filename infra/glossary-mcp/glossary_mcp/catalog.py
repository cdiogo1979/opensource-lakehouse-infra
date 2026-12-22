"""OpenMetadata JSON -> the objects the glossary rules work on (pure, standard library only).

Shapes are OpenMetadata 2.1.1's, read live on 2026-12-21: tables with ``columns`` and ``tags``
(glossary labels have ``source: Glossary``), glossary terms with ``relatedTerms``
(``{relationType, term}``) and ``extension``, lineage with ``nodes`` and edges carrying
``lineageDetails.columnsLineage`` (``fromColumns``, ``toColumn``, ``function``) and, for views,
``sqlQuery``, and the latest table profile (``profile.profileSample``: a sample percentage).
"""

from __future__ import annotations

from dataclasses import dataclass, field

ICEBERG_METADATA = frozenset({"_file", "_pos"})  # BR-1, unit 2 Q1
STATUS_CLASSIFICATION = "LakehouseColumnStatus"
NOT_RELEVANT, OBSOLETE = f"{STATUS_CLASSIFICATION}.NotRelevant", f"{STATUS_CLASSIFICATION}.Obsolete"
LAYER_CLASSIFICATION = "LakehouseLayer"
LAYERS = ("Bronze", "Silver", "Gold")
LIFECYCLE_CLASSIFICATION = "LakehouseLifecycle"  # change request 2026-12-22 (GR-9, GR-10)
LIFECYCLES = ("Active", "EOL", "Obsolete")
RETIRED = frozenset({"EOL", "Obsolete"})  # BR-7b: left out of product-wide work unless asked
CERTIFIED = "Certification.Certified"
NOT_RELEVANT_PREFIX = "Not relevant:"

FAMILIES = (
    ("integer", ("TINYINT", "SMALLINT", "INT", "INTEGER", "BIGINT", "LARGEINT", "LONG", "SHORT", "BYTE")),
    ("decimal", ("DECIMAL", "NUMERIC", "NUMBER", "FLOAT", "DOUBLE", "REAL", "MONEY")),
    ("string", ("STRING", "VARCHAR", "CHAR", "TEXT", "MEDIUMTEXT", "LONGTEXT", "NVARCHAR", "UUID", "ENUM")),
    ("temporal", ("DATE", "DATETIME", "TIMESTAMP", "TIMESTAMPZ", "TIME", "INTERVAL")),
    ("boolean", ("BOOLEAN", "BOOL")),
)


def type_family(data_type: str | None) -> str:
    name = (data_type or "").upper()
    for family, names in FAMILIES:
        if name in names:
            return family
    return "other"


@dataclass(frozen=True)
class Label:
    fqn: str
    source: str  # Glossary or Classification

    def json(self) -> dict:
        return {"tagFQN": self.fqn, "source": self.source, "labelType": "Manual", "state": "Confirmed"}


def labels(raw: list | None) -> tuple[Label, ...]:
    return tuple(Label(t["tagFQN"], t.get("source") or "Classification") for t in raw or [] if t.get("tagFQN"))


@dataclass(frozen=True)
class Column:
    name: str
    index: int
    data_type: str
    description: str
    tags: tuple[Label, ...] = ()

    @property
    def family(self) -> str:
        return type_family(self.data_type)

    @property
    def counted(self) -> bool:
        return self.name not in ICEBERG_METADATA

    @property
    def terms(self) -> tuple[str, ...]:
        return tuple(t.fqn for t in self.tags if t.source == "Glossary")

    @property
    def status(self) -> str | None:
        found = [t.fqn for t in self.tags if t.fqn in (NOT_RELEVANT, OBSOLETE)]
        return found[0] if len(found) == 1 else ("invalid" if found else None)

    @property
    def state(self) -> str:
        """BR-2: mapped, not_relevant, obsolete, unmapped, or invalid."""
        terms, status = self.terms, self.status
        if len(terms) > 1 or status == "invalid":
            return "invalid"
        if status == OBSOLETE:
            return "obsolete"  # may keep its term (GR-5 exception)
        if status == NOT_RELEVANT:
            return "invalid" if terms else "not_relevant"
        return "mapped" if terms else "unmapped"

    @property
    def term(self) -> str | None:
        terms = self.terms
        return terms[0] if len(terms) == 1 else None


@dataclass(frozen=True)
class Table:
    fqn: str
    id: str
    version: float
    kind: str  # tableType as OpenMetadata gives it (Iceberg, Regular, View, MaterializedView, ...)
    columns: tuple[Column, ...]
    tags: tuple[Label, ...] = ()
    certification: str | None = None
    certification_expiry: int | None = None  # epoch milliseconds
    description: str = ""  # the table's own description (GR-9 onboarding)

    @property
    def name(self) -> str:
        return self.fqn.rsplit(".", 1)[-1]

    @property
    def environment(self) -> str | None:
        return _tag_value(self.tags, "LakehouseEnvironment")

    @property
    def product(self) -> str | None:
        return _tag_value(self.tags, "LakehouseProduct")

    @property
    def layer(self) -> str | None:
        return _tag_value(self.tags, LAYER_CLASSIFICATION)

    @property
    def lifecycle(self) -> str | None:
        return _tag_value(self.tags, LIFECYCLE_CLASSIFICATION)

    @property
    def retired(self) -> bool:
        """BR-7b: EOL or Obsolete; a table without a lifecycle counts as Active (GR-10)."""
        return self.lifecycle in RETIRED

    @property
    def onboarded(self) -> bool:
        """BR-7a: a layer, a lifecycle and a description that is not blank."""
        return bool(self.layer and self.lifecycle and self.description.strip())

    @property
    def onboarding_missing(self) -> tuple[str, ...]:
        """BR-7a: which of layer, lifecycle and description are not set."""
        return tuple(name for name, value in (("layer", self.layer), ("lifecycle", self.lifecycle),
                                              ("description", self.description.strip())) if not value)

    @property
    def entity_terms(self) -> tuple[str, ...]:
        return tuple(t.fqn for t in self.tags if t.source == "Glossary")

    @property
    def is_view(self) -> bool:
        return self.kind in ("View", "MaterializedView", "SecureView")

    def column(self, name: str) -> Column | None:
        return next((c for c in self.columns if c.name == name), None)


def _tag_value(tags: tuple[Label, ...], classification: str) -> str | None:
    return next((t.fqn.split(".", 1)[1] for t in tags if t.fqn.startswith(classification + ".")), None)


def table_from_json(raw: dict) -> Table:
    certification = raw.get("certification") or {}
    tag = (certification.get("tagLabel") or {}).get("tagFQN")
    columns = tuple(Column(c["name"], i, c.get("dataType") or "", c.get("description") or "", labels(c.get("tags")))
                    for i, c in enumerate(raw.get("columns") or []))
    return Table(raw["fullyQualifiedName"], raw.get("id", ""), float(raw.get("version") or 0), raw.get("tableType") or "",
                 columns, labels(raw.get("tags")), tag, certification.get("expiryDate"), raw.get("description") or "")


@dataclass(frozen=True)
class Term:
    fqn: str
    id: str
    version: float
    description: str
    term_type: str | None = None
    core_of: str | None = None
    aggregation: str | None = None
    formula: str | None = None
    allowed_values: str | None = None
    relations: tuple[tuple[str, str], ...] = ()  # (relation type, other term FQN)
    status: str = "Approved"

    @property
    def glossary(self) -> str:
        return self.fqn.split(".", 1)[0]

    @property
    def name(self) -> str:
        return self.fqn.rsplit(".", 1)[-1]

    @property
    def deprecated(self) -> bool:
        return self.status == "Deprecated"

    def related(self, relation: str) -> tuple[str, ...]:
        return tuple(other for kind, other in self.relations if kind == relation)


def _single(value) -> str | None:
    if isinstance(value, list):
        return value[0] if value else None
    return value or None


def term_from_json(raw: dict) -> Term:
    extension = raw.get("extension") or {}
    relations = tuple((r.get("relationType") or "relatedTo", (r.get("term") or {}).get("fullyQualifiedName", ""))
                      for r in raw.get("relatedTerms") or [] if isinstance(r, dict))
    return Term(raw["fullyQualifiedName"], raw.get("id", ""), float(raw.get("version") or 0), raw.get("description") or "",
                _single(extension.get("termType")), _single(extension.get("coreOf")), _single(extension.get("defaultAggregation")),
                extension.get("formula"), extension.get("allowedValues"), relations, raw.get("entityStatus") or "Approved")


@dataclass(frozen=True)
class ColumnProfile:
    values: float | None = None
    null_proportion: float | None = None
    distinct: float | None = None
    distinct_proportion: float | None = None
    duplicates: float | None = None
    minimum: object = None
    maximum: object = None
    mean: float | None = None


@dataclass(frozen=True)
class Profile:
    row_count: float | None
    sample_percent: float | None  # None: the whole table
    columns: dict[str, ColumnProfile] = field(default_factory=dict)

    @property
    def sampled(self) -> bool:
        return self.sample_percent is not None and self.sample_percent < 100


def profile_from_json(raw: dict | None) -> Profile | None:
    if not raw or not raw.get("profile"):
        return None
    table = raw["profile"]
    sample = table.get("profileSample") if table.get("profileSampleType", "PERCENTAGE") == "PERCENTAGE" else None
    columns = {}
    for column in raw.get("columns") or []:
        p = column.get("profile")
        if p:
            columns[column["name"]] = ColumnProfile(p.get("valuesCount"), p.get("nullProportion"), p.get("distinctCount"),
                                                    p.get("distinctProportion"), p.get("duplicateCount"), p.get("min"), p.get("max"), p.get("mean"))
    return Profile(table.get("rowCount"), sample, columns)


@dataclass(frozen=True)
class Sample:
    columns: tuple[str, ...]
    rows: tuple[tuple, ...]

    def values(self, names: tuple[str, ...]) -> list[tuple] | None:
        if any(n not in self.columns for n in names):
            return None
        index = [self.columns.index(n) for n in names]
        return [tuple(row[i] for i in index) for row in self.rows]


def sample_from_json(raw: dict | None) -> Sample | None:
    data = (raw or {}).get("sampleData") or {}
    if not data.get("columns"):
        return None
    return Sample(tuple(data["columns"]), tuple(tuple(r) for r in data.get("rows") or []))


@dataclass(frozen=True)
class Edge:
    """One column edge: ``from_columns`` (column FQNs) feed ``to_column``."""

    from_columns: tuple[str, ...]
    to_column: str
    function: str | None
    source: str  # SparkLineage, ViewLineage, ...
    sql: str | None = None

    @property
    def to_table(self) -> str:
        return self.to_column.rsplit(".", 1)[0]

    @property
    def from_tables(self) -> tuple[str, ...]:
        return tuple(sorted({c.rsplit(".", 1)[0] for c in self.from_columns}))

    @property
    def value_edge(self) -> bool:
        """Spark INDIRECT edges (filters, joins) carry no values (BR-9)."""
        return not (self.function or "").upper().startswith("INDIRECT")


def edges_from_lineage(raw: dict) -> list[Edge]:
    edges = []
    for edge in (raw.get("upstreamEdges") or []) + (raw.get("downstreamEdges") or []):
        details = edge.get("lineageDetails") or {}
        source = details.get("source") or ("SparkLineage" if details.get("pipeline") else "ViewLineage" if details.get("sqlQuery") else "")
        for column in details.get("columnsLineage") or []:
            if column.get("toColumn") and column.get("fromColumns"):
                edges.append(Edge(tuple(column["fromColumns"]), column["toColumn"], column.get("function"), source, details.get("sqlQuery")))
    unique = {(e.from_columns, e.to_column): e for e in edges}
    return [unique[k] for k in sorted(unique)]


@dataclass(frozen=True)
class Caller:
    name: str
    teams: frozenset[str] = frozenset()

    def owns(self, product: str) -> bool:
        return f"{product}-owner" in self.teams


def caller_from_json(raw: dict) -> Caller:
    return Caller(raw.get("name", ""), frozenset(t["name"] for t in raw.get("teams") or [] if t.get("name")))
