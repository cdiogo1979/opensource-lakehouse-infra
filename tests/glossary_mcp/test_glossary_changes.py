"""glossary-mcp change sets, evidence and tools against a fake OpenMetadata (BR-9 to BR-18, BR-23; PBT-02/03).

The fake runs each change set's calls as OpenMetadata's MCP server would, so a plan is
checked end to end: plan, run, verify. Contract tests hold every generated call to the
OpenMetadata 2.1.1 MCP tool schemas saved during the unit 2 trial.
"""

from __future__ import annotations

import copy
import json

import pytest
from hypothesis import given, strategies as st

from glossary_strategies import FIXTURE, GLOSSARY, PROD, TERMS, UAT, FakeOpenMetadata, all_terms, caller, column, raw_tables, table, term
from glossary_mcp import catalog, changes, evidence, service
from glossary_mcp.catalog import NOT_RELEVANT, OBSOLETE

KEY, CUSTOMER = f"{GLOSSARY}.order key", f"{GLOSSARY}.customer key"
ORDERS = f"{PROD}.tpch_orders"


def orders_raw(**kw) -> dict:
    return table("tpch_orders", [column("o_orderkey"), column("o_custkey"), column("o_comment", "VARCHAR", "free text"),
                                 column("_file", "VARCHAR")], **kw)


def om(*tables: dict, terms: list[dict] | None = None, **kw) -> FakeOpenMetadata:
    return FakeOpenMetadata(list(tables) or [orders_raw()], list(all_terms().values()) if terms is None else terms, **kw)


def tool(fake: FakeOpenMetadata, function, *args) -> dict:
    return service.run(fake, function, *args)


def plan(fake: FakeOpenMetadata, items: list[dict]) -> dict:
    result = tool(fake, service.plan_changes, items)
    return result["result"]


MAPPING = [{"kind": "map_column", "table": ORDERS, "column": "o_orderkey", "term": KEY},
           {"kind": "map_column", "table": ORDERS, "column": "o_custkey", "term": CUSTOMER},
           {"kind": "set_column_status", "table": ORDERS, "column": "o_comment", "status": "NotRelevant", "reason": "free text"},
           {"kind": "set_table_layer", "table": ORDERS, "layer": "Silver"}]


# Change sets --------------------------------------------------------------------------------------
def test_mapping_plan_is_one_table_patch_with_descriptions_and_verifies():
    fake = om()
    change_set = plan(fake, MAPPING)
    assert not change_set["blocked"] and [i["kind"] for i in change_set["items"]] == ["table"]
    item = change_set["items"][0]
    ops = json.loads(item["arguments"]["patch"])
    assert item["tool"] == "patch_entity" and item["arguments"]["entityType"] == "table" and item["target_version"] == 0.1
    assert {"op": "add", "path": "/columns/0/description", "value": all_terms()[KEY]["description"]} in ops
    assert {"op": "add", "path": "/columns/2/description", "value": "Not relevant: free text"} in ops
    assert tool(fake, service.verify_changes, change_set)["result"]["items"][0]["status"] == "missing"
    fake.run(change_set)
    verified = tool(fake, service.verify_changes, change_set)["result"]
    assert verified["all_applied"]
    t = catalog.table_from_json(fake.tables[ORDERS])
    assert (t.column("o_orderkey").term, t.column("o_comment").state, t.layer) == (KEY, "not_relevant", "Silver")
    fake.run(change_set)  # NFR-2: running it twice gives the same state
    assert catalog.table_from_json(fake.tables[ORDERS]).columns == t.columns


def test_edited_and_stale_change_sets():
    fake = om()
    change_set = plan(fake, MAPPING)
    edited = copy.deepcopy(change_set)
    edited["items"][0]["arguments"]["fqn"] = "other"
    assert tool(fake, service.verify_changes, edited)["result"]["digest_ok"] is False
    fake.tables[ORDERS]["columns"][0]["description"] = "someone else"
    assert tool(fake, service.verify_changes, change_set)["result"]["items"][0]["status"] == "changed since preview"


def test_blocking_findings_leave_no_items():
    fake = om()
    duplicate = plan(fake, [{"kind": "map_column", "table": ORDERS, "column": "o_orderkey", "term": KEY},
                            {"kind": "map_column", "table": ORDERS, "column": "o_custkey", "term": KEY}])
    assert duplicate["blocked"] and duplicate["items"] == [] and duplicate["findings"][0]["rule"] == "GR-5"
    no_reason = plan(fake, [{"kind": "set_column_status", "table": ORDERS, "column": "o_comment", "status": "NotRelevant"}])
    assert no_reason["blocked"]
    missing = plan(fake, [{"kind": "create_term", "glossary": GLOSSARY, "name": "Revenue", "description": "d", "term_type": "measure"}])
    messages = " ".join(f["message"] for f in missing["findings"])
    assert "measureOf" in messages and "default_aggregation" in messages


def test_obsolete_keeps_its_term_and_may_share():
    fake = om()
    fake.run(plan(fake, MAPPING))
    change_set = plan(fake, [{"kind": "set_column_status", "table": ORDERS, "column": "o_orderkey", "status": "Obsolete"},
                             {"kind": "map_column", "table": ORDERS, "column": "o_custkey", "term": KEY}])
    assert not change_set["blocked"]
    fake.run(change_set)
    t = catalog.table_from_json(fake.tables[ORDERS])
    assert (t.column("o_orderkey").state, t.column("o_orderkey").term, t.column("o_custkey").term) == ("obsolete", KEY, KEY)


def test_create_terms_with_typed_relations_then_map():
    entity = term("order", "<p>An order.</p>", "entity")
    fake = om(terms=list(all_terms().values()) + [entity])
    change_set = plan(fake, [{"kind": "create_term", "glossary": GLOSSARY, "name": "order number", "description": "The number of an order.",
                              "term_type": "identifier", "core_of": "default", "relations": [{"type": "identifies", "term": entity["fullyQualifiedName"]}]},
                             {"kind": "map_column", "table": ORDERS, "column": "o_orderkey", "term": f"{GLOSSARY}.order number"}])
    assert [i["tool"] for i in change_set["items"]] == ["create_entity", "patch_entity", "patch_entity"]
    create = change_set["items"][0]["arguments"]
    assert create["extension"] == {"termType": ["identifier"], "coreOf": ["default"]}
    assert create["attributes"]["glossary"] == {"type": "glossary", "fullyQualifiedName": GLOSSARY}
    assert json.loads(change_set["items"][2]["arguments"]["patch"])[1]["value"] == "The number of an order."
    fake.run(change_set)
    assert tool(fake, service.verify_changes, change_set)["result"]["all_applied"]
    created = catalog.term_from_json(fake._expanded(fake.terms[f"{GLOSSARY}.order number"]))
    assert created.related("identifies") == (entity["fullyQualifiedName"],)


def test_description_change_refreshes_columns_and_core_terms_are_guarded():
    fake = om()
    fake.run(plan(fake, MAPPING))
    change_set = plan(fake, [{"kind": "update_term", "term": KEY, "description": "The unique number of an order."}])
    assert [i["kind"] for i in change_set["items"]] == ["update_term", "table"]
    fake.run(change_set)
    assert catalog.table_from_json(fake.tables[ORDERS]).column("o_orderkey").description == "The unique number of an order."
    core = term("customer", term_type="entity", core_of="default")
    other_owner = om(terms=[core], user="olga", teams=("audit-owner",))
    blocked = plan(other_owner, [{"kind": "update_term", "term": core["fullyQualifiedName"], "description": "x"}])
    assert blocked["blocked"] and blocked["findings"][0]["rule"] == "GR-2"


def test_deprecate_with_replacement():
    fake = om()
    change_set = plan(fake, [{"kind": "deprecate_term", "term": f"{GLOSSARY}.status", "replaced_by": [KEY]}])
    fake.run(change_set)
    raw = fake._expanded(fake.terms[f"{GLOSSARY}.status"])
    assert raw["entityStatus"] == "Deprecated" and catalog.term_from_json(raw).related("replacedBy") == (KEY,)
    assert tool(fake, service.verify_changes, change_set)["result"]["all_applied"]


def test_copy_to_uat():
    prod = orders_raw()
    uat = table("tpch_orders", [column("o_orderkey"), column("o_comment", "VARCHAR")], schema=UAT, environment="uat")
    fake = om(prod, uat)
    fake.run(plan(fake, MAPPING))
    result = tool(fake, service.plan_copy_to_uat, ORDERS, None)
    assert "tpch_orders.o_custkey has no uat column of that name" in result["unknowns"]
    fake.run(result["result"])
    copied = catalog.table_from_json(fake.tables[f"{UAT}.tpch_orders"])
    assert (copied.column("o_orderkey").term, copied.column("o_comment").state, copied.layer) == (KEY, "not_relevant", "Silver")
    assert changes.uat_fqn("starrocks_prod.default_catalog.default_lh.mv_x") == "starrocks_uat.default_catalog.default_lhuat.mv_x"


@st.composite
def mapping_changes(draw, raw):
    names = [c["name"] for c in raw["columns"] if c["name"] not in ("_file", "_pos")]
    picks = draw(st.lists(st.sampled_from(names), unique=True, max_size=len(names))) if names else []
    out = []
    for name in picks:
        kind = draw(st.sampled_from(("map", "unmap", "nr", "obsolete")))
        out.append({"map": {"kind": "map_column", "table": raw["fullyQualifiedName"], "column": name, "term": draw(st.sampled_from(TERMS))},
                    "unmap": {"kind": "unmap_column", "table": raw["fullyQualifiedName"], "column": name},
                    "nr": {"kind": "set_column_status", "table": raw["fullyQualifiedName"], "column": name, "status": "NotRelevant", "reason": "r"},
                    "obsolete": {"kind": "set_column_status", "table": raw["fullyQualifiedName"], "column": name, "status": "Obsolete"}}[kind])
    return out


@given(st.data())
def test_plan_run_verify_round_trip(data):
    """PBT-02 round trip and NFR-2 idempotence: planned items verify as missing before, applied after, and twice equals once."""
    raw = data.draw(raw_tables())
    fake = om(raw)
    items = data.draw(mapping_changes(raw))
    if not items:
        return
    change_set = plan(fake, items)
    if change_set["blocked"]:
        assert change_set["items"] == []  # invariant: blocked sets carry no calls
        return
    before = tool(fake, service.verify_changes, change_set)["result"]
    assert all(i["status"] == "missing" for i in before["items"])
    fake.run(change_set)
    once = copy.deepcopy(fake.tables[raw["fullyQualifiedName"]]["columns"])
    assert tool(fake, service.verify_changes, change_set)["result"]["all_applied"]
    fake.run(change_set)
    assert fake.tables[raw["fullyQualifiedName"]]["columns"] == once


@given(st.lists(st.dictionaries(st.sampled_from("abc"), st.integers(), max_size=3), max_size=3))
def test_digest_is_canonical(items):
    shuffled = [dict(reversed(list(i.items()))) for i in items]
    assert changes.digest(items) == changes.digest(shuffled)
    if items:
        assert changes.digest(items) != changes.digest(items + [{"z": 1}])


# Contract with OpenMetadata's MCP tools --------------------------------------------------------------
SCHEMAS = {t["name"]: t["inputSchema"] for t in json.loads(FIXTURE.read_text())["tools"]}
JSON_TYPES = {"string": str, "object": dict, "array": list, "integer": int, "boolean": bool}


def check_against(schema: dict, arguments: dict) -> None:
    assert set(schema.get("required", [])) <= set(arguments)
    for key, value in arguments.items():
        assert key in schema["properties"], f"{key} is not an argument of the tool"
        expected = schema["properties"][key].get("type")
        if expected:
            assert isinstance(value, JSON_TYPES[expected]), f"{key} should be {expected}"


def test_every_generated_call_matches_openmetadata_mcp_schemas():
    entity = term("order", term_type="entity")
    fake = om(terms=list(all_terms().values()) + [entity])
    fake.run(plan(fake, MAPPING))
    sets = [plan(fake, [{"kind": "create_term", "glossary": GLOSSARY, "name": "Revenue", "description": "d", "term_type": "measure",
                         "default_aggregation": "sum", "relations": [{"type": "measureOf", "term": entity["fullyQualifiedName"]}]}]),
            plan(fake, [{"kind": "update_term", "term": KEY, "description": "new", "synonyms": ["key"], "formula": "a"}]),
            plan(fake, [{"kind": "deprecate_term", "term": f"{GLOSSARY}.status", "replaced_by": [KEY]}]),
            plan(fake, [{"kind": "set_table_entity", "table": ORDERS, "term": entity["fullyQualifiedName"]},
                        {"kind": "unmap_column", "table": ORDERS, "column": "o_custkey"}])]
    items = [i for s in sets for i in s["items"]]
    assert {i["tool"] for i in items} == {"create_entity", "patch_entity"} and len(items) >= 5
    for item in items:
        check_against(SCHEMAS[item["tool"]], item["arguments"])
        if item["tool"] == "patch_entity":
            ops = json.loads(item["arguments"]["patch"])  # a JSON array string, as the tool asks
            assert ops and all(o["op"] in ("add", "remove", "replace") and o["path"].startswith("/") for o in ops)


# Evidence and tools -------------------------------------------------------------------------------
def test_edge_verdicts():
    spark = catalog.Edge(("a.b.c.t.x",), "a.b.c.u.x", "DIRECT IDENTITY", "SparkLineage")
    assert evidence.edge_verdict(spark, (None, "integer"), (None, "integer")).basis == "spark"
    sql = "CREATE MATERIALIZED VIEW `v` (`k`, `revenue`, `n`) AS SELECT o.k, l.p * (? - l.d) AS revenue, COUNT(*) AS n FROM t o"
    verdicts = {name: evidence.edge_verdict(catalog.Edge(("a.b.c.t.k",), f"a.b.c.v.{name}", None, "ViewLineage", sql),
                                            (None, "integer"), (None, "integer")).verdict for name in ("k", "revenue", "n")}
    assert verdicts == {"k": "same", "revenue": "derivative", "n": "derivative"}
    p = catalog.ColumnProfile(100, 0.0, 50, 0.5, 0, 1, 100)
    assert evidence.compare_profiles(p, "integer", catalog.ColumnProfile(80, 0.0, 40, 0.5, 0, 10, 90), "integer").verdict == "same"
    assert evidence.compare_profiles(p, "integer", catalog.ColumnProfile(80, 0.0, 40, 0.5, 0, 10, 900), "integer").verdict == "derivative"
    assert evidence.compare_profiles(None, "integer", p, "integer").verdict == "undecided"


def lineage_world():
    brz = table("tpch_orders_db_brz", [column("o_orderkey", tags=[KEY]), column("o_totalprice", "DECIMAL")])
    silver = orders_raw()
    mv = table("mv_day", [column("orders"), column("o_orderkey"), column("mixed")], schema="starrocks_prod.default_catalog.default_lh", kind="MaterializedView")
    other = table("audit_copy", [column("o_orderkey")], schema="starrocks_prod.lakehouse.audit_lh", product="audit")
    sql = "CREATE MATERIALIZED VIEW `mv_day` (`orders`, `o_orderkey`, `mixed`) AS SELECT COUNT(o.o_orderkey) AS orders, o.o_orderkey, o.o_custkey + o.o_orderkey AS mixed FROM t o"
    def edge(src, dst, function=None, sql_text=None):
        return {"lineageDetails": {"columnsLineage": [{"fromColumns": src, "toColumn": dst, "function": function}],
                                   **({"sqlQuery": sql_text} if sql_text else {"pipeline": {"name": "p"}})}}
    nodes = [{"fullyQualifiedName": t["fullyQualifiedName"], "type": "table"} for t in (brz, silver, mv, other)]
    lineage = {"nodes": nodes,
               "upstreamEdges": [edge([f"{PROD}.tpch_orders_db_brz.o_orderkey"], f"{ORDERS}.o_orderkey", "DIRECT IDENTITY")],
               "downstreamEdges": [edge([f"{ORDERS}.o_orderkey"], f"{mv['fullyQualifiedName']}.orders", None, sql),
                                   edge([f"{ORDERS}.o_orderkey"], f"{mv['fullyQualifiedName']}.o_orderkey", None, sql),
                                   edge([f"{ORDERS}.o_custkey", f"{ORDERS}.o_orderkey"], f"{mv['fullyQualifiedName']}.mixed", None, sql),
                                   edge([f"{ORDERS}.o_orderkey"], f"{other['fullyQualifiedName']}.o_orderkey", "DIRECT IDENTITY")]}
    return FakeOpenMetadata([brz, silver, mv, other], list(all_terms().values()), lineage={ORDERS: lineage}), mv


def test_propagation_down_from_bronze_and_multi_source():
    fake, mv = lineage_world()
    result = tool(fake, service.propagation_candidates, ORDERS, "both", 2)["result"]
    by_target = {(c["to_column"] if c["direction"] == "down" else c["from_column"]): c for c in result["candidates"]}
    assert by_target[f"{ORDERS}.o_orderkey"]["proposed_term"] == KEY          # same: Spark identity from bronze
    assert by_target[f"{mv['fullyQualifiedName']}.o_orderkey"]["proposed_term"] == KEY  # same: plain column in the SQL
    counted = by_target[f"{mv['fullyQualifiedName']}.orders"]
    assert counted["verdict"] == "derivative" and counted["proposed_new_term"]["calculated_from"] == KEY
    assert counted["proposed_new_term"]["term_type"] == "measure"  # COUNT(...) gives a measure
    assert [c["to_column"] for c in result["outside_product"]] == ["starrocks_prod.lakehouse.audit_lh.audit_copy.o_orderkey"]
    multi = result["multi_source_columns"][0]
    assert multi["column"].endswith(".mixed") and "new_term" in multi["proposal"]


def test_values_the_caller_may_not_see_become_unknowns():
    fake = om(forbidden_values={ORDERS})
    result = tool(fake, service.table_overview, ORDERS)
    assert "error" not in result["result"]
    assert any("no access to the profile" in u for u in result["unknowns"])
    assert "Iceberg metadata columns _file and _pos are not counted" in result["notes"]


def test_score_and_queue_for_a_product():
    fake = om()
    fake.run(plan(fake, MAPPING))
    scored = tool(fake, service.score, "default", "prod")["result"]
    assert scored["tables"][0]["coverage"] == 1.0 and scored["tables"][0]["eligible"]
    assert tool(fake, service.work_queue, "default", "prod", 5)["result"]["queue"] == []


def test_errors_are_results():
    fake = om()
    assert "not found" in tool(fake, service.table_overview, f"{PROD}.missing")["result"]["error"]
    assert "direction" in tool(fake, service.propagation_candidates, ORDERS, "sideways", 1)["result"]["error"]

    class Down(FakeOpenMetadata):
        def get_or_none(self, path, **query):
            from glossary_mcp.om_client import OpenMetadataError
            raise OpenMetadataError("GET", path, None, "URLError")

    assert "not reachable" in tool(Down([], []), service.table_overview, ORDERS)["result"]["error"]


@pytest.mark.parametrize("kind", ["map_column", "unmap_column", "set_column_status", "set_table_layer"])
def test_unknown_table_blocks(kind):
    assert plan(om(), [{"kind": kind, "table": f"{PROD}.missing", "column": "x", "term": KEY, "status": "Obsolete", "layer": "Gold"}])["blocked"]
