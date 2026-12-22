"""Glossary setup model (unit 1, SR-1 to SR-8): examples and properties (PBT-02, PBT-03, PBT-07)."""

from __future__ import annotations

from hypothesis import given, strategies as st

from om_strategies import APPROVAL_WORKFLOW  # also puts infra/openmetadata on the path
from lakehouse_openmetadata import glossary_setup_model as gsm
from lakehouse_openmetadata.access_model import MANAGED

BUILT_IN = tuple({"name": n, "description": f"Built-in {n}.", "isSystemDefined": True, "cardinality": "MANY_TO_MANY"}
                 for n in ("relatedTo", "synonym", "antonym", "broader", "narrower", "partOf", "hasPart",
                           "calculatedFrom", "usedToCalculate", "seeAlso"))
# OpenMetadata ships its Certification classification (system, Bronze, Silver, Gold; read live 2026-12-21).
SHIPPED = {gsm.CERTIFICATION: gsm.CurrentClassification("Certification.", True, frozenset({"Bronze", "Silver", "Gold"}))}
EMPTY = gsm.Current(BUILT_IN, {}, SHIPPED, APPROVAL_WORKFLOW)
PRODUCTS = ("audit", "default")


def run(desired: gsm.Setup, current: gsm.Current, used=None) -> gsm.Current:
    return gsm.apply_setup(current, gsm.plan_setup(desired, current, used), desired, used)


def writes(changes):
    return [c for c in changes if c.action in gsm.SETUP_WRITES]


# Examples -------------------------------------------------------------------------------------
def test_fresh_install_creates_everything_then_nothing():
    desired = gsm.desired_setup(PRODUCTS)
    changes = gsm.plan_setup(desired, EMPTY)
    assert {(c.kind, c.action) for c in changes} == {("relation_type", "create"), ("property", "create"),
                                                       ("classification", "create"), ("tag", "create"), ("workflow_step", "create")}
    assert len(writes(changes)) == 6 + 5 + 3 + 8 + 1 + 1
    after = run(desired, EMPTY)
    assert gsm.plan_setup(desired, after) == []
    assert after.relation_types[:10] == BUILT_IN
    assert after.properties["coreOf"].values == PRODUCTS
    assert after.properties["termType"].values == gsm.TERM_TYPES
    assert after.properties["formula"].values is None
    assert after.classifications[gsm.LAYER].tags == {"Bronze", "Silver", "Gold"}
    assert after.classifications[gsm.LIFECYCLE] == gsm.CurrentClassification(
        gsm.CLASSIFICATIONS[2].description, True, frozenset({"Active", "EOL", "Obsolete"}))
    assert after.classifications[gsm.CERTIFICATION] == gsm.CurrentClassification("Certification.", True,
                                                                                  frozenset({"Bronze", "Silver", "Gold", "Certified"}))


def test_hand_made_objects_of_the_same_name_are_conflicts_and_kept():
    hand = {"name": "identifies", "description": "Mine."}
    current = gsm.Current(BUILT_IN + (hand,), {"formula": gsm.CurrentProperty("string", "Mine.")},
                          {**SHIPPED, gsm.LAYER: gsm.CurrentClassification("Mine.", False, frozenset({"Raw"}))}, APPROVAL_WORKFLOW)
    desired = gsm.desired_setup(PRODUCTS)
    changes = gsm.plan_setup(desired, current)
    conflicts = {(c.kind, c.name) for c in changes if c.action == "conflict"}
    assert conflicts == {("relation_type", "identifies"), ("property", "formula"), ("classification", gsm.LAYER)}
    after = run(desired, current)
    assert hand in after.relation_types and after.properties["formula"].description == "Mine."
    assert after.classifications[gsm.LAYER].tags == {"Raw"}
    assert not any(c.kind == "tag" and c.name.startswith(gsm.LAYER) for c in changes)


def test_a_managed_property_of_another_type_is_a_conflict():
    current = run(gsm.desired_setup(PRODUCTS), EMPTY)
    current = gsm.Current(current.relation_types, {**current.properties, "formula": gsm.CurrentProperty("markdown", f"{MANAGED}: old.")},
                          current.classifications)
    changes = gsm.plan_setup(gsm.desired_setup(PRODUCTS), current)
    assert [c for c in changes if c.name == "formula"] == [gsm.SetupChange("property", "formula", "conflict", "type markdown, wanted string")]


def test_a_removed_products_core_value_goes_only_when_unused():
    current = run(gsm.desired_setup(("audit", "default", "old")), EMPTY)
    desired = gsm.desired_setup(PRODUCTS)
    assert gsm.removed_values(desired, current) == [("coreOf", "old")]
    unused = gsm.plan_setup(desired, current)
    assert [(c.action, c.detail) for c in unused] == [("update", "remove old")]
    assert run(desired, current).properties["coreOf"].values == PRODUCTS
    used = {("coreOf", "old"): 3}
    kept = gsm.plan_setup(desired, current, used)
    assert [(c.action, c.detail) for c in kept] == [("keep", "value old: 3 term(s) use it")]
    assert run(desired, current, used).properties["coreOf"].values == ("audit", "default", "old")


def test_a_new_product_adds_its_core_value():
    current = run(gsm.desired_setup(PRODUCTS), EMPTY)
    changes = gsm.plan_setup(gsm.desired_setup(PRODUCTS + ("tpch",)), current)
    assert changes == [gsm.SetupChange("property", "coreOf", "update", "add tpch")]


def test_a_changed_managed_relation_type_is_updated_in_place():
    current = run(gsm.desired_setup(PRODUCTS), EMPTY)
    edited = tuple({**e, "color": "#000000"} if e["name"] == "replaces" else e for e in current.relation_types)
    changes = gsm.plan_setup(gsm.desired_setup(PRODUCTS), gsm.Current(edited, current.properties, current.classifications, current.workflow))
    assert changes == [gsm.SetupChange("relation_type", "replaces", "update")]
    merged = gsm.merge_relation_types(edited, gsm.RELATION_TYPES)
    assert [e["name"] for e in merged] == [e["name"] for e in edited]
    assert next(e for e in merged if e["name"] == "replaces")["color"] == "#c01048"


def test_property_body_and_read_back():
    spec = gsm.term_properties(PRODUCTS)[1]
    body = gsm.property_body(spec, spec.values, "enum-id")
    assert body["customPropertyConfig"] == {"config": {"values": ["audit", "default"], "multiSelect": False}}
    assert "customPropertyConfig" not in gsm.property_body(gsm.term_properties(())[3], None, "string-id")


def test_certification_missing_is_a_conflict_and_never_created():
    changes = gsm.plan_setup(gsm.desired_setup(PRODUCTS), gsm.Current(BUILT_IN))
    assert gsm.SetupChange("classification", gsm.CERTIFICATION, "conflict", "missing; OpenMetadata should have it") in changes
    assert not any(c.name.startswith(gsm.CERTIFICATION) and c.action in gsm.SETUP_WRITES for c in changes)


def test_status_line():
    assert gsm.status_line(EMPTY).startswith("Glossary setup: 24 item(s)")
    done = run(gsm.desired_setup(PRODUCTS), EMPTY)
    assert gsm.status_line(done) == "Glossary setup: ok (relation types, term properties, column status, layer, lifecycle and certified tags, deprecation step)"
    hand = gsm.Current(done.relation_types, {**done.properties, "formula": gsm.CurrentProperty("string", "Mine.")}, done.classifications, done.workflow)
    assert gsm.status_line(hand) == "Glossary setup: conflicts: formula"


# Properties -----------------------------------------------------------------------------------
product_names = st.lists(st.sampled_from(("audit", "default", "tpch", "sales", "old")), unique=True, max_size=5)
foreign_types = st.lists(st.builds(lambda n, d: {"name": n, "description": d},
                                   st.sampled_from(("seeAlso2", "identifies", "custom", "replaces", "mine")),
                                   st.sampled_from(("Mine.", "", f"{MANAGED}: stale."))), max_size=4, unique_by=lambda e: e["name"])


@st.composite
def current_states(draw):
    """Any mix of a previous run, hand-made objects and managed objects gone stale."""
    previous = draw(product_names)
    base = run(gsm.desired_setup(previous), EMPTY) if draw(st.booleans()) else EMPTY
    extra = tuple(e for e in draw(foreign_types) if e["name"] not in {r["name"] for r in base.relation_types})
    properties = dict(base.properties)
    for name in draw(st.lists(st.sampled_from(("termType", "coreOf", "formula", "allowedValues", "other")), unique=True, max_size=3)):
        properties[name] = draw(st.sampled_from((gsm.CurrentProperty("string", "Mine."),
                                                 gsm.CurrentProperty("enum", f"{MANAGED}: stale.", ("x", "audit")))))
    classifications = dict(base.classifications)
    if draw(st.booleans()):
        del classifications[gsm.CERTIFICATION]
    if draw(st.booleans()):
        classifications[gsm.COLUMN_STATUS] = gsm.CurrentClassification(draw(st.sampled_from(("Mine.", f"{MANAGED}: x."))),
                                                                       draw(st.booleans()), frozenset({"Old"}))
    return gsm.Current(base.relation_types + extra, properties, classifications, base.workflow)


used_maps = st.dictionaries(st.tuples(st.sampled_from(("coreOf", "termType")), st.sampled_from(("x", "old", "audit", "sales"))),
                            st.integers(1, 3), max_size=3)


@given(product_names, current_states(), used_maps)
def test_a_second_run_changes_nothing(products, current, used):
    """SR-1 (idempotence): after one run, only keep and conflict remain."""
    desired = gsm.desired_setup(products)
    after = run(desired, current, used)
    assert writes(gsm.plan_setup(desired, after, used)) == []


@given(product_names, current_states(), used_maps)
def test_unmanaged_objects_are_never_changed(products, current, used):
    """SR-2 (invariant): built-ins and hand-made objects come out as they went in."""
    after = run(gsm.desired_setup(products), current, used)
    for entry in current.relation_types:
        if entry.get("isSystemDefined") or not (entry.get("description") or "").startswith(MANAGED):
            assert entry in after.relation_types
    for name, prop in current.properties.items():
        if not prop.managed:
            assert after.properties[name] == prop
    ours = {f"{spec.name}.{tag}" for spec in gsm.CLASSIFICATIONS if not spec.owned for tag, _ in spec.tags}
    for name, classification in current.classifications.items():
        new = after.classifications[name]
        if not classification.managed:  # only our own tags are ever added to someone else's classification
            assert (new.description, new.mutually_exclusive) == (classification.description, classification.mutually_exclusive)
            assert {f"{name}.{t}" for t in new.tags - classification.tags} <= ours
        assert classification.tags <= new.tags  # tags are never removed


@given(current_states())
def test_merge_keeps_the_list_as_read(current):
    """SR-8 (invariant): same names in the same order, desired ones appended, no duplicates."""
    merged = gsm.merge_relation_types(current.relation_types, gsm.RELATION_TYPES)
    names = [e["name"] for e in merged]
    assert names[:len(current.relation_types)] == [e["name"] for e in current.relation_types]
    assert len(names) == len(set(names))
    assert {t.name for t in gsm.RELATION_TYPES} <= set(names)


def test_every_relation_type_has_its_inverse():
    """SR-3."""
    by_name = {t.name: t for t in gsm.RELATION_TYPES}
    for relation in gsm.RELATION_TYPES:
        assert by_name[relation.inverse].inverse == relation.name


@given(product_names, current_states(), used_maps)
def test_used_values_are_never_removed(products, current, used):
    """SR-4 (invariant)."""
    after = run(gsm.desired_setup(products), current, used)
    for (name, value), count in used.items():
        before = current.properties.get(name)
        if count and before is not None and before.values and value in before.values:
            assert value in (after.properties[name].values or ())


@given(product_names)
def test_enum_values_round_trip_through_the_type_entry(products):
    """PBT-02: property_body, as OpenMetadata returns it, reads back to the same values."""
    for spec in gsm.term_properties(products):
        body = gsm.property_body(spec, spec.values, "id")
        entry = {**body, "propertyType": {"id": "id", "type": "type", "name": spec.type_name}}
        assert gsm.property_from_type(entry) == gsm.CurrentProperty(spec.type_name, spec.description, spec.values)


# Deprecation step in the approval workflow (SR-10) ------------------------------------------------
def test_the_step_goes_right_after_the_start_and_keeps_the_rest():
    body = gsm.workflow_body(APPROVAL_WORKFLOW)
    assert set(body) == {"name", "displayName", "description", "trigger", "nodes", "edges", "config"}
    assert body["trigger"] == APPROVAL_WORKFLOW["trigger"] and body["config"] == APPROVAL_WORKFLOW["config"]
    assert body["nodes"][:4] == APPROVAL_WORKFLOW["nodes"]
    assert [n["name"] for n in body["nodes"][4:]] == [gsm.CHECK_NODE, gsm.SET_NODE, gsm.END_NODE]
    edges = {(e["from"], e["to"], e.get("condition")) for e in body["edges"]}
    assert ("GlossaryTermCreated", gsm.CHECK_NODE, None) in edges
    assert (gsm.CHECK_NODE, "CheckIfGlossaryTermIsAutomationProposal", "false") in edges
    assert (gsm.CHECK_NODE, gsm.SET_NODE, "true") in edges and (gsm.SET_NODE, gsm.END_NODE, None) in edges
    assert ("GlossaryTermCreated", "CheckIfGlossaryTermIsAutomationProposal", None) not in edges
    # Each node maps its inputs: without them the check failed in trial T-9.
    assert all(n.get("inputNamespaceMap") for n in body["nodes"][4:6])


def test_the_step_comes_off_as_it_went_on():
    added = {**APPROVAL_WORKFLOW, **gsm.workflow_body(APPROVAL_WORKFLOW)}
    assert gsm.without_step(added["nodes"], added["edges"]) == (APPROVAL_WORKFLOW["nodes"], APPROVAL_WORKFLOW["edges"])
    assert gsm.workflow_change(added) is None
    assert {**added, **gsm.workflow_body(added)} == added


def test_a_stale_step_is_updated_and_a_changed_workflow_is_a_conflict():
    added = {**APPROVAL_WORKFLOW, **gsm.workflow_body(APPROVAL_WORKFLOW)}
    stale = {**added, "nodes": [{**n, "config": {"rules": "{}"}} if n["name"] == gsm.CHECK_NODE else n for n in added["nodes"]]}
    assert gsm.workflow_change(stale) == gsm.SetupChange("workflow_step", gsm.WORKFLOW, "update")
    assert gsm.workflow_change({**stale, **gsm.workflow_body(stale)}) is None
    assert gsm.workflow_change(None).action == "conflict"
    two = {**APPROVAL_WORKFLOW, "edges": APPROVAL_WORKFLOW["edges"] + [{"from": "GlossaryTermCreated", "to": "DraftEnd"}]}
    assert gsm.workflow_change(two) == gsm.SetupChange("workflow_step", gsm.WORKFLOW, "conflict", "the start event has 2 edges, wanted 1")


@given(st.lists(st.sampled_from(("A", "B", "C")), min_size=1, max_size=4, unique=True), st.booleans())
def test_adding_the_step_twice_is_adding_it_once(chain, stale):
    """SR-1 for the step: any start-to-chain workflow, with or without an older step, settles in one run."""
    nodes = [{"type": "startEvent", "name": "S"}] + [{"type": "automatedTask", "name": n} for n in chain]
    edges = [{"from": a, "to": b} for a, b in zip(["S"] + chain, chain)]
    workflow = {"name": gsm.WORKFLOW, "nodes": nodes, "edges": edges}
    if stale:
        workflow = {**workflow, **gsm.workflow_body(workflow)}
        workflow["nodes"] = [{**n, "displayName": "old"} if n["name"] == gsm.END_NODE else n for n in workflow["nodes"]]
    once = {**workflow, **gsm.workflow_body(workflow)}
    assert gsm.workflow_change(once) is None
    assert gsm.without_step(once["nodes"], once["edges"]) == (nodes, edges)
