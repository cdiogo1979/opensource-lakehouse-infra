"""Domains and data products (intent 20261218-openmetadata-data-products; BR-D2 to BR-D6).

Example tests plus properties (PBT-03): a plan converges and a second plan is empty, hand-made
entities are never touched, a domain is never deleted while a data product would stay in it,
and a data product's asset changes give exactly the wanted assets.
"""

from dataclasses import replace

from hypothesis import given, strategies as st

from om_strategies import access_model as am, product

LEVELS = {r: {e: "read" for e in ("prod", "uat", "dev")} for r in ("owner", "developer", "analyst", "writer")}
ADMINS = frozenset({"admin1"})


def items(*pairs):
    return [product(name, LEVELS, LEVELS, domain) for name, domain in pairs]


def managed_current(products, admins=ADMINS):
    return am.desired_catalog(products, admins)


EMPTY = am.Catalog({}, {})


def test_desired_catalog_groups_products_by_domain():
    catalog = am.desired_catalog(items(("default", "Sales & Supply Chain"), ("orders", "Sales & Supply Chain"), ("audit", "observability")), ADMINS)
    assert set(catalog.domains) == {"sales-supply-chain", "observability"}
    sales = catalog.domains["sales-supply-chain"]
    assert sales.display == "Sales & Supply Chain" and sales.owners == ADMINS
    assert sales.description == f"{am.MANAGED}: domain of the data products default, orders."
    assert catalog.data_products["audit"] == am.DataProductSpec("audit", "observability", f"{am.MANAGED}: The audit data product", "audit-owner")


def test_first_run_creates_domains_and_data_products():
    desired = am.desired_catalog(items(("default", "Sales & Supply Chain"), ("audit", "observability")), ADMINS)
    plan = am.plan_catalog(desired, EMPTY)
    assert plan == [
        am.CatalogChange("create", "domain", "observability"),
        am.CatalogChange("create", "domain", "sales-supply-chain"),
        am.CatalogChange("create", "data_product", "audit", "observability"),
        am.CatalogChange("create", "data_product", "default", "sales-supply-chain"),
    ]


def test_moving_todays_products_deletes_their_old_domains_last():
    # Today: each product is its own domain; after the merge they move (BR-D9).
    before = managed_current(items(("default", None), ("audit", None)))
    desired = am.desired_catalog(items(("default", "Sales & Supply Chain"), ("audit", "observability")), ADMINS)
    plan = am.plan_catalog(desired, before)
    actions = [(c.action, c.kind, c.name) for c in plan]
    assert actions.index(("move", "data_product", "audit")) < actions.index(("delete", "domain", "audit"))
    assert actions.index(("move", "data_product", "default")) < actions.index(("delete", "domain", "default"))
    assert am.plan_catalog(desired, am.apply_catalog(before, plan, desired)) == []


def test_a_hand_made_domain_is_used_not_managed():
    current = am.Catalog({"finance": am.DomainSpec("finance", "Finance", "made by Ana", frozenset())}, {})
    desired = am.desired_catalog(items(("sales", "Finance")), ADMINS)
    plan = am.plan_catalog(desired, current)
    assert am.CatalogChange("use", "domain", "finance") in plan
    assert not any(c.kind == "domain" and c.action in ("create", "update", "delete") for c in plan)


def test_a_hand_made_data_product_is_a_conflict_and_keeps_a_managed_domain():
    hand = am.DataProductSpec("sales", "old", "made by hand", "")
    current = am.Catalog({"old": am.DomainSpec("old", "old", "x", frozenset())}, {"sales": hand}, frozenset({"old"}), frozenset())
    desired = am.desired_catalog(items(("sales", "new")), ADMINS)
    plan = am.plan_catalog(desired, current)
    assert am.CatalogChange("conflict", "data_product", "sales", "old") in plan
    assert am.CatalogChange("keep", "domain", "old", "sales") in plan
    assert not any(c.action == "delete" for c in plan)


def test_removed_product_deletes_data_product_then_empty_domain():
    current = managed_current(items(("default", "Shared"), ("sales", "Shared"), ("gone", "Gone")))
    desired = am.desired_catalog(items(("default", "Shared"), ("sales", "Shared")), ADMINS)
    plan = am.plan_catalog(desired, current)
    assert plan[-2:] == [am.CatalogChange("delete", "data_product", "gone"), am.CatalogChange("delete", "domain", "gone")]


def test_admin_change_updates_every_managed_domain():
    current = managed_current(items(("default", None), ("audit", None)))
    desired = am.desired_catalog(items(("default", None), ("audit", None)), frozenset({"admin1", "admin2"}))
    assert [c.action for c in am.plan_catalog(desired, current)] == ["update", "update"]


def test_a_new_spelling_of_a_domain_is_a_note_not_an_update():
    # 2.1.1 ignores displayName changes on domains (Build and Test), so updating would never converge.
    before = managed_current(items(("audit", "Observability")))
    desired = am.desired_catalog(items(("audit", "observability")), ADMINS)
    assert am.plan_catalog(desired, before) == [am.CatalogChange("display", "domain", "observability", "Observability -> observability")]


def test_a_second_product_in_a_domain_updates_its_description():
    before = managed_current(items(("audit", "observability")))
    desired = am.desired_catalog(items(("audit", "observability"), ("probe", "observability")), ADMINS)
    plan = am.plan_catalog(desired, before)
    assert am.CatalogChange("update", "domain", "observability") in plan
    assert am.plan_catalog(desired, am.apply_catalog(before, plan, desired)) == []


def test_asset_changes():
    assert am.data_product_asset_changes({"a", "b"}, {"b", "c"}) == (["c"], ["a"])


# Properties ----------------------------------------------------------------------------------
names = st.sampled_from(("default", "audit", "sales", "orders", "risk"))
domains = st.sampled_from((None, "Shared", "observability", "Sales & Supply Chain", "Finance"))
product_sets = st.lists(st.tuples(names, domains), max_size=5, unique_by=lambda item: item[0]).map(lambda pairs: items(*pairs))
admin_sets = st.frozensets(st.sampled_from(("admin1", "admin2")), max_size=2)


@st.composite
def current_catalogs(draw):
    """A catalog an earlier run left, plus hand-made domains and data products (PBT-07)."""
    base = am.desired_catalog(draw(product_sets), draw(admin_sets))
    if draw(st.booleans()):  # an earlier spelling of the same slug (2.1.1 keeps the first display name)
        base = replace(base, domains={n: replace(d, display=d.display.upper()) for n, d in base.domains.items()})
    hand_domains = {n: am.DomainSpec(n, n.title(), "made by a person", frozenset())
                    for n in draw(st.sets(st.sampled_from(("finance", "shared", "people")), max_size=2)) if n not in base.domains}
    all_domains = sorted(set(base.domains) | set(hand_domains)) or ["finance"]
    hand_dps = {n: am.DataProductSpec(n, draw(st.sampled_from(all_domains)), "made by a person", "")
                for n in draw(st.sets(names, max_size=2)) if n not in base.data_products}
    if "finance" not in base.domains and "finance" not in hand_domains and any(d.domain == "finance" for d in hand_dps.values()):
        hand_domains["finance"] = am.DomainSpec("finance", "Finance", "made by a person", frozenset())
    return am.Catalog({**base.domains, **hand_domains}, {**base.data_products, **hand_dps}, base.managed_domains, base.managed_data_products)


@given(product_sets, admin_sets, current_catalogs())
def test_plan_never_touches_hand_made_entities(products, admins, current):
    desired = am.desired_catalog(products, admins)
    for change in am.plan_catalog(desired, current):
        if change.kind == "domain" and change.name in current.domains and change.name not in current.managed_domains:
            assert change.action == "use"
        if change.kind == "data_product" and change.name in current.data_products and change.name not in current.managed_data_products:
            assert change.action == "conflict"


@given(product_sets, admin_sets, current_catalogs())
def test_no_domain_is_deleted_while_a_data_product_would_stay_in_it(products, admins, current):
    desired = am.desired_catalog(products, admins)
    plan = am.plan_catalog(desired, current)
    after = am.apply_catalog(current, plan, desired)
    for change in plan:
        if change.kind == "domain" and change.action == "delete":
            assert change.name in current.managed_domains
            assert not any(spec.domain == change.name for spec in after.data_products.values())
            moves = [i for i, c in enumerate(plan) if c.kind == "data_product" and c.action in ("move", "delete")]
            assert all(i < plan.index(change) for i in moves)
    # No hand-made data product is lost with a domain (trial T-3).
    for name in set(current.data_products) - current.managed_data_products:
        assert name in after.data_products


@given(product_sets, admin_sets, current_catalogs())
def test_plan_converges_and_a_second_plan_is_quiet(products, admins, current):
    desired = am.desired_catalog(products, admins)
    after = am.apply_catalog(current, am.plan_catalog(desired, current), desired)
    for name, spec in desired.data_products.items():
        if name in after.managed_data_products:
            assert after.data_products[name] == spec
    for name, spec in desired.domains.items():
        if name in after.managed_domains:
            assert replace(after.domains[name], display=spec.display) == spec
    again = am.plan_catalog(desired, after)
    assert all(c.action in ("use", "conflict", "keep", "display") for c in again)
    assert am.plan_catalog(desired, am.apply_catalog(after, again, desired)) == again


@given(st.sets(st.sampled_from("abcdefg")), st.sets(st.sampled_from("abcdefg")))
def test_asset_changes_give_exactly_the_wanted_assets(current, wanted):
    add, remove = am.data_product_asset_changes(current, wanted)
    assert (current | set(add)) - set(remove) == wanted
    assert not set(add) & set(remove)


def test_desired_glossaries_one_per_domain_owned_by_its_products_owners():
    products = items(("default", "Sales & Supply Chain"), ("orders", "Sales & Supply Chain"), ("audit", "observability"))
    teams = {"default-owner": frozenset({"olga"}), "orders-owner": frozenset({"ana"}), "audit-owner": frozenset()}
    glossaries = am.desired_glossaries(products, teams)
    assert glossaries["sales-supply-chain"] == am.GlossarySpec(
        "sales-supply-chain", "Sales & Supply Chain", am.glossary_description("Sales & Supply Chain"), frozenset({"olga", "ana"}))
    assert glossaries["observability"].owners == frozenset()


def test_plan_glossaries_never_loses_terms_or_touches_hand_made_ones():
    desired = {"a": am.GlossarySpec("a", "A", "d", frozenset({"x"})), "b": am.GlossarySpec("b", "B", "d", frozenset())}
    current = {"b": am.GlossarySpec("b", "B", "made by a person", frozenset()), "c": am.GlossarySpec("c", "C", "d", frozenset()),
               "e": am.GlossarySpec("e", "E", "d", frozenset())}
    plan = am.plan_glossaries(desired, current, frozenset({"c", "e"}), {"c": 3})
    assert plan == [am.CatalogChange("create", "glossary", "a"), am.CatalogChange("conflict", "glossary", "b"),
                    am.CatalogChange("keep", "glossary", "c", "3 terms"), am.CatalogChange("delete", "glossary", "e")]


glossary_names = st.sets(st.sampled_from("abcdef"), max_size=6)


@given(glossary_names, glossary_names, glossary_names, st.dictionaries(st.sampled_from("abcdef"), st.integers(0, 3)))
def test_glossary_plan_keeps_terms_and_hand_made_glossaries(wanted, existing, managed, terms):
    desired = {n: am.GlossarySpec(n, n, "d", frozenset()) for n in wanted}
    current = {n: am.GlossarySpec(n, n, "other", frozenset()) for n in existing}
    managed = frozenset(managed & existing)
    for change in am.plan_glossaries(desired, current, managed, terms):
        assert change.name in managed or change.action in ("create", "conflict")
        if change.action == "delete":
            assert not terms.get(change.name) and change.name not in desired
        if change.action == "create":
            assert change.name not in current


def test_table_read_denies_values_unless_the_table_matches_a_held_value_role():
    grants = (am.ValueGrant("orders", "prod", True, False, frozenset()), am.ValueGrant("orders", "uat", True, True, frozenset()))
    allow, deny = am.table_read_rules(grants)
    assert allow == {"name": "tables", "effect": "allow", "operations": ["ViewAll"], "resources": ["table"]}
    assert deny["condition"] == (
        "!isBotUser() && !("
        "(matchAllTags('LakehouseEnvironment.prod', 'LakehouseProduct.orders') && !matchAnyTag('LakehouseAssetKind.MaterializedView')"
        " && hasAnyRole('orders-values-prod-tables')) || "
        "(matchAllTags('LakehouseEnvironment.uat', 'LakehouseProduct.orders') && hasAnyRole('orders-values-uat')))")
    assert am.table_read_rules(())[1]["condition"] == "!isBotUser()"


@given(product_sets)
def test_each_value_grant_has_its_own_role(products):
    """Two grants sharing a role name would merge into one policy (the 2026-12-18 audit bug)."""
    grants = am.desired_access(products, {}).value_grants
    assert len({g.name for g in grants}) == len(grants)
