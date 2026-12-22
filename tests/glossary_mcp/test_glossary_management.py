"""Glossary management with mapping impact (GR-11, BR-25 to BR-32, change request 2026-12-22).

Every change set is planned, run by the fake OpenMetadata as the agent would run it (the MCP
calls, and glossary-mcp's delete_unused_term for a delete), then verified.
"""

from __future__ import annotations

import json

import pytest
from hypothesis import given, settings, strategies as st

from glossary_strategies import GLOSSARY, PROD, UAT, FakeOpenMetadata, column, table, term
from glossary_mcp import catalog, service

CUSTOMER, CUSTKEY, ORDERKEY, NATION = (f"{GLOSSARY}.{n}" for n in ("Customer", "customer key", "order key", "Nation"))
ORDERS, ORDERS_UAT, AUDIT = f"{PROD}.tpch_orders", f"{UAT}.tpch_orders", "starrocks_prod.lakehouse.audit_lh.audit_orders"


def terms() -> list[dict]:
    return [term("Customer", "A buyer.", "entity"), term("customer key", "Identifies a customer.", "identifier"),
            term("order key", "Identifies an order.", "identifier"), term("Nation", "A country.", "entity"),
            term("client id", "Old name of the customer key.", "identifier"), term("unused", "Nobody uses this.")]


def fake(**kw) -> FakeOpenMetadata:
    orders = table("tpch_orders", [column("o_orderkey", tags=[ORDERKEY]), column("o_custkey", tags=[CUSTKEY]),
                                   column("o_comment", "VARCHAR")])
    orders_uat = table("tpch_orders", [column("o_orderkey", tags=[ORDERKEY]), column("o_custkey", tags=[CUSTKEY])],
                       schema=UAT, environment="uat")
    audit = table("audit_orders", [column("a_custkey", tags=[CUSTKEY])], schema="starrocks_prod.lakehouse.audit_lh",
                  product="audit", owners=["audit-owner"])
    return FakeOpenMetadata(kw.pop("tables", [orders, orders_uat, audit]), kw.pop("terms", terms()), **kw)


def plan(om: FakeOpenMetadata, items: list[dict]) -> dict:
    return service.run(om, service.plan_changes, items)["result"]


def run_and_verify(om: FakeOpenMetadata, change_set: dict) -> dict:
    assert not change_set["blocked"], change_set["findings"]
    om.run(change_set)
    return service.run(om, service.verify_changes, change_set)["result"]


def tags_of(om: FakeOpenMetadata, table_fqn: str, name: str) -> list[str]:
    return [t["tagFQN"] for t in next(c for c in om.tables[table_fqn]["columns"] if c["name"] == name)["tags"]]


def conflicts(change_set: dict, kind: str) -> list[dict]:
    return [f for f in change_set["findings"] if f["message"].startswith(f"conflict {kind}")]


# Impact (BR-25) ------------------------------------------------------------------------------------
def test_impact_lists_columns_by_table_owner_and_environment():
    impact = service.run(fake(), service.term_impact, CUSTKEY)["result"]
    tables = {t["table"]: t for t in impact["tables"]}
    assert set(tables) == {ORDERS, ORDERS_UAT, AUDIT}
    assert tables[ORDERS]["own"] and tables[ORDERS_UAT]["own"] and not tables[AUDIT]["own"]
    assert tables[AUDIT]["owners"] == ["audit-owner"] and tables[ORDERS_UAT]["environment"] == "uat"
    assert impact["totals"] == {"columns": 3, "tables": 3, "own_tables": 2, "other_tables": 1}
    assert impact["can_delete"] is False and impact["why_not"]


def test_an_unused_term_can_be_deleted():
    impact = service.run(fake(), service.term_impact, f"{GLOSSARY}.unused")["result"]
    assert impact["can_delete"] and impact["tables"] == [] and impact["why_not"] == []


def test_children_and_relations_stop_a_delete():
    om = fake(terms=terms() + [term("vip", "A large customer.", parent=CUSTOMER)])
    om.terms[CUSTKEY]["relatedTerms"] = [{"relationType": "identifies", "term": {"fullyQualifiedName": CUSTOMER, "type": "glossaryTerm"}}]
    impact = service.run(om, service.term_impact, CUSTOMER)["result"]
    assert impact["children"] == [f"{CUSTOMER}.vip"] and not impact["can_delete"]
    blocked = plan(om, [{"kind": "delete_term", "term": CUSTOMER}])
    assert blocked["blocked"] and blocked["items"] == []


# Replace and combine (BR-26, BR-28, BR-29) ------------------------------------------------------------
def test_replace_moves_own_prod_columns_and_reports_other_owners():
    om = fake()
    change_set = plan(om, [{"kind": "replace_term", "terms": [CUSTKEY], "by": f"{GLOSSARY}.client id"}])
    targets = {i["target"] for i in change_set["items"]}
    assert targets == {CUSTKEY, ORDERS}  # the deprecation and one table patch: never the audit or uat table
    other = conflicts(change_set, "other_owner")
    assert [f["table"] for f in other] == [AUDIT] and "audit-owner" in other[0]["message"]
    verified = run_and_verify(om, change_set)
    assert verified["all_applied"]
    assert tags_of(om, ORDERS, "o_custkey") == [f"{GLOSSARY}.client id"]
    assert next(c for c in om.tables[ORDERS]["columns"] if c["name"] == "o_custkey")["description"] == "Old name of the customer key."
    assert tags_of(om, AUDIT, "a_custkey") == [CUSTKEY] and tags_of(om, ORDERS_UAT, "o_custkey") == [CUSTKEY]
    old = om.terms[CUSTKEY]
    assert old["entityStatus"] == "Deprecated"
    assert any(r["relationType"] == "replacedBy" for r in old["relatedTerms"])


def test_replace_notes_that_uat_follows_with_the_copy():
    unknowns = service.run(fake(), service.plan_changes, [{"kind": "replace_term", "terms": [CUSTKEY], "by": f"{GLOSSARY}.client id"}])["unknowns"]
    assert any("plan_copy_to_uat" in u for u in unknowns)


def test_combine_two_terms_on_one_table_blocks_as_one_live_term():
    change_set = plan(fake(), [{"kind": "replace_term", "terms": [CUSTKEY, ORDERKEY], "by": f"{GLOSSARY}.client id"}])
    assert change_set["blocked"] and conflicts(change_set, "one_live_term")


def test_replace_by_a_term_created_in_the_same_set_asks_to_create_it_first():
    change_set = plan(fake(), [{"kind": "create_term", "glossary": GLOSSARY, "name": "buyer key", "description": "x", "term_type": "attribute"},
                               {"kind": "replace_term", "terms": [CUSTKEY], "by": f"{GLOSSARY}.buyer key"}])
    assert change_set["blocked"] and any("create the new term first" in f["message"] for f in change_set["findings"])


def test_replace_of_another_products_core_term_blocks():
    core = terms()
    core[1]["extension"]["coreOf"] = ["audit"]
    assert plan(fake(terms=core), [{"kind": "replace_term", "terms": [CUSTKEY], "by": f"{GLOSSARY}.client id"}])["blocked"]


# Split (BR-30) ------------------------------------------------------------------------------------
def test_split_needs_every_own_column_assigned():
    change_set = plan(fake(), [{"kind": "split_term", "term": CUSTKEY, "into": [f"{GLOSSARY}.client id", ORDERKEY], "assignments": []}])
    assert change_set["blocked"] and conflicts(change_set, "unassigned")


def test_split_with_a_term_and_not_relevant():
    om = fake(tables=[table("tpch_orders", [column("o_custkey", tags=[CUSTKEY]), column("o_altkey", tags=[CUSTKEY])])])
    change_set = plan(om, [{"kind": "split_term", "term": CUSTKEY, "into": [f"{GLOSSARY}.client id", f"{GLOSSARY}.unused"],
                            "assignments": [{"table": ORDERS, "column": "o_custkey", "term": f"{GLOSSARY}.client id"},
                                            {"table": ORDERS, "column": "o_altkey", "status": "NotRelevant", "reason": "a copy"}]}])
    assert run_and_verify(om, change_set)["all_applied"]
    assert tags_of(om, ORDERS, "o_custkey") == [f"{GLOSSARY}.client id"] and tags_of(om, ORDERS, "o_altkey") == [catalog.NOT_RELEVANT]


def test_split_into_one_term_is_a_replace():
    assert plan(fake(), [{"kind": "split_term", "term": CUSTKEY, "into": [ORDERKEY], "assignments": []}])["blocked"]


# Move (BR-27) -------------------------------------------------------------------------------------
def test_move_renames_the_term_and_its_columns_follow():
    om = fake()
    change_set = plan(om, [{"kind": "move_term", "term": CUSTKEY, "parent": CUSTOMER}])
    [item] = change_set["items"]
    assert item["after"] == {"fqn": f"{CUSTOMER}.customer key"} and json.loads(item["arguments"]["patch"])[0]["path"] == "/parent"
    assert run_and_verify(om, change_set)["all_applied"]
    assert tags_of(om, ORDERS, "o_custkey") == [f"{CUSTOMER}.customer key"]


def test_move_to_the_top_level_and_back():
    om = fake()
    run_and_verify(om, plan(om, [{"kind": "move_term", "term": CUSTKEY, "parent": CUSTOMER}]))
    change_set = plan(om, [{"kind": "move_term", "term": f"{CUSTOMER}.customer key", "parent": GLOSSARY}])
    assert json.loads(change_set["items"][0]["arguments"]["patch"]) == [{"op": "remove", "path": "/parent"}]
    assert run_and_verify(om, change_set)["all_applied"] and CUSTKEY in om.terms


@pytest.mark.parametrize("parent, reason", [("platform-observability", "only within its glossary"),
                                            (f"{CUSTKEY}", "under itself"), (f"{GLOSSARY}.missing", "not found")])
def test_move_blocks(parent, reason):
    change_set = plan(fake(), [{"kind": "move_term", "term": CUSTKEY, "parent": parent}])
    assert change_set["blocked"] and any(reason in f["message"] for f in change_set["findings"])


def test_move_blocks_on_a_name_used_under_the_new_parent():
    om = fake(terms=terms() + [term("customer key", "Another.", parent=CUSTOMER)])
    assert plan(om, [{"kind": "move_term", "term": CUSTKEY, "parent": CUSTOMER}])["blocked"]


def test_move_is_planned_on_its_own():
    change_set = plan(fake(), [{"kind": "move_term", "term": CUSTKEY, "parent": CUSTOMER},
                               {"kind": "update_term", "term": CUSTKEY, "description": "New."}])
    assert change_set["blocked"] and any("on its own" in f["message"] for f in change_set["findings"])


# Delete (BR-31, BR-32) and unrelate -----------------------------------------------------------------
def test_a_term_in_use_is_never_deleted():
    change_set = plan(fake(), [{"kind": "delete_term", "term": CUSTKEY}])
    assert change_set["blocked"] and change_set["items"] == [] and conflicts(change_set, "in_use")


def test_an_unused_term_is_deleted_through_glossary_mcp():
    om = fake()
    change_set = plan(om, [{"kind": "delete_term", "term": f"{GLOSSARY}.unused"}])
    [item] = change_set["items"]
    assert item["tool"] == "delete_unused_term" and item["arguments"]["term"] == f"{GLOSSARY}.unused"
    assert run_and_verify(om, change_set)["all_applied"] and om.deleted == [f"{GLOSSARY}.unused"]


def test_the_guarded_delete_refuses_a_term_mapped_after_the_preview():
    om = fake()
    change_set = plan(om, [{"kind": "delete_term", "term": f"{GLOSSARY}.unused"}])
    om.tables[ORDERS]["columns"][2]["tags"] = [{"tagFQN": f"{GLOSSARY}.unused", "source": "Glossary"}]
    result = service.run(om, service.delete_unused_term, f"{GLOSSARY}.unused", change_set["items"][0]["arguments"]["version"])["result"]
    assert result["deleted"] is False and om.deleted == [] and tags_of(om, ORDERS, "o_comment") == [f"{GLOSSARY}.unused"]


def test_the_guarded_delete_refuses_a_changed_term():
    om = fake()
    result = service.run(om, service.delete_unused_term, f"{GLOSSARY}.unused", 0.05)["result"]
    assert result["deleted"] is False and any("changed since the preview" in r for r in result["why_not"])


def test_unrelate_clears_both_sides_then_the_delete_is_possible():
    om = fake()
    run_and_verify(om, plan(om, [{"kind": "relate_terms", "term": f"{GLOSSARY}.unused", "type": "identifies", "other": NATION}]))
    assert plan(om, [{"kind": "delete_term", "term": f"{GLOSSARY}.unused"}])["blocked"]
    run_and_verify(om, plan(om, [{"kind": "unrelate_terms", "term": f"{GLOSSARY}.unused", "type": "identifies", "other": NATION}]))
    assert om.terms[NATION]["relatedTerms"] == []
    assert not plan(om, [{"kind": "delete_term", "term": f"{GLOSSARY}.unused"}])["blocked"]


# Descriptions (BR-26 with BR-15) ---------------------------------------------------------------------
def test_a_description_change_refreshes_own_tables_and_reports_others():
    om = fake()
    change_set = plan(om, [{"kind": "update_term", "term": CUSTKEY, "description": "The customer's key."}])
    assert {i["target"] for i in change_set["items"] if i["kind"] == "table"} == {ORDERS, ORDERS_UAT}
    assert [f["table"] for f in conflicts(change_set, "other_owner")] == [AUDIT]


# Properties (unit 2 design, GR-11) -------------------------------------------------------------------
OWNERS = st.sampled_from([("default", ()), ("default", ("default-owner",)), ("audit", ("audit-owner",)), ("audit", ())])


@st.composite
def worlds(draw):
    """Tables of several owners whose columns use the terms; the caller owns product default."""
    tables = []
    for n in range(draw(st.integers(1, 4))):
        product, owners = draw(OWNERS)
        columns = [column(f"c{i}", tags=draw(st.sampled_from([[], [CUSTKEY], [ORDERKEY], [NATION]]))) for i in range(draw(st.integers(1, 4)))]
        tables.append(table(f"t{n}", columns, schema=f"starrocks_prod.lakehouse.{product}_lh", product=product, owners=list(owners)))
    return tables


@settings(max_examples=40, deadline=None)
@given(worlds())
def test_replace_leaves_no_own_column_on_the_replaced_term(tables):
    om = fake(tables=tables)
    change_set = plan(om, [{"kind": "replace_term", "terms": [CUSTKEY], "by": f"{GLOSSARY}.client id"}])
    if change_set["blocked"]:
        assert conflicts(change_set, "one_live_term")
        return
    om.run(change_set)
    caller = catalog.Caller("maria-owner", frozenset({"default-owner"}))
    for raw in om.tables.values():
        t = catalog.table_from_json(raw)
        if caller.owns_table(t):
            assert all(CUSTKEY not in c.terms for c in t.columns)
    assert om.terms[CUSTKEY]["entityStatus"] == "Deprecated"


@settings(max_examples=40, deadline=None)
@given(worlds(), st.data())
def test_split_has_items_only_when_every_own_column_is_assigned(tables, data):
    om = fake(tables=tables)
    impact = service._impact(service.Reader(om, service.Collector()), CUSTKEY)
    own = [c for c in impact.own_columns("prod") if c.column]
    chosen = data.draw(st.lists(st.sampled_from(own), unique=True) if own else st.just([]))
    assignments = [{"table": c.table, "column": c.column, "term": f"{GLOSSARY}.client id"} for c in chosen]
    change_set = plan(om, [{"kind": "split_term", "term": CUSTKEY, "into": [f"{GLOSSARY}.client id", f"{GLOSSARY}.unused"], "assignments": assignments}])
    all_assigned = len(chosen) == len(own)
    assert bool(change_set["items"]) == (all_assigned and not conflicts(change_set, "one_live_term"))


@settings(max_examples=40, deadline=None)
@given(worlds(), st.sampled_from([CUSTKEY, ORDERKEY, NATION, f"{GLOSSARY}.unused"]))
def test_delete_has_an_item_exactly_when_nothing_depends_on_the_term(tables, name):
    om = fake(tables=tables)
    used = any(name in {t["tagFQN"] for t in (raw.get("tags") or []) + [t for c in raw["columns"] for t in c["tags"]]} for raw in om.tables.values())
    related = bool(om.terms[name].get("relatedTerms")) or any(f.startswith(name + ".") for f in om.terms)
    change_set = plan(om, [{"kind": "delete_term", "term": name}])
    assert bool(change_set["items"]) == (not used and not related)


@settings(max_examples=30, deadline=None)
@given(worlds())
def test_move_and_move_back_restore_the_name_paths(tables):
    om = fake(tables=tables)
    before = {f: json.dumps(raw, sort_keys=True) for f, raw in om.tables.items()}
    run_and_verify(om, plan(om, [{"kind": "move_term", "term": CUSTKEY, "parent": NATION}]))
    run_and_verify(om, plan(om, [{"kind": "move_term", "term": f"{NATION}.customer key", "parent": GLOSSARY}]))
    assert CUSTKEY in om.terms
    after = {f: json.loads(raw) for f, raw in before.items()}
    for fqn, raw in after.items():
        assert [c["tags"] for c in raw["columns"]] == [c["tags"] for c in om.tables[fqn]["columns"]]


@settings(max_examples=40, deadline=None)
@given(worlds(), st.sampled_from(["replace", "split", "describe"]))
def test_no_management_set_writes_a_table_the_caller_does_not_own(tables, action):
    om = fake(tables=tables)
    items = {"replace": [{"kind": "replace_term", "terms": [CUSTKEY], "by": f"{GLOSSARY}.client id"}],
             "split": [{"kind": "split_term", "term": CUSTKEY, "into": [f"{GLOSSARY}.client id", f"{GLOSSARY}.unused"],
                        "assignments": [{"table": c.table, "column": c.column, "term": f"{GLOSSARY}.client id"}
                                        for c in service._impact(service.Reader(om, service.Collector()), CUSTKEY).own_columns("prod") if c.column]}],
             "describe": [{"kind": "update_term", "term": CUSTKEY, "description": "Changed."}]}[action]
    caller = catalog.Caller("maria-owner", frozenset({"default-owner"}))
    for item in plan(om, items)["items"]:
        if item["kind"] == "table":
            assert caller.owns_table(catalog.table_from_json(om.tables[item["target"]]))
