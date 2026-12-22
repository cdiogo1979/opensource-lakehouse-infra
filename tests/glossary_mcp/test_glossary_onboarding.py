"""Table onboarding and active focus (change request 2026-12-22; unit 2 BR-7a, BR-7b, BR-13, BR-14,
BR-18, BR-20 to BR-22): examples and the properties of the amended unit 2 design."""

from __future__ import annotations

import importlib.util
import json

from hypothesis import given, strategies as st

from glossary_strategies import GLOSSARY, PROD, ROOT, UAT, FakeOpenMetadata, all_terms, column, raw_tables, table, term
from glossary_mcp import catalog, changes, scoring, service
from glossary_mcp.catalog import LAYER_CLASSIFICATION, LIFECYCLE_CLASSIFICATION, LIFECYCLES, LAYERS
from test_glossary_changes import SCHEMAS, check_against, lineage_world, om, orders_raw, plan, tool

ORDERS = f"{PROD}.tpch_orders"
KEY = f"{GLOSSARY}.order key"
SPEC = importlib.util.spec_from_file_location("glossary_certify_onboarding", ROOT / "scripts/operations/glossary-certify.py")
certify = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(certify)

layers = st.one_of(st.none(), st.sampled_from(LAYERS))
lifecycles = st.one_of(st.none(), st.sampled_from(LIFECYCLES))
descriptions = st.one_of(st.none(), st.sampled_from(("", "  ", "\n", "One row per order with its customer.", "x")))


@st.composite
def onboarding_tables(draw):
    """Any table, with any (or no) layer, lifecycle and description."""
    raw = draw(raw_tables())
    raw["tags"] = [t for t in raw["tags"] if not t["tagFQN"].startswith((LAYER_CLASSIFICATION + ".", LIFECYCLE_CLASSIFICATION + "."))]
    layer, lifecycle, description = draw(layers), draw(lifecycles), draw(descriptions)
    for classification, value in ((LAYER_CLASSIFICATION, layer), (LIFECYCLE_CLASSIFICATION, lifecycle)):
        if value:
            raw["tags"].append({"tagFQN": f"{classification}.{value}", "source": "Classification", "labelType": "Manual", "state": "Confirmed"})
    raw.pop("description", None)
    if description is not None:
        raw["description"] = description
    raw["fullyQualifiedName"] = f"{PROD}.t{draw(st.integers(0, 10_000))}"
    return raw


def scores_of(raws):
    terms = {fqn: catalog.term_from_json(raw) for fqn, raw in all_terms().items()}
    return [scoring.score_table(catalog.table_from_json(raw), terms, None) for raw in raws]


# Properties ---------------------------------------------------------------------------------------
@given(onboarding_tables())
def test_onboarded_iff_layer_lifecycle_and_description(raw):
    t = catalog.table_from_json(raw)
    oracle = bool(t.layer) and bool(t.lifecycle) and bool((raw.get("description") or "").strip())
    assert t.onboarded == oracle == (t.onboarding_missing == ())
    assert t.retired == (t.lifecycle in ("EOL", "Obsolete"))


@given(st.lists(onboarding_tables(), max_size=6, unique_by=lambda r: r["fullyQualifiedName"]))
def test_no_retired_table_in_focus_without_the_flag(raws):
    tables = [catalog.table_from_json(r) for r in raws]
    kept, left = scoring.split_retired(tables, include_retired=False)
    assert not any(t.retired for t in kept) and all(t.retired for t in left) and len(kept) + len(left) == len(tables)
    assert scoring.split_retired(tables, include_retired=True) == (tables, [])
    focus = {t.fqn for t in kept}
    items = scoring.queue([s for s in scores_of(raws) if s.table in focus], {}, 100)
    assert {i["table"] for i in items} <= focus


@given(st.lists(onboarding_tables(), max_size=6, unique_by=lambda r: r["fullyQualifiedName"]), st.integers(1, 20))
def test_every_onboard_item_comes_before_every_improve_item(raws, limit):
    items = scoring.queue(scores_of(raws), {}, limit)
    kinds = [i["kind"] for i in items]
    assert kinds == sorted(kinds, key=lambda k: k != "onboard")
    assert len({i["table"] for i in items}) == len(items)  # a table to onboard gets only its onboard item


@given(onboarding_tables())
def test_not_onboarded_or_not_active_is_never_eligible(raw):
    s = scores_of([raw])[0]
    t = catalog.table_from_json(raw)
    if not t.onboarded or t.lifecycle != "Active":
        assert not s.eligible
    assert s.onboarded == t.onboarded and s.lifecycle == t.lifecycle


@given(st.text(alphabet=" \t\n\r", max_size=5))
def test_a_blank_description_always_blocks(blank):
    fake = om()
    result = plan(fake, [{"kind": "set_table_description", "table": ORDERS, "description": blank}])
    assert result["blocked"] and result["items"] == []
    assert any(f["rule"] == "GR-9" for f in result["findings"])


@given(st.sampled_from(LAYERS), st.sampled_from(LIFECYCLES), st.sampled_from(("One row per order.", "Orders with their customer and date.")))
def test_onboarding_round_trip(layer, lifecycle, description):
    fake = om(orders_raw(layer=None, lifecycle=None, description=None))
    items = [{"kind": "set_table_layer", "table": ORDERS, "layer": layer},
             {"kind": "set_table_lifecycle", "table": ORDERS, "lifecycle": lifecycle},
             {"kind": "set_table_description", "table": ORDERS, "description": description}]
    change_set = plan(fake, items)
    assert len(change_set["items"]) == 1 and change_set["items"][0]["tool"] == "patch_entity"  # one table patch (BR-14)
    assert tool(fake, service.verify_changes, change_set)["result"]["items"][0]["status"] == "missing"
    fake.run(change_set)
    assert tool(fake, service.verify_changes, change_set)["result"]["all_applied"]
    t = catalog.table_from_json(fake.tables[ORDERS])
    assert (t.layer, t.lifecycle, t.description, t.onboarded) == (layer, lifecycle, description, True)
    assert plan(fake, items)["items"] == []  # planned again: nothing left to do
    lifecycle_tags = [x for x in fake.tables[ORDERS]["tags"] if x["tagFQN"].startswith(LIFECYCLE_CLASSIFICATION + ".")]
    assert len(lifecycle_tags) == 1  # one lifecycle, replaced, never added twice


# Examples -----------------------------------------------------------------------------------------
def test_values_are_checked_and_long_descriptions_warn():
    fake = om()
    bad = plan(fake, [{"kind": "set_table_layer", "table": ORDERS, "layer": "Platinum"},
                      {"kind": "set_table_lifecycle", "table": ORDERS, "lifecycle": "Retired"}])
    assert bad["blocked"] and {f["message"].split(" is one")[0] for f in bad["findings"]} == {"layer", "lifecycle"}
    long = plan(fake, [{"kind": "set_table_description", "table": ORDERS, "description": "word " * 130}])
    assert not long["blocked"] and long["items"] and any(f["severity"] == "warn" and "meant to be short" in f["message"] for f in long["findings"])


def test_lifecycle_change_keeps_the_other_tags():
    fake = om(orders_raw(tags=[f"{GLOSSARY}.order"]))
    fake.run(plan(fake, [{"kind": "set_table_lifecycle", "table": ORDERS, "lifecycle": "EOL"}]))
    t = catalog.table_from_json(fake.tables[ORDERS])
    assert (t.lifecycle, t.layer, t.environment, t.product, t.entity_terms) == ("EOL", "Silver", "prod", "default", (f"{GLOSSARY}.order",))


def test_table_overview_reports_onboarding():
    fake = om(orders_raw(layer=None, lifecycle=None, description=None))
    result = tool(fake, service.table_overview, ORDERS)["result"]
    assert result["onboarding"] == {"layer": None, "layer_proposal": "Silver", "lifecycle": None, "description": "",
                                    "onboarded": False, "missing": ["layer", "lifecycle", "description"], "retired": False}
    retired = om(orders_raw(lifecycle="EOL"))
    envelope = tool(retired, service.table_overview, ORDERS)
    assert envelope["result"]["onboarding"]["retired"] and any("lifecycle EOL: not in focus" in n for n in envelope["notes"])


def test_queue_and_score_leave_retired_tables_out_unless_asked():
    fresh = table("tpch_nation", [column("n_nationkey")], layer=None, lifecycle=None, description=None)
    old = table("tpch_old", [column("x")], lifecycle="Obsolete", certified_expiry=1)
    fake = om(orders_raw(), fresh, old)
    envelope = tool(fake, service.work_queue, "default", "prod", 10)
    queue = envelope["result"]["queue"]
    assert queue[0] == {"kind": "onboard", "table": fresh["fullyQualifiedName"], "missing": ["layer", "lifecycle", "description"],
                        "actions": ["onboard: confirm layer, lifecycle, description with the owner"]}
    assert all(i["table"] != old["fullyQualifiedName"] for i in queue)
    assert any(n.startswith("left out, retired: ") and "tpch_old (Obsolete, certified: left as is)" in n for n in envelope["notes"])
    scored = tool(fake, service.score, "default", "prod")["result"]
    assert scored["totals"]["tables"] == 2
    with_retired = tool(fake, service.score, "default", "prod", True)["result"]
    assert with_retired["totals"]["tables"] == 3
    old_score = next(s for s in with_retired["tables"] if s["table"] == old["fullyQualifiedName"])
    assert not old_score["eligible"] and "lifecycle Obsolete: only Active tables are certified" in old_score["reasons"]
    assert tool(fake, service.validate_product, "default", "prod")["result"]["totals"]["tables"] == 2


def test_propagation_leaves_retired_targets_out_unless_asked():
    fake, mv = lineage_world()
    fake.tables[mv["fullyQualifiedName"]]["tags"].append(
        {"tagFQN": f"{LIFECYCLE_CLASSIFICATION}.EOL", "source": "Classification", "labelType": "Manual", "state": "Confirmed"})
    fake.tables[mv["fullyQualifiedName"]]["tags"] = [t for t in fake.tables[mv["fullyQualifiedName"]]["tags"]
                                                     if t["tagFQN"] != f"{LIFECYCLE_CLASSIFICATION}.Active"]
    envelope = tool(fake, service.propagation_candidates, ORDERS, "both", 2)
    result = envelope["result"]
    assert not any(c["to_column"].startswith(mv["fullyQualifiedName"]) for c in result["candidates"])
    assert result["retired_targets"] and result["multi_source_columns"] == []
    assert any(n.startswith("left out, retired targets: ") for n in envelope["notes"])
    included = tool(fake, service.propagation_candidates, ORDERS, "both", 2, True)["result"]
    assert any(c["to_column"].startswith(mv["fullyQualifiedName"]) for c in included["candidates"]) and included["multi_source_columns"]


def test_copy_to_uat_carries_lifecycle_and_description():
    prod = orders_raw(lifecycle="Active", description="One row per order.")
    uat = table("tpch_orders", [column("o_orderkey")], schema=UAT, environment="uat", layer=None, lifecycle=None, description=None)
    fake = om(prod, uat)
    fake.run(tool(fake, service.plan_copy_to_uat, ORDERS, None)["result"])
    copied = catalog.table_from_json(fake.tables[f"{UAT}.tpch_orders"])
    assert (copied.layer, copied.lifecycle, copied.description) == ("Silver", "Active", "One row per order.")


def test_onboarding_calls_match_openmetadata_mcp_schemas():
    fake = om(orders_raw(layer=None, lifecycle=None, description=None))
    change_set = plan(fake, [{"kind": "set_table_layer", "table": ORDERS, "layer": "Silver"},
                             {"kind": "set_table_lifecycle", "table": ORDERS, "lifecycle": "Active"},
                             {"kind": "set_table_description", "table": ORDERS, "description": "One row per order."}])
    for item in change_set["items"]:
        check_against(SCHEMAS[item["tool"]], item["arguments"])
        ops = json.loads(item["arguments"]["patch"])
        assert {o["path"] for o in ops} == {"/tags", "/description"}


def certify_world():
    key_description = all_terms()[KEY]["description"]
    good = table("good", [column("a", description=key_description, tags=[KEY])])
    fresh = table("fresh", [column("a", description=key_description, tags=[KEY])], description=None)
    eol = table("eol", [column("a", description=key_description, tags=[KEY])], lifecycle="EOL", certified_expiry=10**13)
    fake = FakeOpenMetadata([good, fresh, eol], list(all_terms().values()))
    fake.patches = []
    fake.patch = lambda path, ops: fake.patches.append((next(t["name"] for t in fake.tables.values() if t["id"] == path.rsplit("/", 1)[1]),
                                                         [o["op"] for o in ops]))
    return fake


def test_certify_leaves_retired_tables_as_they_are_unless_asked(capsys):
    fake = certify_world()
    assert certify.main(["default"], client=fake, now_ms=1_800_000_000_000) == 0
    out = capsys.readouterr().out
    assert fake.patches == [("good", ["add"])]  # fresh is not onboarded (no description); eol is left as is
    assert "none   starrocks_prod.lakehouse.default_lh.fresh: not onboarded: description not set" in out
    assert "left out, retired: starrocks_prod.lakehouse.default_lh.eol (EOL, certified: left as is)" in out
    fake.patches.clear()
    assert certify.main(["default", "--include-retired"], client=fake, now_ms=1_800_000_000_000) == 0
    assert ("eol", ["remove"]) in fake.patches
