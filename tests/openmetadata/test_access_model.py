"""Access model (BR-3, BR-4.3): today's product files and properties (PBT-03, PBT-07)."""

from hypothesis import given, strategies as st

from om_strategies import ROOT, access_model as am, dp, memberships, products

P = am.Person


def test_todays_product_files():
    items = dp.load_all(ROOT / "data-products")
    members = {"role-default-owner": [P("olga", "olga@example.test")], "role-default-analyst": [P("ana", "ana@example.test"), P("nomail", None)],
               am.PLATFORM_ADMIN_GROUP: [P("admin1", "admin1@example.test")]}
    model = am.desired_access(items, members)
    assert {"default", "audit"} <= model.products
    assert model.teams["default-owner"] == {"olga"} and model.teams["default-analyst"] == {"ana"}
    assert model.team_products["default-analyst"] == "default" and "default-writer" not in model.teams
    assert model.owner_teams["default"] == {"default-owner"}  # one owning team (OpenMetadata's ownership rule)
    assert am.editor_teams("default") == {"default-developer"}
    assert am.editor_condition("default") == "matchAnyTag('LakehouseProduct.default')"
    assert am.value_teams(model, "default", "prod", mv=False) == {"default-owner", "default-developer", "default-analyst"}
    assert am.value_teams(model, "default", "uat", mv=False) == {"default-owner", "default-developer"}
    assert am.value_teams(model, "default", "prod", mv=True) == {"default-owner", "default-developer", "default-analyst"}
    assert model.admins == {"admin1"} and model.skipped == ("nomail",)


@given(products.flatmap(lambda items: st.tuples(st.just(items), memberships(items))))
def test_values_never_wider_than_the_access_levels(case):
    items, members = case
    model = am.desired_access(items, members)
    for product in items:
        for env in am.ENVIRONMENTS:
            for mv, levels in ((False, product.access), (True, product.materialized_views)):
                expected = {am.team_name(product.name, r) for r in am.PERSON_ROLES if levels[r][env] != "none"}
                assert am.value_teams(model, product.name, env, mv=mv) == expected
        for role in am.PERSON_ROLES:
            team = am.team_name(product.name, role)
            assert model.teams[team] == {p.username for p in members[product.groups[role]] if p.email}
    assert all(not name.endswith("-writer") for name in model.teams)


@given(products.flatmap(lambda items: st.tuples(st.just(items), memberships(items), memberships(items))))
def test_plan_converges_and_is_idempotent(case):
    items, now, before = case
    desired = am.desired_access(items, now)
    current = am.desired_access(items[:1], before)
    after = am.apply_plan(current, am.plan_access(desired, current), desired)
    assert after.teams == desired.teams and after.products == desired.products and after.admins == desired.admins
    assert set(desired.users) <= set(after.users)
    assert am.plan_access(desired, after) == []
