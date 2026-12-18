"""Latest lineage mapping (BR-6, BR-7): examples and properties (PBT-02, PBT-03, PBT-07)."""

from hypothesis import given, strategies as st

from om_strategies import gold_rows, lineage_model as lm, scopes, tables

SCOPE = frozenset({("lakehouse", "default_lh"), ("lakehouse_uat", "default_lhuat")})


def test_one_edge_per_input_with_that_inputs_columns():
    rows = [lm.TableRow("lakehouse", "default_lh", "silver_orders", last_dag_id="default-main-tpch_medallion",
                        last_task_id="submit_silver", last_run_id="r1",
                        input_tables="lakehouse.default_lh.bronze_orders, lakehouse.default_lh.bronze_customer")]
    cols = [
        lm.ColumnRow("lakehouse", "default_lh", "silver_orders", "o_custkey",
                     "lakehouse.default_lh.bronze_customer.c_custkey, lakehouse.default_lh.bronze_orders.o_custkey", "DIRECT IDENTITY"),
        lm.ColumnRow("lakehouse", "default_lh", "silver_orders", "o_total", "lakehouse.default_lh.bronze_orders.o_totalprice", "DIRECT TRANSFORMATION"),
        lm.ColumnRow("lakehouse", "default_lh", "silver_orders", "loaded_at", None, None),
    ]
    edges, report = lm.to_edges(rows, cols, SCOPE)
    assert [e.key for e in edges] == [
        ("lakehouse.default_lh.bronze_customer", "lakehouse.default_lh.silver_orders"),
        ("lakehouse.default_lh.bronze_orders", "lakehouse.default_lh.silver_orders"),
    ]
    customer, orders = edges
    assert customer.columns == (lm.ColumnLineage(("c_custkey",), "o_custkey", "DIRECT IDENTITY"),)
    assert orders.columns == (lm.ColumnLineage(("o_custkey",), "o_custkey", "DIRECT IDENTITY"),
                              lm.ColumnLineage(("o_totalprice",), "o_total", "DIRECT TRANSFORMATION"))
    assert orders.pipeline == "default-main-tpch_medallion"
    assert orders.description.startswith(lm.MARKER) and "task submit_silver" in orders.description
    assert report.ignored_rows == 0 and report.skipped_inputs == []


def test_dev_targets_are_ignored_and_dev_inputs_skipped():
    rows = [lm.TableRow("lakehouse_dev", "default_lhdev", "t", input_tables="lakehouse_dev.default_lhdev.s"),
            lm.TableRow("lakehouse", "default_lh", "t", input_tables="lakehouse_dev.default_lhdev.s, lakehouse.default_lh.s")]
    edges, report = lm.to_edges(rows, [], SCOPE)
    assert [e.key for e in edges] == [("lakehouse.default_lh.s", "lakehouse.default_lh.t")]
    assert report.ignored_rows == 1 and report.skipped_inputs == ["lakehouse_dev.default_lhdev.s"]


def test_stale_edges_examples():
    latest, _ = lm.to_edges([lm.TableRow("lakehouse", "default_lh", "t", input_tables="lakehouse.default_lh.a")], [], SCOPE)
    published = [("lakehouse.default_lh.a", "lakehouse.default_lh.t"),     # still current
                 ("lakehouse.default_lh.b", "lakehouse.default_lh.t"),     # input dropped by the latest write
                 ("lakehouse.default_lh.a", "lakehouse.default_lh.gone")]  # target no longer in the gold rows
    assert lm.stale_edges(published, latest) == [("lakehouse.default_lh.a", "lakehouse.default_lh.gone"),
                                                 ("lakehouse.default_lh.b", "lakehouse.default_lh.t")]


def test_only_marked_edges_are_platform_edges():
    assert lm.is_platform_edge(lm.SOURCE, f"{lm.MARKER}; task x")
    assert not lm.is_platform_edge("ViewLineage", lm.MARKER)
    assert not lm.is_platform_edge(lm.SOURCE, "someone's note")
    assert not lm.is_platform_edge(lm.SOURCE, None)


@given(st.lists(tables, max_size=6, unique=True))
def test_names_round_trip_through_the_gold_join_format(names):
    joined = lm.SEPARATOR.join(t.dotted for t in names) or None
    assert tuple(lm.parse_table(n) for n in lm.split_names(joined)) == tuple(names)


@given(gold_rows(), scopes, st.randoms())
def test_edges_do_not_depend_on_row_order(rows, scope, rnd):
    table_rows, column_rows = rows
    shuffled_t, shuffled_c = list(table_rows), list(column_rows)
    rnd.shuffle(shuffled_t)
    rnd.shuffle(shuffled_c)
    assert lm.to_edges(table_rows, column_rows, scope)[0] == lm.to_edges(shuffled_t, shuffled_c, scope)[0]


@given(gold_rows(), scopes)
def test_edges_stay_in_scope_and_columns_belong_to_their_input(rows, scope):
    table_rows, column_rows = rows
    edges, _ = lm.to_edges(table_rows, column_rows, scope)
    inputs_of = {(c.catalog, c.namespace, c.table_name, c.column_name): lm.split_names(c.input_columns) for c in column_rows}
    for edge in edges:
        assert edge.from_table != edge.to_table
        assert (edge.from_table.catalog, edge.from_table.namespace) in scope
        assert (edge.to_table.catalog, edge.to_table.namespace) in scope
        for pair in edge.columns:
            listed = inputs_of[(edge.to_table.catalog, edge.to_table.namespace, edge.to_table.table, pair.to_column)]
            assert all(f"{edge.from_table.dotted}.{name}" in listed for name in pair.from_columns)
    assert len({e.key for e in edges}) == len(edges)


@given(gold_rows(), scopes, st.lists(st.tuples(tables, tables), max_size=6))
def test_stale_edges_invariants(rows, scope, extra):
    latest, _ = lm.to_edges(*rows, scope)
    published = [e.key for e in latest] + [(a.dotted, b.dotted) for a, b in extra]
    stale = lm.stale_edges(published, latest)
    assert set(stale) <= set(published)
    assert not set(stale) & {e.key for e in latest}
    assert lm.stale_edges([e.key for e in latest], latest) == []
