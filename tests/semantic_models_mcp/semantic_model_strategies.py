"""Hypothesis generators for the semantic-model server tests (PBT-07).

Names follow the platform's patterns: catalogs and namespaces are ``[a-z][a-z0-9_]*``,
a product's prod namespace is ``<product>_lh`` and its uat one ``<product>_lhuat``.
Models are small valid Apache Ossie documents (1-5 datasets, 1-6 fields each).
"""

from __future__ import annotations

import sys
from pathlib import Path

from hypothesis import strategies as st

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "infra/semantic-models-mcp"))

from semantic_models_mcp.rewrite import Prefix  # noqa: E402

identifier = st.from_regex(r"[a-z][a-z0-9_]{0,11}", fullmatch=True)
product_name = st.from_regex(r"[a-z][a-z0-9]{1,8}", fullmatch=True)


@st.composite
def environment_mappings(draw):
    """(prod to uat, uat to prod) mappings shaped like environment_mapping() builds."""
    product = draw(product_name)
    catalog = draw(st.sampled_from(["lakehouse", "lake", draw(identifier.filter(lambda c: c != "default_catalog"))]))
    prod_ns, uat_ns = f"{product}_lh", f"{product}_lhuat"
    to_uat = {
        Prefix.of(catalog, prod_ns): Prefix.of(f"{catalog}_uat", uat_ns),
        Prefix.of("default_catalog", prod_ns): Prefix.of("default_catalog", uat_ns),
    }
    return to_uat, {target: source for source, target in to_uat.items()}


def _qualified(prefix: Prefix, table: str, backticks: bool) -> str:
    parts = [f"`{p}`" if backticks else p for p in prefix.parts]
    return ".".join(parts) + "." + table


# Filler without backticks, so a rewritten name reads back the same (round trip).
_FILLER_ALPHABET = "abz_09$ .,;()=*'\"\n\t-"
filler = st.text(alphabet=_FILLER_ALPHABET, max_size=12)


@st.composite
def texts_with_names(draw, mapping, backticks=False):
    """SQL-like text mixing filler and qualified names that start with mapped prefixes."""
    sources = list(mapping)
    pieces = []
    for _ in range(draw(st.integers(0, 6))):
        pieces.append(draw(filler))
        if draw(st.booleans()):
            prefix = draw(st.sampled_from(sources))
            quoted = backticks and draw(st.booleans())
            pieces.append(_qualified(prefix, draw(identifier), quoted))
    pieces.append(draw(filler))
    return "".join(pieces)


@st.composite
def lookalike_names(draw, mapping):
    """Names that contain a prefix but do not start a qualified name with it."""
    prefix = draw(st.sampled_from(list(mapping)))
    text = prefix.text()
    table = draw(identifier)
    extra = draw(st.from_regex(r"[a-z0-9_$]{1,3}", fullmatch=True))
    return draw(st.sampled_from([
        f"{extra}{text}.{table}",            # leading identifier characters
        f"{text}{extra}.{table}",            # trailing identifier characters
        f"x.{text}.{table}",                 # preceded by a dot (a longer name)
        f"`x`.{text}.{table}",
        f"{text}",                           # not followed by a dot
        f"{text} AS t",
    ]))


# Text YAML round-trips: PyYAML folds NEL and the Unicode line and paragraph
# separators into line breaks, and surrogates are not valid in a YAML stream.
prose = lambda max_size: st.text(alphabet=st.characters(exclude_categories=("Cs",), exclude_characters="\x85\u2028\u2029"),
                                 max_size=max_size)


_field = st.fixed_dictionaries(
    {"name": identifier, "expression": st.builds(lambda n: {"sql": n}, identifier), "datatype": st.sampled_from(["String", "Integer", "Date", "Decimal"])},
    optional={"description": prose(40), "dimension": st.sampled_from([{}, {"is_time": True}])},
)


@st.composite
def valid_models(draw):
    """A valid model document with unique dataset and field names and real relationships."""
    names = draw(st.lists(identifier, min_size=1, max_size=5, unique=True))
    catalog, namespace = draw(identifier), draw(identifier)
    datasets = []
    for name in names:
        fields = draw(st.lists(_field, min_size=1, max_size=6, unique_by=lambda f: f["name"]))
        dataset = {"name": name, "source": f"{catalog}.{namespace}.{name}", "fields": fields}
        if draw(st.booleans()):
            dataset["primary_key"] = [fields[0]["name"]]
        if draw(st.booleans()):
            dataset["description"] = draw(prose(60))
        datasets.append(dataset)
    document = {"version": draw(st.sampled_from(["0.1", "1.0"])), "name": draw(identifier), "datasets": datasets}
    if len(names) > 1 and draw(st.booleans()):
        document["relationships"] = [{
            "name": f"{names[0]}_to_{names[1]}", "from": names[0], "to": names[1],
            "from_columns": [datasets[0]["fields"][0]["name"]], "to_columns": [datasets[1]["fields"][0]["name"]],
            "cardinality": "many_to_one",
        }]
    if draw(st.booleans()):
        document["ai_context"] = {"instructions": draw(prose(60)), "examples": [f"SELECT 1 FROM {catalog}.{namespace}.{names[0]}"]}
    return document
