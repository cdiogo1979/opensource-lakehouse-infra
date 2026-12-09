"""Field mapping and model selection (BR-4.2, BR-4.3, BR-5)."""

import copy

import yaml

from sync_strategies import ROOT, access, mapping

MODEL = yaml.safe_load((ROOT / "tests/metabase_sync/fixtures/tpch-excerpt.yml").read_text())
PROD = access.ConnectionRef("default", "prod", "lakehouse", "default_lh")
UAT = access.ConnectionRef("default", "uat", "lakehouse_uat", "default_lhuat")


def fields(plan):
    return {(f.table, f.column): f for f in plan.fields}


def test_tables_fields_keys_and_visibility():
    plan = mapping.map_models([("tpch", "semantic_models/tpch/tpch.yml", MODEL)], PROD)
    assert [t.table for t in plan.tables] == ["tpch_lineitem", "tpch_orders", "tpch_partsupp"]
    assert plan.tables[0].description == "One row per line of an order."
    found = fields(plan)
    assert found[("tpch_orders", "o_orderkey")].semantic_type == "type/PK"
    order = found[("tpch_lineitem", "l_orderkey")]
    assert (order.semantic_type, order.fk_target, order.display_name) == ("type/FK", ("tpch_orders", "o_orderkey"), "Order")
    # Composite keys and composite relationships give no key types.
    assert found[("tpch_partsupp", "ps_partkey")].semantic_type is None
    assert found[("tpch_lineitem", "l_partkey")].semantic_type is None
    assert found[("tpch_lineitem", "l_comment")].visibility == "details-only"
    assert found[("tpch_lineitem", "l_discount")].visibility == "normal"
    assert found[("tpch_partsupp", "ps_suppkey")].display_name == "ps_suppkey"  # no display name: the field name


def test_skips_name_their_reason():
    plan = mapping.map_models([("tpch", "semantic_models/tpch/tpch.yml", MODEL)], PROD)
    reasons = {skip.key: skip.reason for skip in plan.skips}
    assert reasons["tpch.tpch_lineitem.net_price"].startswith("computed field")
    assert reasons["tpch.lineitem_partsupp"] == "composite relationship: not expressible in Metabase"
    assert "function PERCENTILE_APPROX() is not supported" in reasons["tpch.tpch_lineitem.median_price"]
    assert [m.key for m in plan.metrics] == ["tpch.tpch_lineitem.revenue", "tpch.tpch_lineitem.returned_revenue", "tpch.tpch_orders.orders"]


def test_sources_outside_the_connection_are_skipped():
    plan = mapping.map_models([("tpch", "semantic_models/tpch/tpch.yml", MODEL)], UAT)
    assert not plan.tables and not plan.metrics
    assert all("source outside the connection default (uat)" == s.reason for s in plan.skips if s.key.count(".") == 1)


def test_rewritten_model_maps_to_the_uat_connection():
    rewritten = copy.deepcopy(MODEL)
    for dataset in rewritten["datasets"]:
        dataset["source"] = dataset["source"].replace("lakehouse.default_lh.", "lakehouse_uat.default_lhuat.")
    plan = mapping.map_models([("tpch", "x.yml", rewritten)], UAT)
    assert len(plan.tables) == 3


def test_first_model_by_path_wins_a_table():
    other = {"version": "1", "name": "other", "datasets": [{"name": "orders", "source": "lakehouse.default_lh.tpch_orders", "fields": []}]}
    plan = mapping.map_models([("tpch", "semantic_models/b/tpch.yml", MODEL), ("other", "semantic_models/a/other.yml", other)], PROD)
    reasons = {s.key: s.reason for s in plan.skips}
    assert reasons["tpch.tpch_orders"] == "table tpch_orders is already described by model other"
    assert "tpch_orders" in {t.table for t in plan.tables}
