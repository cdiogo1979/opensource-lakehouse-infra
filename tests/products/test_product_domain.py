"""The product's OpenMetadata domain (intent 20261218-openmetadata-data-products, BR-D1)."""

import re
import sys
from dataclasses import replace
from pathlib import Path

import pytest
import yaml
from hypothesis import given
from hypothesis import strategies as st

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "infra/products"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import data_products as dp  # noqa: E402
from product_strategies import product_names  # noqa: E402

SLUG = re.compile(r"^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$")
# Display names from the allowed alphabet: accented and plain letters, digits, space, - & ' (PBT-07).
LETTERS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZçãéèüñøÅÉ"
displays = st.builds(
    lambda first, rest: first + rest,
    st.sampled_from("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZÉÅç"),
    st.text(alphabet=LETTERS + "0123456789 -&'", min_size=1, max_size=63),
).filter(lambda text: bool(dp.DOMAIN_PATTERN.fullmatch(text)))


def document(name="sales", **extra):
    data = yaml.safe_load(dp.render_template(name))
    data.pop("domain", None)
    data.update(extra)
    return data


def product(name="sales", **extra):
    return dp.parse_product(document(name, **extra), f"{name}.yaml")


def test_absent_domain_is_the_product_name():
    assert product("sales").domain == dp.ProductDomain("sales", "sales")
    assert product("sales").domain_text is None


@pytest.mark.parametrize(("text", "slug"), [
    ("Sales & Supply Chain", "sales-supply-chain"),
    ("observability", "observability"),
    ("Finanças & Risco", "financas-risco"),
    ("Customer's  Orders -- EU", "customer-s-orders-eu"),
    ("Q4 2026 Planning", "q4-2026-planning"),
])
def test_domain_display_and_slug(text, slug):
    assert product(domain=text).domain == dp.ProductDomain(text, slug)


@pytest.mark.parametrize("value", [None, True, "", "x", "1sales", "-sales", "Sales.EU", 'Sales "EU"', "Sales_EU",
                                   "Sales/EU", "a" * 65, "Ελλάδα"])
def test_invalid_domains_are_refused(value):
    with pytest.raises(dp.ProductError, match="domain"):
        product(domain=value)


def test_init_template_writes_the_name_as_domain():
    text = dp.render_template("sales")
    assert 'domain: "sales"' in text
    assert dp.parse_product(yaml.safe_load(text), "sales.yaml").domain == dp.ProductDomain("sales", "sales")


def test_products_may_share_a_domain_written_the_same_way():
    a = product("sales", domain="Sales & Supply Chain")
    b = product("orders", domain="Sales & Supply Chain")
    dp.check_collisions([a, b])


def test_one_domain_written_two_ways_is_refused():
    a = product("sales", domain="Customer Analytics")
    b = product("orders", domain="customer analytics")
    with pytest.raises(dp.ProductError, match=r"sales\.yaml and orders\.yaml write the domain 'customer-analytics' differently"):
        dp.check_collisions([a, b])


def test_a_domain_named_like_another_product_joins_its_domain():
    # ``default`` without a domain and ``reports`` with domain ``default`` share the domain default.
    dp.check_collisions([product("default"), product("reports", domain="default")])


def test_the_repository_product_files():
    assert dp.load_product(ROOT / "data-products/audit.yaml").domain == dp.ProductDomain("Platform Observability", "platform-observability")
    assert dp.load_product(ROOT / "data-products/default.yaml").domain == dp.ProductDomain("Sales & Supply Chain", "sales-supply-chain")


def test_domain_is_not_a_locked_name():
    applied = product("sales", domain="Finance")
    state = dp.state_document(applied)
    assert "domain" not in str(state)
    dp.check_locked_names(replace(applied, domain_text="Risk"), state)


# Properties (PBT-02, PBT-03) -------------------------------------------------------------------
@given(displays)
def test_slug_is_always_a_clean_name(text):
    try:
        slug = dp.domain_slug(text)
    except dp.ProductError:
        return  # e.g. only non-Latin letters left too few characters; refused, never a bad name
    assert dp.DOMAIN_SLUG_PATTERN.fullmatch(slug) and SLUG.fullmatch(slug)
    assert dp.domain_slug(slug) == slug


@given(product_names)
def test_a_product_name_is_its_own_slug(name):
    assert dp.domain_slug(name) == name


@given(product_names, displays)
def test_domain_round_trips_through_the_product_file(name, text):
    try:
        dp.domain_slug(text)
    except dp.ProductError:
        return
    data = document(name, domain=text)
    reread = dp.parse_product(yaml.safe_load(yaml.safe_dump(data, allow_unicode=True)), f"{name}.yaml")
    assert reread.domain.display == text
    assert reread.domain.name == dp.domain_slug(text)
