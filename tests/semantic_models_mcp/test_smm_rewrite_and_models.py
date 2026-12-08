"""Environment rewriting and model parsing of the semantic-model server (FR-4, FD 1 and 5).

Properties run with Hypothesis; on failure it prints the shrunk example and the
seed to reproduce it (PBT-08).
"""

from __future__ import annotations

import pytest
import yaml
from hypothesis import given, strategies as st

from semantic_model_strategies import environment_mappings, lookalike_names, texts_with_names, valid_models
from semantic_models_mcp.models import ModelError, load_models, parse_text, validate
from semantic_models_mcp.rewrite import Prefix, contains_prefix, rewrite_text, rewrite_value

TPCH = {
    Prefix.of("lakehouse", "default_lh"): Prefix.of("lakehouse_uat", "default_lhuat"),
    Prefix.of("default_catalog", "default_lh"): Prefix.of("default_catalog", "default_lhuat"),
}


# Examples


@pytest.mark.parametrize("text, expected", [
    ("SELECT * FROM lakehouse.default_lh.tpch_orders o", "SELECT * FROM lakehouse_uat.default_lhuat.tpch_orders o"),
    ("FROM `lakehouse`.`default_lh`.`tpch_orders`", "FROM lakehouse_uat.default_lhuat.`tpch_orders`"),
    ("FROM lakehouse.`default_lh`.t", "FROM lakehouse_uat.default_lhuat.t"),
    ("JOIN default_catalog.default_lh.mv_x", "JOIN default_catalog.default_lhuat.mv_x"),
    ("(lakehouse.default_lh.a,lakehouse.default_lh.b)", "(lakehouse_uat.default_lhuat.a,lakehouse_uat.default_lhuat.b)"),
    ("lakehouse.default_lhx.t", "lakehouse.default_lhx.t"),
    ("mylakehouse.default_lh.t", "mylakehouse.default_lh.t"),
    ("other.lakehouse.default_lh.t", "other.lakehouse.default_lh.t"),
    ("lakehouse.default_lh", "lakehouse.default_lh"),
    ("lakehouse_uat.default_lhuat.t", "lakehouse_uat.default_lhuat.t"),
])
def test_rewrite_examples(text, expected):
    assert rewrite_text(text, TPCH) == expected


def test_rewrite_value_rewrites_strings_only_and_keeps_keys():
    value = {"lakehouse.default_lh.k": ["lakehouse.default_lh.t", 3, None, {"sql": "lakehouse.default_lh.u"}], "n": True}
    assert rewrite_value(value, TPCH) == {
        "lakehouse.default_lh.k": ["lakehouse_uat.default_lhuat.t", 3, None, {"sql": "lakehouse_uat.default_lhuat.u"}], "n": True}


def test_prefix_refuses_bad_identifiers():
    for parts in [(), ("a-b",), ("ok", "1x"), ("a.b",), ("`a`",)]:
        with pytest.raises(ValueError):
            Prefix.of(*parts)


# Properties


@given(st.data())
def test_rewrite_to_prod_is_identity(data):
    to_uat, _ = data.draw(environment_mappings())
    identity = {source: source for source in to_uat}
    text = data.draw(texts_with_names(to_uat, backticks=True))
    assert rewrite_text(text, identity) == text


@given(st.data())
def test_prod_to_uat_to_prod_round_trip(data):
    to_uat, to_prod = data.draw(environment_mappings())
    text = data.draw(texts_with_names(to_uat))
    # Holds for texts that do not already name uat objects (those are kept as written).
    if any(contains_prefix(text, target) for target in to_prod):
        return
    assert rewrite_text(rewrite_text(text, to_uat), to_prod) == text


@given(st.data())
def test_rewrite_is_idempotent(data):
    to_uat, _ = data.draw(environment_mappings())
    text = data.draw(texts_with_names(to_uat, backticks=True))
    once = rewrite_text(text, to_uat)
    assert rewrite_text(once, to_uat) == once


@given(st.data())
def test_no_prod_prefix_remains(data):
    to_uat, _ = data.draw(environment_mappings())
    text = data.draw(texts_with_names(to_uat, backticks=True))
    rewritten = rewrite_text(text, to_uat)
    assert not any(contains_prefix(rewritten, source) for source in to_uat)


@given(st.data())
def test_lookalike_names_are_unchanged(data):
    to_uat, _ = data.draw(environment_mappings())
    name = data.draw(lookalike_names(to_uat))
    assert rewrite_text(name, to_uat) == name


@given(valid_models())
def test_parse_round_trip(document):
    assert parse_text(yaml.safe_dump(document, sort_keys=False, allow_unicode=True)) == document


# Validation


def _model(**changes):
    document = {"version": "0.1", "name": "m", "datasets": [
        {"name": "a", "source": "c.d.a", "fields": [{"name": "x"}]},
        {"name": "b", "source": "c.d.b", "fields": [{"name": "y"}]},
    ]}
    document.update(changes)
    return document


@pytest.mark.parametrize("document, message", [
    ([], "not a YAML mapping"),
    (_model(version=1), "'version' must be a string"),
    (_model(name="Bad-Name"), "'name' must match"),
    (_model(datasets=[]), "non-empty list"),
    (_model(datasets=[{"source": "c.d.a", "fields": []}]), "needs a 'name'"),
    (_model(datasets=[{"name": "a", "source": "c.d.a", "fields": []}] * 2), "defined twice"),
    (_model(datasets=[{"name": "a", "source": "d.a", "fields": []}]), "catalog.database.table"),
    (_model(datasets=[{"name": "a", "source": "c.d.a; DROP x", "fields": []}]), "catalog.database.table"),
    (_model(datasets=[{"name": "a", "source": "c.d.a", "fields": [{"expression": "x"}]}]), "each with a 'name'"),
    (_model(relationships={}), "must be a list"),
    (_model(relationships={"from": "a"}), "must be a list"),
    (_model(relationships=[{"from": "a", "to": "zz", "from_columns": ["x"], "to_columns": ["y"]}]), "'to' must name a dataset"),
    (_model(relationships=[{"from": "a", "to": "b", "from_columns": [], "to_columns": ["y"]}]), "non-empty 'from_columns'"),
])
def test_validation_errors(document, message):
    with pytest.raises(ModelError, match=message):
        validate(document)


def test_backticked_source_is_valid():
    validate(_model(datasets=[{"name": "a", "source": "`c`.`d-x`.a", "fields": []}]))


def test_yaml_error_names_the_line_not_the_content():
    with pytest.raises(ModelError) as error:
        parse_text("version: '0.1'\nname: m\ndatasets: [\n  secret-value: {")
    assert "line" in str(error.value) and "secret-value" not in str(error.value)


def test_load_models_reports_invalid_and_duplicated_files(tmp_path):
    base = tmp_path / "semantic_models"
    (base / "one").mkdir(parents=True)
    (base / "two").mkdir()
    good = yaml.safe_dump(_model(name="good"))
    (base / "one/good.yml").write_text(good)
    (base / "one/dup.yaml").write_text(yaml.safe_dump(_model(name="dup")))
    (base / "two/dup.yml").write_text(yaml.safe_dump(_model(name="dup")))
    (base / "two/broken.yml").write_text("name: [")
    (base / "two/notes.md").write_text("ignored")
    models, invalid = load_models("p", tmp_path)
    assert [m.id for m in models] == ["p/good"]
    assert models[0].path == "semantic_models/one/good.yml"
    reasons = dict(invalid)
    assert set(reasons) == {"semantic_models/one/dup.yaml", "semantic_models/two/dup.yml", "semantic_models/two/broken.yml"}
    assert "also defined in" in reasons["semantic_models/one/dup.yaml"]


def test_load_models_without_folder(tmp_path):
    assert load_models("p", tmp_path) == ([], [])
