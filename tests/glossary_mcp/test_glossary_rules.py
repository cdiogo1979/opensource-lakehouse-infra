"""glossary-mcp catalog, rules and scoring (BR-1 to BR-8, BR-19 to BR-22): examples and properties."""

from __future__ import annotations

from hypothesis import given, strategies as st

from glossary_strategies import GLOSSARY, PROD, TERMS, all_terms, caller, column, profiles, raw_tables, table, term
from glossary_mcp import catalog, rules, scoring
from glossary_mcp.catalog import NOT_RELEVANT, OBSOLETE

KEY, CUSTOMER = f"{GLOSSARY}.order key", f"{GLOSSARY}.customer key"


def terms() -> dict[str, catalog.Term]:
    return {f: catalog.term_from_json(t) for f, t in all_terms().items()}


def orders(*extra: dict, description=True) -> catalog.Table:
    t = terms()
    base = [column("o_orderkey", description=t[KEY].description if description else "", tags=[KEY]),
            column("o_custkey", description=t[CUSTOMER].description, tags=[CUSTOMER]),
            column("o_comment", "VARCHAR", "Not relevant: free text", [NOT_RELEVANT]),
            column("_file", "VARCHAR"), column("_pos")]
    return catalog.table_from_json(table("tpch_orders", base + list(extra)))


# Catalog ------------------------------------------------------------------------------------------
def test_column_states_and_iceberg_columns():
    t = orders(column("o_old", tags=[KEY, OBSOLETE]), column("o_new"), column("o_bad", tags=[KEY, NOT_RELEVANT]))
    states = {c.name: c.state for c in t.columns}
    assert states == {"o_orderkey": "mapped", "o_custkey": "mapped", "o_comment": "not_relevant", "_file": "unmapped", "_pos": "unmapped",
                      "o_old": "obsolete", "o_new": "unmapped", "o_bad": "invalid"}
    assert [c.name for c in t.columns if not c.counted] == ["_file", "_pos"]
    assert t.product == "default" and t.environment == "prod" and (t.layer, t.lifecycle, t.description) == ("Silver", "Active", "Test table.")


def test_profile_and_term_shapes():
    raw = {"profile": {"rowCount": 15000.0, "profileSample": 10.0, "profileSampleType": "PERCENTAGE"},
           "columns": [{"name": "o_orderkey", "profile": {"valuesCount": 1481.0, "duplicateCount": 0.0, "nullProportion": 0.0,
                                                          "distinctCount": 1481.0, "distinctProportion": 1.0, "min": 98, "max": 60000}}]}
    profile = catalog.profile_from_json(raw)
    assert profile.sampled and profile.row_count == 15000 and profile.columns["o_orderkey"].duplicates == 0
    t = catalog.term_from_json(term("order key", term_type="identifier", relations=[("identifies", f"{GLOSSARY}.order")], core_of="default"))
    assert (t.term_type, t.core_of, t.related("identifies")) == ("identifier", "default", (f"{GLOSSARY}.order",))


# Rules --------------------------------------------------------------------------------------------
def test_findings_per_rule():
    t = orders(column("o_dup", tags=[KEY]), column("o_old", tags=[CUSTOMER, OBSOLETE]), column("o_x", tags=[KEY, NOT_RELEVANT]),
               column("o_nr", tags=[NOT_RELEVANT]), description=False)
    found = {(f.rule, f.severity, f.columns) for f in rules.table_findings(t, terms())}
    assert ("GR-5", "block", ("o_orderkey", "o_dup")) in found
    assert ("GR-3", "block", ("o_x",)) in found
    assert ("GR-3", "warn", ("o_nr",)) in found
    assert ("GR-4", "warn", ("o_orderkey",)) in found
    assert not any(f[0] == "GR-5" and "o_old" in f[2] for f in found)  # obsolete may share


def test_layer_proposal():
    proposal = lambda name, kind="Iceberg": rules.propose_layer(catalog.table_from_json(table(name, [column("a")], kind=kind)))
    assert proposal("tpch_orders_db_brz") == "Bronze"
    assert proposal("mv_tpch_current", "MaterializedView") == "Gold"
    assert proposal("tpch_orders") == "Silver"


def test_core_terms_are_changed_only_by_their_owners():
    core = catalog.term_from_json(term("customer", core_of="default"))
    assert rules.core_finding(core, caller()) is None
    finding = rules.core_finding(core, caller("olga", "audit-owner"))
    assert finding.severity == "block" and "core term of product default" in finding.message


def entity_setup(duplicates=0.0, upstream_function="DIRECT IDENTITY", sql=None):
    entity = catalog.term_from_json(term("order", term_type="entity", relations=[("identifiedBy", KEY)]))
    key = catalog.term_from_json(term("order key", term_type="identifier", relations=[("identifies", entity.fqn)]))
    t = orders()
    profile = catalog.Profile(15000, 10.0, {"o_orderkey": catalog.ColumnProfile(1481, 0.0, 1481, 1.0, duplicates, 1, 9)})
    edge = catalog.Edge((f"{PROD}.tpch_orders_db_brz.o_orderkey",), f"{t.fqn}.o_orderkey", upstream_function, "SparkLineage", sql)
    return t, entity, {**terms(), entity.fqn: entity, KEY: key}, profile, [edge]


def test_entity_check_verdicts():
    t, entity, all_, profile, upstream = entity_setup()
    check = rules.check_entity(t, entity, all_, profile, None, upstream, {})
    assert (check.verdict, check.identifiers) == ("likely", ("o_orderkey",))  # sampled profile: likely at best
    t, entity, all_, profile, upstream = entity_setup(duplicates=3.0)
    assert rules.check_entity(t, entity, all_, profile, None, upstream, {}).verdict == "fails"
    t, entity, all_, profile, upstream = entity_setup(upstream_function="DIRECT AGGREGATION")
    assert rules.check_entity(t, entity, all_, profile, None, upstream, {}).verdict == "fails"
    t, entity, all_, profile, upstream = entity_setup(upstream_function=None, sql="SELECT k, count(*) FROM x GROUP BY k")
    assert "GROUP BY" in rules.check_entity(t, entity, all_, profile, None, upstream, {}).reasons[0]
    t, entity, all_, _, _ = entity_setup()
    check = rules.check_entity(t, entity, all_, None, None, [], {})
    assert check.verdict == "likely" and len(check.unknowns) == 2
    assert rules.check_entity(t, catalog.term_from_json(term("order", term_type="entity")), terms(), None, None, [], {}).verdict == "fails"


# Scoring ------------------------------------------------------------------------------------------
def test_score_and_certify_plan():
    t = orders(column("o_status", tags=[f"{GLOSSARY}.status"]), column("o_date", tags=[f"{GLOSSARY}.order date"]),
               column("o_price", tags=[f"{GLOSSARY}.total price"]))
    s = scoring.score_table(t, terms(), None)
    assert (s.counted, s.mapped, s.not_relevant, s.unmapped) == (6, 5, 1, 0)
    assert s.coverage == 1.0 and s.meaningful == 1.0 and s.eligible
    low = scoring.score_table(orders(column("a"), column("b")), terms(), None)
    assert not low.eligible and low.reasons[0].startswith("coverage 60%")
    now = 10**12
    certified_low = scoring.TableScore(**{**low.__dict__, "certified": True})
    expiring = scoring.TableScore(**{**s.__dict__, "certified": True, "expiry": now + 3600_000})
    plan = {a.table + str(i): a.action for i, a in enumerate(scoring.certify_plan([s, certified_low, expiring], now))}
    assert list(plan.values()) == ["set", "remove", "renew"]


def test_queue_orders_closest_first():
    t = terms()
    near = scoring.score_table(catalog.table_from_json(table("near", [column(f"c{i}", tags=[KEY] if i == 0 else [NOT_RELEVANT]) for i in range(8)]
                                                                 + [column("x")])), t, None)
    far = scoring.score_table(catalog.table_from_json(table("far", [column("x"), column("y"), column("z", tags=[NOT_RELEVANT])])), t, None)
    items = scoring.queue([far, near], {f"{PROD}.far": 2}, 10)
    assert [i["table"].rsplit(".", 1)[1] for i in items] == ["near", "far"]
    assert "1 more column(s)" in items[0]["actions"][0] and "2 column(s) are one accepted propagation away" in items[1]["actions"][1]


@given(raw_tables())
def test_coverage_bounds_and_counts(raw):
    """PBT-03 invariant: 0 <= coverage, meaningful <= 1; each counted column counted once."""
    s = scoring.score_table(catalog.table_from_json(raw), terms(), None)
    assert 0 <= s.coverage <= 1 and (s.meaningful is None or 0 <= s.meaningful <= 1)
    assert s.mapped + s.not_relevant + s.obsolete + s.unmapped + s.invalid == s.counted
    assert s.counted == sum(1 for c in raw["columns"] if c["name"] not in ("_file", "_pos"))


@given(raw_tables(), st.lists(st.sampled_from(("_file", "_pos")), unique=True, min_size=1))
def test_iceberg_columns_change_nothing(raw, extra):
    """Invariant: adding Iceberg metadata columns leaves the score as it is."""
    raw["columns"] = [c for c in raw["columns"] if c["name"] not in extra]
    before = scoring.score_table(catalog.table_from_json(raw), terms(), None)
    raw["columns"] += [column(name, "VARCHAR") for name in extra]
    after = scoring.score_table(catalog.table_from_json(raw), terms(), None)
    assert (before.coverage, before.eligible, before.counted) == (after.coverage, after.eligible, after.counted)


@given(raw_tables(), st.data())
def test_marking_an_unmapped_column_never_lowers_coverage(raw, data):
    """Invariant: a status on an unmapped column raises or keeps coverage."""
    unmapped = [c for c in raw["columns"] if not c["tags"] and c["name"] not in ("_file", "_pos")]
    before = scoring.score_table(catalog.table_from_json(raw), terms(), None).coverage
    if unmapped:
        data.draw(st.sampled_from(unmapped))["tags"] = [{"tagFQN": OBSOLETE, "source": "Classification"}]
    assert scoring.score_table(catalog.table_from_json(raw), terms(), None).coverage >= before


@given(raw_tables())
def test_one_live_term_rule_matches_a_pairwise_check(raw):
    """Oracle: GR-5 is found exactly when two counted, live, singly-mapped columns share a term."""
    t = catalog.table_from_json(raw)
    flagged = {frozenset(f.columns) for f in rules.table_findings(t, terms()) if f.rule == "GR-5"}
    live = [c for c in t.columns if c.counted and c.state == "mapped"]
    expected = {frozenset(d.name for d in live if d.term == c.term) for c in live}
    assert flagged == {group for group in expected if len(group) > 1}


@given(profiles)
def test_identical_profiles_are_never_derivative(p):
    from glossary_mcp import evidence

    assert evidence.compare_profiles(p, "integer", p, "integer").verdict == "same"
    assert evidence.compare_profiles(p, "integer", p, "string").verdict == "derivative"


def test_terms_fixture_covers_the_strategy_terms():
    assert set(all_terms()) == set(TERMS)
