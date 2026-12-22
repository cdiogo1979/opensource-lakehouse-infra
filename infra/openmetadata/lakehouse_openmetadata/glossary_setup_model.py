"""Glossary setup, pure part (intent 20261221-openmetadata-glossary-stewardship, unit 1, SR-1 to SR-8).

The OpenMetadata objects the glossary rules need (GR-1, GR-2, GR-3, GR-9, GR-10):

- relation types between glossary terms, each with its inverse (E1), in the system setting
  ``glossaryTermRelationSettings`` next to OpenMetadata's built-in ones;
- custom properties on ``glossaryTerm`` (E2): ``termType``, ``coreOf`` (values: the product
  names), ``defaultAggregation``, ``formula``, ``allowedValues``;
- classifications ``LakehouseColumnStatus`` (columns), ``LakehouseLayer`` and ``LakehouseLifecycle``
  (tables; the lifecycle from the change request of 2026-12-22) (E3);
- the tag ``Certification.Certified`` in OpenMetadata's own ``Certification`` classification, the
  one certification level (GR-8, unit 2 clarification C1); the classification itself is not ours;
- a deprecation step in OpenMetadata's ``GlossaryTermApprovalWorkflow`` (SR-10, change request of
  2026-12-22): a term with a ``replacedBy`` relation is set to ``Deprecated`` by the workflow, the
  only writer of a term's status (trial T-9). Its nodes are named ``Lakehouse...``; the rest of the
  workflow is left as read.

Everything the platform makes carries ``MANAGED`` at the start of its description; nothing else
is changed or removed (SR-2). An enum value still used by a term stays (SR-4); tags are never
removed. Nothing here does I/O; ``glossary_setup.py`` reads and writes OpenMetadata.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

from .access_model import MANAGED

RELATION_SETTING = "glossaryTermRelationSettings"
IRI_BASE = "https://lakehouse.local/ontology/"
TERM_TYPE = "glossaryTerm"


# E1 Relation types ----------------------------------------------------------------------------
@dataclass(frozen=True)
class RelationType:
    name: str
    display: str
    meaning: str
    inverse: str
    cardinality: str
    functional: bool
    color: str

    def setting(self) -> dict:
        """The entry as OpenMetadata 2.1.1 stores it in ``relationTypes``."""
        return {
            "name": self.name, "displayName": self.display, "description": f"{MANAGED}: {self.meaning}",
            "inverseRelation": self.inverse, "rdfPredicate": IRI_BASE + self.name, "domain": [], "range": [],
            "cardinality": self.cardinality, "isSymmetric": False, "isTransitive": False,
            "isFunctional": self.functional, "isInverseFunctional": False, "isReflexive": False,
            "isIrreflexive": True, "isAsymmetric": True, "isCrossGlossaryAllowed": True,
            "category": "associative", "isSystemDefined": False, "color": self.color,
        }


RELATION_TYPES = (
    RelationType("identifies", "Identifies", "this identifier term identifies an entity term (GR-1).",
                 "identifiedBy", "MANY_TO_ONE", True, "#027a48"),
    RelationType("identifiedBy", "Identified By", "this entity term is identified by an identifier term (GR-1).",
                 "identifies", "ONE_TO_MANY", False, "#027a48"),
    RelationType("measureOf", "Measure Of", "this measure or metric term belongs to an entity term, its home entity (GR-1).",
                 "hasMeasure", "MANY_TO_ONE", True, "#b54708"),
    RelationType("hasMeasure", "Has Measure", "this entity term is the home entity of a measure or metric term (GR-1).",
                 "measureOf", "ONE_TO_MANY", False, "#b54708"),
    RelationType("replacedBy", "Replaced By", "this deprecated term is replaced by another term; a split has several (GR-1).",
                 "replaces", "MANY_TO_MANY", False, "#c01048"),
    RelationType("replaces", "Replaces", "this term replaces a deprecated term (GR-1).",
                 "replacedBy", "MANY_TO_MANY", False, "#c01048"),
)


# E2 Custom properties on glossaryTerm ----------------------------------------------------------
TERM_TYPES = ("entity", "identifier", "attribute", "code", "measure", "metric", "technical")
AGGREGATIONS = ("sum", "average", "min", "max", "count", "countDistinct", "none")


@dataclass(frozen=True)
class PropertySpec:
    name: str
    display: str
    meaning: str
    type_name: str                       # an OpenMetadata field type: enum, string, markdown
    values: tuple[str, ...] | None = None  # enum only

    @property
    def description(self) -> str:
        return f"{MANAGED}: {self.meaning}"


def term_properties(product_names) -> tuple[PropertySpec, ...]:
    return (
        PropertySpec("termType", "Term type", "the kind of term (GR-1): entity, identifier, attribute, code, measure, metric or technical.",
                     "enum", TERM_TYPES),
        PropertySpec("coreOf", "Core of product", "the product whose core term this is (GR-2). A label: change the term only when that product's owner asks.",
                     "enum", tuple(sorted(set(product_names)))),
        PropertySpec("defaultAggregation", "Default aggregation", "how a measure term adds up (GR-1); none: it must not be added up (balances, rates).",
                     "enum", AGGREGATIONS),
        PropertySpec("formula", "Formula", "a metric term's formula over term names (GR-1).", "string"),
        PropertySpec("allowedValues", "Allowed values", "a code term's values, one `code: meaning` per line (GR-1).", "markdown"),
    )


# E3 Classifications ----------------------------------------------------------------------------
@dataclass(frozen=True)
class ClassificationSpec:
    name: str
    meaning: str
    tags: tuple[tuple[str, str], ...]  # (name, meaning)
    owned: bool = True  # False: OpenMetadata's classification; only the tags are added

    @property
    def description(self) -> str:
        return f"{MANAGED}: {self.meaning}"


COLUMN_STATUS = "LakehouseColumnStatus"
LAYER = "LakehouseLayer"
LIFECYCLE = "LakehouseLifecycle"
CERTIFICATION = "Certification"
CERTIFIED_TAG = f"{CERTIFICATION}.Certified"
CLASSIFICATIONS = (
    ClassificationSpec(COLUMN_STATUS, "a column without a glossary term that is counted as covered (GR-3).", (
        ("NotRelevant", "the column needs no term; its description gives the reason as `Not relevant: <reason>`."),
        ("Obsolete", "the column is kept for compatibility; it may share a term with its replacement (GR-5)."),
    )),
    ClassificationSpec(LAYER, "the table's layer, confirmed by the product owner (GR-9); independent of certification.", (
        ("Bronze", "raw data as it arrives."),
        ("Silver", "cleaned and conformed data."),
        ("Gold", "data shaped for use: entities, facts and aggregates."),
    )),
    ClassificationSpec(LIFECYCLE, "the table's lifecycle, stated by the product owner (GR-9); the work improves Active "
                                  "tables, EOL and Obsolete tables are left out unless named (GR-10).", (
        ("Active", "the table is in use; its quality is improved."),
        ("EOL", "the table is being retired: still served, no new work."),
        ("Obsolete", "the table is no longer used."),
    )),
    ClassificationSpec(CERTIFICATION, "OpenMetadata's certification.", (
        ("Certified", "the table meets the glossary rules: coverage of at least 90%, one live term per column, "
                      "and its entity term holds (GR-8). Set and removed by glossary-certify."),
    ), owned=False),
)


@dataclass(frozen=True)
class Setup:
    relation_types: tuple[RelationType, ...]
    properties: tuple[PropertySpec, ...]
    classifications: tuple[ClassificationSpec, ...]


def desired_setup(product_names) -> Setup:
    return Setup(RELATION_TYPES, term_properties(product_names), CLASSIFICATIONS)


# E4 Deprecation step in the approval workflow (SR-10) -------------------------------------------
WORKFLOW = "GlossaryTermApprovalWorkflow"
WORKFLOW_PATH = "/v1/governance/workflowDefinitions"
WORKFLOW_KEYS = ("name", "displayName", "description", "trigger", "nodes", "edges", "config")  # what a PUT takes
STEP_PREFIX = "Lakehouse"
CHECK_NODE = f"{STEP_PREFIX}CheckIfGlossaryTermIsReplaced"
SET_NODE = f"{STEP_PREFIX}SetGlossaryTermStatusToDeprecated"
END_NODE = f"{STEP_PREFIX}DeprecatedEnd"
REPLACED_RULE = '{"and":[{"some":[{"var":"relatedTerms"},{"==":[{"var":"relationType"},"replacedBy"]}]}]}'
# Every node needs its inputs mapped, or the workflow fails on it (trial T-9's first run).
STEP_NODES = (
    {"type": "automatedTask", "subType": "checkEntityAttributesTask", "name": CHECK_NODE,
     "displayName": "Check if Glossary Term is replaced (lakehouse)", "config": {"rules": REPLACED_RULE},
     "input": ["relatedEntity"], "inputNamespaceMap": {"relatedEntity": "global"}, "branches": ["true", "false"]},
    {"type": "automatedTask", "subType": "setEntityAttributeTask", "name": SET_NODE,
     "displayName": "Set Status to 'Deprecated' (lakehouse)", "config": {"fieldName": "status", "fieldValue": "Deprecated"},
     "input": ["relatedEntity", "updatedBy"], "inputNamespaceMap": {"relatedEntity": "global", "updatedBy": "global"}, "output": []},
    {"type": "endEvent", "subType": "endEvent", "name": END_NODE, "displayName": "Glossary Term Status: Deprecated"},
)


def _ours(name: str) -> bool:
    return name.startswith(STEP_PREFIX)


def without_step(nodes: list[dict], edges: list[dict]) -> tuple[list[dict], list[dict]]:
    """The workflow as OpenMetadata made it: our nodes gone, the start event's edge back where it was."""
    after_check = next((e["to"] for e in edges if e["from"] == CHECK_NODE and e.get("condition") == "false"), None)
    start_edge_into_check = next((e for e in edges if e["to"] == CHECK_NODE), None)
    kept = []
    for edge in edges:
        if edge is start_edge_into_check and after_check is not None:
            kept.append({"from": edge["from"], "to": after_check})
        elif not _ours(edge["from"]) and not _ours(edge["to"]):
            kept.append(edge)
    return [n for n in nodes if not _ours(n["name"])], kept


def with_step(workflow: dict) -> dict | str:
    """The workflow's nodes and edges with the step right after the start event, or why it cannot be added."""
    nodes, edges = without_step(list(workflow.get("nodes") or ()), list(workflow.get("edges") or ()))
    starts = [n["name"] for n in nodes if n.get("type") == "startEvent"]
    if len(starts) != 1:
        return f"{len(starts)} start events, wanted 1"
    out = [e for e in edges if e["from"] == starts[0]]
    if len(out) != 1 or out[0].get("condition"):
        return f"the start event has {len(out)} edges, wanted 1"
    first = out[0]["to"]
    new_edges = [{"from": starts[0], "to": CHECK_NODE} if e is out[0] else e for e in edges]
    new_edges += [{"from": CHECK_NODE, "to": first, "condition": "false"},
                  {"from": CHECK_NODE, "to": SET_NODE, "condition": "true"},
                  {"from": SET_NODE, "to": END_NODE}]
    return {"nodes": nodes + [dict(n) for n in STEP_NODES], "edges": new_edges}


def _edge_set(edges) -> set[tuple]:
    return {(e["from"], e["to"], e.get("condition") or "") for e in edges}


def workflow_change(workflow: dict | None) -> SetupChange | None:
    """SR-10: create or update the step, a conflict when the workflow is missing or not as expected, else nothing."""
    if workflow is None:
        return SetupChange("workflow_step", WORKFLOW, "conflict", "missing; OpenMetadata should have it")
    wanted = with_step(workflow)
    if isinstance(wanted, str):
        return SetupChange("workflow_step", WORKFLOW, "conflict", wanted)
    have_nodes = {n["name"]: n for n in workflow.get("nodes") or ()}
    if not any(_ours(name) for name in have_nodes):
        return SetupChange("workflow_step", WORKFLOW, "create", "deprecate terms with a replacedBy relation")
    same_nodes = all({k: have_nodes.get(n["name"], {}).get(k) for k in n} == n for n in STEP_NODES) \
        and sum(_ours(name) for name in have_nodes) == len(STEP_NODES)
    if same_nodes and _edge_set(workflow.get("edges") or ()) == _edge_set(wanted["edges"]):
        return None
    return SetupChange("workflow_step", WORKFLOW, "update")


def workflow_body(workflow: dict) -> dict:
    """The body of ``PUT /v1/governance/workflowDefinitions``: the workflow as read, with the step."""
    wanted = with_step(workflow)
    assert not isinstance(wanted, str), wanted
    return {**{k: workflow[k] for k in WORKFLOW_KEYS if k in workflow}, **wanted}


# Current state, as read from OpenMetadata --------------------------------------------------------
@dataclass(frozen=True)
class CurrentProperty:
    type_name: str
    description: str
    values: tuple[str, ...] | None = None

    @property
    def managed(self) -> bool:
        return self.description.startswith(MANAGED)


@dataclass(frozen=True)
class CurrentClassification:
    description: str
    mutually_exclusive: bool
    tags: frozenset[str] = frozenset()

    @property
    def managed(self) -> bool:
        return self.description.startswith(MANAGED)


@dataclass(frozen=True)
class Current:
    relation_types: tuple[dict, ...]  # the setting's ``relationTypes`` as read, in order
    properties: dict[str, CurrentProperty] = field(default_factory=dict)
    classifications: dict[str, CurrentClassification] = field(default_factory=dict)
    workflow: dict | None = None  # GlossaryTermApprovalWorkflow as read; None when it is missing


def _managed(entry: dict) -> bool:
    return not entry.get("isSystemDefined") and (entry.get("description") or "").startswith(MANAGED)


def property_from_type(entry: dict) -> CurrentProperty:
    """A ``customProperties`` entry of ``/v1/metadata/types/name/glossaryTerm`` as the model reads it."""
    config = (entry.get("customPropertyConfig") or {}).get("config")
    values = tuple(config.get("values") or ()) if isinstance(config, dict) and "values" in config else None
    return CurrentProperty((entry.get("propertyType") or {}).get("name", ""), entry.get("description") or "", values)


def property_body(spec: PropertySpec, values: tuple[str, ...] | None, type_id: str) -> dict:
    """The body of ``PUT /v1/metadata/types/{id}`` (add or update one property)."""
    body: dict[str, object] = {"name": spec.name, "displayName": spec.display, "description": spec.description,
                               "propertyType": {"id": type_id, "type": "type"}}
    if spec.type_name == "enum":
        body["customPropertyConfig"] = {"config": {"values": list(values or ()), "multiSelect": False}}
    return body


# Plan --------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class SetupChange:
    kind: str    # relation_type, property, classification, tag, workflow_step
    name: str
    action: str  # create, update, keep, conflict
    detail: str = ""


SETUP_WRITES = ("create", "update")


def _same_relation(have: dict, relation: RelationType) -> bool:
    """Every field the platform sets is as wanted. OpenMetadata adds fields of its own (``sourceMax``,
    ``targetMax`` from the cardinality), which are not compared."""
    return all(have.get(key) == value for key, value in relation.setting().items())


def merge_relation_types(current: tuple[dict, ...], desired: tuple[RelationType, ...]) -> list[dict]:
    """The setting's new list: every entry as read, managed ones replaced, missing managed ones added (SR-2, SR-8)."""
    wanted = {t.name: t.setting() for t in desired}
    merged = [wanted[e["name"]] if e.get("name") in wanted and _managed(e) else e for e in current]
    present = {e.get("name") for e in current}
    return merged + [wanted[t.name] for t in desired if t.name not in present]


def target_values(spec: PropertySpec, have: CurrentProperty | None, used: dict[tuple[str, str], int]) -> tuple[str, ...] | None:
    """Enum values after the run: the desired ones, then values no longer wanted but still used (SR-4, SR-5)."""
    if spec.type_name != "enum":
        return None
    wanted = tuple(spec.values or ())
    kept = tuple(v for v in (have.values or ()) if v not in wanted and used.get((spec.name, v), 0)) if have else ()
    return wanted + kept


def plan_setup(desired: Setup, current: Current, used: dict[tuple[str, str], int] | None = None) -> list[SetupChange]:
    """What a run changes. ``used`` counts terms per (property, value); values missing from it count as unused."""
    used = used or {}
    changes: list[SetupChange] = []
    by_name = {e.get("name"): e for e in current.relation_types}
    for relation in desired.relation_types:
        have = by_name.get(relation.name)
        if have is None:
            changes.append(SetupChange("relation_type", relation.name, "create"))
        elif not _managed(have):
            changes.append(SetupChange("relation_type", relation.name, "conflict", "exists and is not managed"))
        elif not _same_relation(have, relation):
            changes.append(SetupChange("relation_type", relation.name, "update"))
    for spec in desired.properties:
        have = current.properties.get(spec.name)
        if have is None:
            changes.append(SetupChange("property", spec.name, "create"))
            continue
        if not have.managed:
            changes.append(SetupChange("property", spec.name, "conflict", "exists and is not managed"))
            continue
        if have.type_name != spec.type_name:
            changes.append(SetupChange("property", spec.name, "conflict", f"type {have.type_name}, wanted {spec.type_name}"))
            continue
        values = target_values(spec, have, used)
        # OpenMetadata stores enum values sorted: compare them as sets.
        if have.description != spec.description or (values is not None and set(values) != set(have.values or ())):
            added = [v for v in values or () if v not in (have.values or ())]
            removed = [v for v in have.values or () if v not in (values or ())]
            detail = "; ".join(part for part in (added and f"add {', '.join(added)}", removed and f"remove {', '.join(removed)}") if part)
            changes.append(SetupChange("property", spec.name, "update", detail))
        for value in (values or ())[len(spec.values or ()):]:
            changes.append(SetupChange("property", spec.name, "keep", f"value {value}: {used[(spec.name, value)]} term(s) use it"))
    for spec in desired.classifications:
        have = current.classifications.get(spec.name)
        if not spec.owned:
            if have is None:
                changes.append(SetupChange("classification", spec.name, "conflict", "missing; OpenMetadata should have it"))
                continue
            changes += [SetupChange("tag", f"{spec.name}.{tag}", "create") for tag, _ in spec.tags if tag not in have.tags]
            continue
        if have is not None and not have.managed:
            changes.append(SetupChange("classification", spec.name, "conflict", "exists and is not managed"))
            continue
        if have is None:
            changes.append(SetupChange("classification", spec.name, "create"))
        elif not have.mutually_exclusive or have.description != spec.description:
            changes.append(SetupChange("classification", spec.name, "update"))
        for tag, _ in spec.tags:
            if have is None or tag not in have.tags:
                changes.append(SetupChange("tag", f"{spec.name}.{tag}", "create"))
    step = workflow_change(current.workflow)
    if step is not None:
        changes.append(step)
    return changes


def removed_values(desired: Setup, current: Current) -> list[tuple[str, str]]:
    """(property, value) pairs a run would drop if no term used them: only then must the terms be counted."""
    pairs = []
    for spec in desired.properties:
        have = current.properties.get(spec.name)
        if spec.type_name == "enum" and have is not None and have.managed and have.type_name == "enum":
            pairs += [(spec.name, v) for v in have.values or () if v not in (spec.values or ())]
    return pairs


def apply_setup(current: Current, changes: list[SetupChange], desired: Setup, used: dict[tuple[str, str], int] | None = None) -> Current:
    """The state OpenMetadata holds after the writes of ``changes`` (the model of ``glossary_setup.apply``)."""
    used = used or {}
    writes = {(c.kind, c.name) for c in changes if c.action in SETUP_WRITES}
    relation_types = tuple(merge_relation_types(current.relation_types, desired.relation_types)) \
        if any(kind == "relation_type" for kind, _ in writes) else current.relation_types
    properties = dict(current.properties)
    for spec in desired.properties:
        if ("property", spec.name) in writes:
            properties[spec.name] = CurrentProperty(spec.type_name, spec.description, target_values(spec, current.properties.get(spec.name), used))
    classifications = dict(current.classifications)
    for spec in desired.classifications:
        if ("classification", spec.name) in writes:
            have = classifications.get(spec.name)
            classifications[spec.name] = CurrentClassification(spec.description, True, have.tags if have else frozenset())
        added = {tag for tag, _ in spec.tags if ("tag", f"{spec.name}.{tag}") in writes}
        if added:
            classifications[spec.name] = replace(classifications[spec.name], tags=classifications[spec.name].tags | added)
    workflow = current.workflow
    if ("workflow_step", WORKFLOW) in writes and workflow is not None:
        workflow = {**workflow, **workflow_body(workflow)}
    return Current(relation_types, properties, classifications, workflow)


def change_line(change: SetupChange) -> str:
    return f"{change.action} glossary {change.kind.replace('_', ' ')} {change.name}" + (f" ({change.detail})" if change.detail else "")


def status_line(current: Current) -> str:
    """``openmetadata-status``: what is missing or in conflict, ignoring which products ``coreOf`` lists."""
    core = current.properties.get("coreOf")
    products = core.values if core is not None and core.managed and core.values else ()
    changes = plan_setup(desired_setup(products), current, {("coreOf", v): 1 for v in products})
    missing = [c for c in changes if c.action in SETUP_WRITES]
    conflicts = [c for c in changes if c.action == "conflict"]
    if not missing and not conflicts:
        return "Glossary setup: ok (relation types, term properties, column status, layer, lifecycle and certified tags, deprecation step)"
    parts = []
    if missing:
        parts.append(f"{len(missing)} item(s) to create or update at the next access sync")
    if conflicts:
        parts.append("conflicts: " + ", ".join(c.name for c in conflicts))
    return "Glossary setup: " + "; ".join(parts)
