"""Metric compiler (BR-6): every real metric compiles; the grammar round-trips (PBT-02)."""

import json

import pytest
from hypothesis import given

from sync_strategies import ROOT, metric_compiler as mc, metrics

FIXTURE = json.loads((ROOT / "tests/metabase_sync/fixtures/ossie-metrics.json").read_text())["metrics"]


@pytest.mark.parametrize("metric", FIXTURE, ids=[m["key"] for m in FIXTURE])
def test_every_tpch_and_audit_metric_compiles(metric):
    columns = {name: index + 1 for index, name in enumerate(metric["columns"])}
    tree = mc.parse(metric["sql"])
    assert mc.parse(mc.render(tree)) == tree
    compiled = mc.compile_metric(metric["sql"], columns)
    assert isinstance(compiled, list) and compiled


def test_there_are_92_metrics_in_the_fixture():
    assert len(FIXTURE) == 92


@given(metrics)
def test_render_then_parse_gives_the_same_tree(tree):
    assert mc.parse(mc.render(tree)) == tree


COLUMNS = {"amount": 1, "discount": 2, "state": 3, "failed": 4, "actor": 5, "kind": 6}


@pytest.mark.parametrize("sql, mbql", [
    ("COUNT(*)", ["count"]),
    ("SUM(amount * (1 - discount))", ["sum", ["*", ["field", 1, None], ["-", 1, ["field", 2, None]]]]),
    ("COUNT(actor)", ["count-where", ["not-null", ["field", 5, None]]]),
    ("COUNT(DISTINCT actor)", ["distinct", ["field", 5, None]]),
    ("COUNT(CASE WHEN failed THEN 1 END)", ["count-where", ["=", ["field", 4, None], True]]),
    ("SUM(CASE WHEN state = 'R' THEN amount END)", ["sum-where", ["field", 1, None], ["=", ["field", 3, None], "R"]]),
    ("COUNT(DISTINCT CASE WHEN kind IN ('a', 'b') THEN actor END)",
     ["distinct-where", ["field", 5, None], ["=", ["field", 6, None], "a", "b"]]),
    ("AVG(CASE WHEN NOT failed THEN amount END)", ["avg", ["case", [[["not", ["=", ["field", 4, None], True]], ["field", 1, None]]]]]),
    ("SUM(amount) / NULLIF(SUM(discount), 0)", ["/", ["sum", ["field", 1, None]], ["sum", ["field", 2, None]]]),
    ("SUM(amount) / 1000.0", ["/", ["sum", ["field", 1, None]], 1000.0]),
    ("COUNT(CASE WHEN actor IS NOT NULL AND state <> 'x' THEN 1 END)",
     ["count-where", ["and", ["not-null", ["field", 5, None]], ["!=", ["field", 3, None], "x"]]]),
    ("COUNT(DISTINCT CONCAT(kind, '.', COALESCE(actor, '')))",
     ["distinct", ["concat", ["field", 6, None], ".", ["coalesce", ["field", 5, None], ""]]]),
])
def test_translation_table(sql, mbql):
    assert mc.compile_metric(sql, COLUMNS) == mbql


@pytest.mark.parametrize("sql, reason", [
    ("SUM(YEAR(amount))", "function YEAR() is not supported"),
    ("SUM(CASE WHEN failed THEN 1 ELSE 0 END)", "ELSE"),
    ("SUM(amount) FROM t", "unexpected FROM"),
    ("SUM(nope)", "column nope is not in the dataset"),
    ("NULLIF(SUM(amount), 0)", "only as a divisor"),
    ("SUM(SUM(amount))", "aggregate inside an aggregate"),
    ("amount", "expected an aggregate"),
    ("SUM(amount); DROP TABLE x", "unsupported character"),
    ("AVG(DISTINCT amount)", "AVG(DISTINCT"),
])
def test_unsupported_constructs_are_named(sql, reason):
    with pytest.raises(mc.CompileError, match=reason.replace("(", r"\(").replace(")", r"\)")):
        mc.compile_metric(sql, COLUMNS)
