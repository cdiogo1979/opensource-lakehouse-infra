"""Imports and Hypothesis generators for the Metabase sync tests (PBT-02, PBT-03, PBT-04)."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

from hypothesis import strategies as st

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "infra/semantic-models-mcp"))
sys.path.insert(0, str(ROOT / "infra/metabase/sync"))

from metabase_sync import access, mapping, membership, metric_compiler, planner  # noqa: E402,F401

LEVELS = ("none", "read", "write", "manage")
columns = st.sampled_from(["amount", "price", "qty", "state", "actor", "failed", "region", "created_at"])
numbers = st.one_of(st.integers(0, 1000).map(str), st.tuples(st.integers(0, 99), st.integers(0, 99)).map(lambda t: f"{t[0]}.{t[1]}"))
strings = st.text(st.sampled_from("abcXYZ_-' 1"), max_size=8)


def _expr(children):
    return st.one_of(
        st.tuples(st.just("arith"), st.sampled_from("+-*/"), children, children),
        st.tuples(st.just("concat"), st.lists(children, min_size=1, max_size=3).map(tuple)),
        st.tuples(st.just("coalesce"), st.lists(children, min_size=1, max_size=3).map(tuple)),
    )


expressions = st.recursive(
    st.one_of(columns.map(lambda c: ("col", c)), numbers.map(lambda n: ("num", n)), strings.map(lambda s: ("str", s))),
    _expr, max_leaves=6,
)
literals = st.one_of(numbers.map(lambda n: ("num", n)), strings.map(lambda s: ("str", s)))
atoms = st.one_of(
    columns.map(lambda c: ("bool", ("col", c))),
    st.tuples(st.just("cmp"), st.sampled_from(["=", "!=", "<", "<=", ">", ">="]), expressions, expressions),
    st.tuples(st.just("in"), expressions, st.lists(literals, min_size=1, max_size=3).map(tuple)),
    st.tuples(st.just("isnull"), expressions, st.booleans()),
)
conditions = st.recursive(
    atoms,
    lambda children: st.one_of(st.tuples(st.just("and"), children, children), st.tuples(st.just("or"), children, children),
                               st.tuples(st.just("not"), children)),
    max_leaves=4,
)
values = st.one_of(expressions, st.tuples(st.just("case"), conditions, expressions))
aggregates = st.one_of(
    st.just(("agg", "count", False, None)),
    st.tuples(st.just("agg"), st.sampled_from(["count", "sum", "avg", "min", "max"]), st.just(False), values),
    st.tuples(st.just("agg"), st.just("count"), st.just(True), values),
)
metrics = st.recursive(
    st.one_of(aggregates, numbers.map(lambda n: ("mnum", n))),
    lambda children: st.one_of(
        st.tuples(st.just("marith"), st.sampled_from("+-*/"), children, children),
        st.tuples(st.just("marith"), st.just("/"), children, children.map(lambda m: ("nullif", m))),
    ),
    max_leaves=4,
).filter(lambda tree: tree[0] != "mnum")


def product(name: str, levels: dict[str, dict[str, str]]):
    """A product shaped like data_products.Product, with only what the sync reads."""
    environments = tuple(
        SimpleNamespace(key=key, catalog={"prod": "lakehouse", "uat": "lakehouse_uat", "dev": "lakehouse_dev"}[key],
                        namespace=f"{name}_lh{'' if key == 'prod' else key}")
        for key in ("prod", "uat", "dev")
    )
    roles = ("owner", "developer", "analyst", "writer")
    return SimpleNamespace(name=name, environments=environments, groups={role: f"role-{name}-{role}" for role in roles},
                           access={role: levels.get(role, {"prod": "none", "uat": "none", "dev": "none"}) for role in roles})


role_levels = st.fixed_dictionaries({env: st.sampled_from(LEVELS) for env in ("prod", "uat", "dev")})
products = st.lists(
    st.tuples(st.from_regex(r"[a-z][a-z0-9]{1,6}", fullmatch=True),
              st.fixed_dictionaries({role: role_levels for role in ("owner", "developer", "analyst", "writer")})),
    min_size=1, max_size=3, unique_by=lambda item: item[0],
).map(lambda items: [product(name, levels) for name, levels in items])
