"""Access derivation (BR-1): today's product files and the invariant (PBT-03)."""

import importlib.util
import sys

from hypothesis import given

from sync_strategies import ROOT, access, products

SPEC = importlib.util.spec_from_file_location("data_products_for_sync", ROOT / "infra/products/data_products.py")
dp = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = dp
SPEC.loader.exec_module(dp)


def test_todays_product_files():
    """BR-1.5: the groups and connections the default and audit files derive."""
    matrix = access.derive(dp.load_all(ROOT / "data-products"))
    groups = {group.name: sorted(group.connections) for group in matrix.groups}
    assert groups["default-owner"] == groups["default-developer"] == ["default (prod)", "default (uat)"]
    assert groups["default-analyst"] == ["default (prod)"]
    assert groups["audit-owner"] == groups["audit-developer"] == ["audit (prod)", "audit (uat)"]
    assert "audit-analyst" not in groups and not any(name.endswith("-writer") for name in groups)
    assert {c.name for c in matrix.connections} >= {"default (prod)", "default (uat)", "audit (prod)", "audit (uat)"}
    assert all(c.environment in ("prod", "uat") for c in matrix.connections)
    prod = next(c for c in matrix.connections if c.name == "audit (prod)")
    assert (prod.catalog, prod.database) == ("lakehouse", "audit_lh")


@given(products)
def test_a_group_never_reaches_more_than_its_role_reads(items):
    matrix = access.derive(items)
    by_name = {p.name: p for p in items}
    for group in matrix.groups:
        product_name, role = group.name.rsplit("-", 1)
        product = by_name[product_name]
        assert role != "writer" and group.connections
        assert group.keycloak_group == product.groups[role]
        allowed = {f"{product.name} ({env})" for env in ("prod", "uat") if product.access[role][env] in ("read", "write", "manage")}
        assert group.connections == allowed
    # Every product/role with a readable prod or uat has exactly one group.
    expected = {f"{p.name}-{r}" for p in items for r in ("owner", "developer", "analyst")
                if any(p.access[r][e] != "none" for e in ("prod", "uat"))}
    assert {g.name for g in matrix.groups} == expected
