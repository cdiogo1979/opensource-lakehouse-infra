"""Product catalog, repository copies and tool output of the semantic-model server (FR-4, FD 1).

Fetch tests use a local git repository over file://, with one branch per
environment. The MCP tool tests need the ``mcp`` package, so they skip outside
the image; scripts/verify/semantic-models-mcp-tests.sh runs everything in it.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from semantic_model_strategies import ROOT
from semantic_models_mcp import server as smm_server
from semantic_models_mcp.catalog import Source, check_environment, environment_mapping, load_catalog
from semantic_models_mcp.describe import describe_model_text, list_models_text
from semantic_models_mcp.fetch import CopyState, ModelStore
from semantic_models_mcp.models import Model
from semantic_models_mcp.rewrite import Prefix

DATA_PRODUCTS = smm_server.load_data_products_module(ROOT / "infra/products/data_products.py")


def tpch_model(name="tpch", catalog="lakehouse", namespace="default_lh", **extra):
    document = {
        "version": "0.1", "name": name, "description": "Orders and customers.",
        "ai_context": {"instructions": "Sum order totals from orders.",
                       "examples": [f"Revenue per year?\nSELECT YEAR(o_orderdate), SUM(o_totalprice) FROM {catalog}.{namespace}.tpch_orders GROUP BY 1"]},
        "datasets": [
            {"name": "tpch_orders", "source": f"{catalog}.{namespace}.tpch_orders", "primary_key": ["o_orderkey"],
             "description": "One row per order.",
             "fields": [{"name": "o_orderkey", "expression": {"sql": "o_orderkey"}, "datatype": "Integer", "dimension": {}},
                        {"name": "o_orderdate", "expression": {"sql": "o_orderdate"}, "datatype": "Date", "dimension": {"is_time": True}},
                        {"name": "o_custkey", "expression": {"sql": "o_custkey"}, "datatype": "Integer", "dimension": {}}],
             "metrics": [{"name": "orders", "expression": {"sql": "COUNT(*)"}, "description": "Number of orders."}]},
            {"name": "tpch_customer", "source": f"{catalog}.{namespace}.tpch_customer",
             "fields": [{"name": "c_custkey", "expression": {"sql": "c_custkey"}, "datatype": "Integer", "dimension": {}}]},
        ],
        "relationships": [{"name": "orders_customer", "from": "tpch_orders", "to": "tpch_customer",
                           "from_columns": ["o_custkey"], "to_columns": ["c_custkey"], "cardinality": "many_to_one"}],
    }
    document.update(extra)
    return document


# Catalog


def test_catalog_from_the_default_product_file():
    catalog = load_catalog(Path(os.environ["LAKEHOUSE_DATA_PRODUCTS_DIR"]), DATA_PRODUCTS)
    assert catalog.skipped == ()
    by_key = {source.key: source for source in catalog.sources}
    assert set(by_key) == {"default/prod", "default/uat"}
    uat, prod = by_key["default/uat"], by_key["default/prod"]
    assert (uat.branch, prod.branch) == ("uat", "main")
    assert uat.url == prod.url and uat.url.startswith("https://")
    assert uat.mapping == {Prefix.of("lakehouse", "default_lh"): Prefix.of("lakehouse_uat", "default_lhuat"),
                           Prefix.of("default_catalog", "default_lh"): Prefix.of("default_catalog", "default_lhuat")}
    assert all(source == target for source, target in prod.mapping.items())


def test_products_without_a_repository_are_skipped():
    environments = {"prod": SimpleNamespace(catalog="lakehouse", namespace="a_lh", mv_database="a_lh"),
                    "uat": SimpleNamespace(catalog="lakehouse_uat", namespace="a_lhuat", mv_database="a_lhuat")}
    with_repo = SimpleNamespace(name="a", repo=SimpleNamespace(url="https://example.invalid/a.git", prod_branch="main", uat_branch="uat"),
                                environment=environments.__getitem__)
    without = SimpleNamespace(name="b", repo=None)
    catalog = load_catalog(Path("unused"), SimpleNamespace(load_all=lambda _: [with_repo, without]))
    assert catalog.skipped == ("b",)
    assert [s.key for s in catalog.sources] == ["a/prod", "a/uat"]
    assert catalog.for_environment("uat")[0].mapping == environment_mapping(with_repo, "uat")


def test_only_prod_and_uat_are_served():
    assert check_environment("uat") is None and check_environment("prod") is None
    assert "Valid environments: prod, uat" in check_environment("dev")


# Fetch


def _run(*args, cwd):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", *args],
                   cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def product_repo(tmp_path):
    """A repository with semantic models on main and uat, and other files outside them."""
    repo = tmp_path / "repo"
    (repo / "semantic_models/tpch").mkdir(parents=True)
    (repo / "jobs").mkdir()
    _run("init", "-q", "-b", "main", cwd=repo)
    (repo / "semantic_models/tpch/tpch.yml").write_text(yaml.safe_dump(tpch_model()))
    (repo / "jobs/job.py").write_text("print('not a model')\n")
    _run("add", ".", cwd=repo)
    _run("commit", "-q", "-m", "main", cwd=repo)
    _run("checkout", "-q", "-b", "uat", cwd=repo)
    (repo / "semantic_models/tpch/tpch.yml").write_text(yaml.safe_dump(tpch_model(description="UAT version.")))
    _run("commit", "-q", "-am", "uat", cwd=repo)
    _run("checkout", "-q", "main", cwd=repo)
    return repo


def _source(repo, environment, branch):
    mapping = environment_mapping(SimpleNamespace(environment={
        "prod": SimpleNamespace(catalog="lakehouse", namespace="default_lh", mv_database="default_lh"),
        "uat": SimpleNamespace(catalog="lakehouse_uat", namespace="default_lhuat", mv_database="default_lhuat")}.__getitem__), environment)
    return Source("default", environment, repo.as_uri(), branch, mapping)


def test_fetch_each_environment_branch_sparse(product_repo, tmp_path):
    sources = [_source(product_repo, "prod", "main"), _source(product_repo, "uat", "uat")]
    store = ModelStore(sources, tmp_path / "cache")
    assert not store.any_loaded()
    store.refresh_all()
    prod, uat = store.states("prod")[0], store.states("uat")[0]
    assert prod.loaded and uat.loaded and prod.commit != uat.commit
    assert prod.models[0].document["description"] == "Orders and customers."
    assert uat.models[0].document["description"] == "UAT version."
    copy = tmp_path / "cache/default/uat"
    assert (copy / "semantic_models/tpch/tpch.yml").is_file() and not (copy / "jobs").exists()
    assert not (tmp_path / "cache/default/uat.new").exists()


def test_refresh_picks_up_new_commits_and_keeps_last_good_copy(product_repo, tmp_path):
    source = _source(product_repo, "uat", "uat")
    store = ModelStore([source], tmp_path / "cache")
    store.refresh_one(source)
    first = store.states("uat")[0].commit

    _run("checkout", "-q", "uat", cwd=product_repo)
    (product_repo / "semantic_models/tpch/extra.yml").write_text(yaml.safe_dump(tpch_model(name="extra")))
    (product_repo / "semantic_models/tpch/bad.yml").write_text("version: 1\n")
    _run("add", ".", cwd=product_repo)
    _run("commit", "-q", "-m", "more", cwd=product_repo)
    store.refresh_one(source)
    state = store.states("uat")[0]
    assert state.commit != first and state.last_error is None
    assert sorted(m.id for m in state.models) == ["default/extra", "default/tpch"]
    assert state.invalid == [("semantic_models/tpch/bad.yml", "'version' must be a string")]

    gone = Source(source.product, source.environment, (tmp_path / "missing").as_uri(), source.branch, source.mapping)
    store.refresh_one(gone)
    state = store.states("uat")[0]
    assert state.loaded and len(state.models) == 2 and "git fetch failed" in state.last_error

    store.refresh_one(source)
    assert store.states("uat")[0].last_error is None


def test_only_https_and_file_urls_are_fetched(tmp_path):
    for url in ["http://example.invalid/r.git", "git@example.invalid:r.git", "ssh://example.invalid/r.git", "-u/x"]:
        source = Source("p", "uat", url, "uat", {})
        store = ModelStore([source], tmp_path / "cache")
        store.refresh_one(source)
        state = store.states()[0]
        assert not state.loaded and "https://" in state.last_error
    assert not (tmp_path / "cache").exists()


def test_missing_branch_is_an_error_not_a_crash(product_repo, tmp_path):
    source = _source(product_repo, "uat", "no-such-branch")
    store = ModelStore([source], tmp_path / "cache")
    store.refresh_one(source)
    assert not store.any_loaded() and "git clone failed" in store.states()[0].last_error


# Tool output


def _state(environment="uat", models=None, invalid=(), loaded=True, error=None, product="default"):
    source = _source(Path("/unused"), environment, "uat" if environment == "uat" else "main")
    source = Source(product, environment, source.url, source.branch, source.mapping)
    state = CopyState(source, commit="0123456789abcdef" if loaded else None, refreshed_at=1765190000.0 if loaded else None,
                      last_error=error, invalid=list(invalid))
    state.models = models if models is not None else [Model(f"{product}/tpch", product, "semantic_models/tpch/tpch.yml", tpch_model())]
    return state


def test_list_models_rewrites_tables_and_shows_status():
    text = list_models_text([_state(invalid=[("semantic_models/x.yml", "'name' must match [a-z][a-z0-9_]*")])], "uat")
    assert "`lakehouse_uat.default_lhuat.tpch_orders`" in text and "lakehouse.default_lh" not in text
    assert "branch `uat`; commit 0123456789ab" in text
    assert "invalid file `semantic_models/x.yml`" in text
    prod = list_models_text([_state("prod")], "prod")
    assert "`lakehouse.default_lh.tpch_orders`" in prod


def test_list_models_reports_failures_and_empty_states():
    failed = list_models_text([_state(error="git fetch failed: timeout")], "uat")
    assert "Last refresh failed: git fetch failed: timeout (showing the last good copy)" in failed
    assert "not loaded yet" in list_models_text([_state(loaded=False, models=[])], "uat")
    assert "no semantic models in this branch" in list_models_text([_state(models=[])], "uat")
    assert list_models_text([], "uat") == "No data product with a repository is registered."
    assert list_models_text([_state()], "dev").startswith("Unknown environment 'dev'")


def test_describe_overview_and_dataset():
    overview = describe_model_text([_state()], "default/tpch", "uat", None, 40000)
    assert "Sum order totals from orders." in overview
    assert "FROM lakehouse_uat.default_lhuat.tpch_orders GROUP BY 1" in overview
    assert "- orders_customer: tpch_orders.o_custkey = tpch_customer.c_custkey (many_to_one)" in overview
    assert "metrics: orders" in overview and "lakehouse.default_lh" not in overview
    dataset = describe_model_text([_state()], "default/tpch", "uat", "tpch_orders", 40000)
    assert "Table: `lakehouse_uat.default_lhuat.tpch_orders`" in dataset
    assert "  - `o_orderdate`, Date, time dimension" in dataset
    assert "  - `o_orderkey`, Integer, dimension" in dataset
    assert "- `orders`: `COUNT(*)`: Number of orders." in dataset
    assert "Relationships:" in dataset


def test_describe_errors_and_notes():
    assert "Valid models: default/tpch." in describe_model_text([_state()], "nope", "uat", None, 40000)
    waiting = describe_model_text([_state(), _state(product="audit", loaded=False, models=[])], "audit/x", "uat", None, 40000)
    assert "Not loaded yet: audit." in waiting
    assert "Datasets: tpch_orders, tpch_customer." in describe_model_text([_state()], "default/tpch", "uat", "x", 40000)
    mixed = Model("default/tpch", "default", "p.yml", tpch_model(description="See lakehouse_uat.default_lhuat.tpch_orders too."))
    assert "already names this environment's objects" in describe_model_text([_state(models=[mixed])], "default/tpch", "uat", None, 40000)


def test_describe_is_capped_with_a_hint():
    text = describe_model_text([_state()], "default/tpch", "uat", None, 2000)
    big = Model("default/tpch", "default", "p.yml", tpch_model(description="word " * 2000))
    capped = describe_model_text([_state(models=[big])], "default/tpch", "uat", None, 2000)
    assert len(text) < 2000 or "[Cut at" in text
    assert "[Cut at 2000 characters. Call describe_model('default/tpch', dataset=...)" in capped
    assert len(capped) < 2200


# MCP server (image only)


def test_settings_are_checked(monkeypatch):
    monkeypatch.setenv("SEMANTIC_MODELS_REFRESH_SECONDS", "10")
    with pytest.raises(SystemExit, match="at least 60"):
        smm_server.setting_int("SEMANTIC_MODELS_REFRESH_SECONDS", 900, 60)
    monkeypatch.setenv("SEMANTIC_MODELS_REFRESH_SECONDS", "x")
    with pytest.raises(SystemExit, match="integer"):
        smm_server.setting_int("SEMANTIC_MODELS_REFRESH_SECONDS", 900, 60)
    monkeypatch.delenv("SEMANTIC_MODELS_REFRESH_SECONDS")
    assert smm_server.setting_int("SEMANTIC_MODELS_REFRESH_SECONDS", 900, 60) == 900


class _Store:
    def __init__(self, states):
        self._states = states

    def states(self, environment=None):
        return [s for s in self._states if environment is None or s.source.environment == environment]

    def any_loaded(self):
        return any(s.loaded for s in self._states)


def test_server_exposes_two_read_tools_and_health():
    pytest.importorskip("mcp")
    from starlette.testclient import TestClient

    server = smm_server.build_server(_Store([_state(), _state("prod")]), 40000)

    async def calls():
        tools = sorted(tool.name for tool in await server.list_tools())
        listed = await server.call_tool("list_models", {})
        described = await server.call_tool("describe_model", {"model": "default/tpch", "environment": "prod", "dataset": "tpch_customer"})
        return tools, listed, described

    tools, listed, described = asyncio.run(calls())
    assert tools == ["describe_model", "list_models"]
    assert "lakehouse_uat.default_lhuat.tpch_orders" in str(listed)
    assert "lakehouse.default_lh.tpch_customer" in str(described)

    with TestClient(server.streamable_http_app()) as client:
        assert client.get("/healthz").json() == {"loaded": True}
    empty = smm_server.build_server(_Store([_state(loaded=False, models=[])]), 40000)
    with TestClient(empty.streamable_http_app()) as client:
        assert client.get("/healthz").status_code == 503
