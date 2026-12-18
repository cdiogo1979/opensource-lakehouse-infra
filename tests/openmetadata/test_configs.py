"""Ingestion configurations (BR-1, BR-2): examples and properties (PBT-02, PBT-03, PBT-07)."""

import json
import re

import yaml
from hypothesis import given, strategies as st

from om_strategies import ROOT, dp, product, products
from lakehouse_openmetadata import configs

SECRETS = configs.Secrets("bot-token-value", "sr-password-value", "mb-api-key-value", "af-password-value")


def _includes(config):
    return config["source"]["sourceConfig"]["config"]["schemaFilterPattern"]["includes"]


def test_todays_products_prod_metadata():
    items = dp.load_all(ROOT / "data-products")
    found = {c["source"]["serviceConnection"]["config"]["databaseName"]: _includes(c)
             for c in configs.starrocks_configs(items, "prod", "metadata", SECRETS)}
    assert found == {"default_catalog": ["^audit_lh$", "^default_lh$"], "lakehouse": ["^audit_lh$", "^default_lh$"]}
    config = configs.starrocks_configs(items, "uat", "profiler", SECRETS)[0]
    assert config["source"]["serviceName"] == "starrocks_uat" and config["processor"]["type"] == "orm-profiler"
    source = config["source"]["sourceConfig"]["config"]
    assert source["profileSampleConfig"] == {"sampleConfigType": "STATIC",
                                             "config": {"profileSample": 10, "profileSampleType": "PERCENTAGE"}}
    assert "median" not in source["metrics"] and "histogram" not in source["metrics"] and "rowCount" in source["metrics"]
    samples = configs.starrocks_configs(items, "prod", "samples", SECRETS)[0]
    assert "processor" not in samples
    source = samples["source"]["sourceConfig"]["config"]
    assert (source["type"], source["sampleDataCount"], source["storeSampleData"], source["enableAutoClassification"]) == (
        "AutoClassification", 20, True, False)
    connection = config["source"]["serviceConnection"]["config"]
    assert connection["connectionArguments"]["init_command"].startswith("SET CATALOG ")
    assert connection["connectionArguments"]["ssl"]["check_hostname"] is True


def test_dev_and_unknown_modes_are_refused():
    for env, mode in (("dev", "metadata"), ("prod", "usage")):
        try:
            configs.starrocks_configs([], env, mode, SECRETS)
        except ValueError:
            continue
        raise AssertionError(f"{env} {mode} accepted")


def test_secrets_never_show_in_repr():
    assert "password" not in repr(SECRETS) and "token" not in repr(SECRETS).lower().replace("redacted", "")


def test_metabase_and_airflow():
    items = dp.load_all(ROOT / "data-products")
    mb = configs.metabase_config(items, SECRETS)["source"]["sourceConfig"]["config"]
    assert mb["projectFilterPattern"]["includes"] == ["^audit$", "^default$"]
    assert mb["lineageInformation"]["dbServicePrefixes"] == ["starrocks_prod", "starrocks_uat"]
    af = configs.airflow_config(SECRETS)["source"]["serviceConnection"]["config"]
    assert af["connection"]["type"] == "RestAPI" and af["connection"]["authConfig"]["username"] == "openmetadata-ingest"
    assert af["numberOfStatus"] == 10


@given(products, st.sampled_from(configs.ENVIRONMENTS), st.sampled_from(configs.STARROCKS_MODES), st.randoms())
def test_round_trip_and_order(items, env, mode, rnd):
    built = configs.starrocks_configs(items, env, mode, SECRETS)
    assert yaml.safe_load(yaml.safe_dump(built)) == built
    assert json.loads(json.dumps(built)) == built
    shuffled = list(items)
    rnd.shuffle(shuffled)
    assert configs.starrocks_configs(shuffled, env, mode, SECRETS) == built


@given(products, st.sampled_from(configs.ENVIRONMENTS))
def test_filters_match_exactly_the_products_databases(items, env):
    names = [f"{p.name}_lh{'' if env == 'prod' else env}" for p in items]
    # A name no product has, built as a prefix and as an extension of real names.
    decoys = [n + "x" for n in names] + [n[:-1] for n in names] + [f"{p.name}_lhdev" for p in items]
    for config in configs.starrocks_configs(items, env, "metadata", SECRETS):
        patterns = [re.compile(p) for p in _includes(config)]
        assert all(any(p.search(n) for p in patterns) for n in names)
        assert not any(p.search(d) for p in patterns for d in decoys if d not in names)


def test_prefix_products_do_not_match_each_other():
    items = [product("ab", {r: {"prod": "read", "uat": "read", "dev": "none"} for r in ("owner", "developer", "analyst", "writer")},
                     {r: {"prod": "read", "uat": "read", "dev": "none"} for r in ("owner", "developer", "analyst", "writer")})]
    pattern = re.compile(_includes(configs.starrocks_configs(items, "prod", "metadata", SECRETS)[0])[0])
    assert pattern.search("ab_lh") and not pattern.search("abc_lh")


def test_each_catalog_workflow_is_limited_to_its_catalog():
    # The profiler and sampler walk the service's tables in OpenMetadata, which hold both
    # catalogs; without a database filter one catalog's workflow queried the other's tables.
    products = dp.load_all(ROOT / "data-products")
    secrets = configs.Secrets("t", "p", "k", "a")
    for mode in set(configs.STARROCKS_MODES) - {"lineage"}:
        for config in configs.starrocks_configs(products, "uat", mode, secrets):
            catalog = config["source"]["serviceConnection"]["config"]["databaseName"]
            patterns = config["source"]["sourceConfig"]["config"]["databaseFilterPattern"]["includes"]
            assert len(patterns) == 1 and re.fullmatch(patterns[0], catalog)
            assert not any(re.fullmatch(patterns[0], other) for other in ("lakehouse", "lakehouse_uat", "default_catalog") if other != catalog)


def test_view_lineage_is_one_incremental_workflow_per_environment():
    items = dp.load_all(ROOT / "data-products")
    built = configs.starrocks_configs(items, "uat", "lineage", SECRETS)
    assert len(built) == 1
    source = built[0]["source"]
    assert (source["type"], source["serviceName"]) == ("starrocks-lineage", "starrocks_uat")
    config = source["sourceConfig"]["config"]
    assert config["type"] == "DatabaseLineage" and config["processViewLineage"] and config["incrementalLineageProcessing"]
    assert not (config["processQueryLineage"] or config["processStoredProcedureLineage"] or config["processCrossDatabaseLineage"])
    assert config["databaseFilterPattern"]["includes"] == ["^default_catalog$", "^lakehouse_uat$"]
    assert config["schemaFilterPattern"]["includes"] == ["^audit_lhuat$", "^default_lhuat$"]


def test_selected_tables_filter_by_exact_fqn_and_empty_catalogs_are_left_out():
    items = dp.load_all(ROOT / "data-products")
    wanted = {"lakehouse_uat": ["starrocks_uat.lakehouse_uat.default_lhuat.tpch_orders"], "default_catalog": []}
    for mode in ("profiler", "samples"):
        built = configs.starrocks_configs(items, "uat", mode, SECRETS, tables=wanted)
        assert [c["source"]["serviceConnection"]["config"]["databaseName"] for c in built] == ["lakehouse_uat"]
        config = built[0]["source"]["sourceConfig"]["config"]
        assert config["useFqnForFiltering"] is True
        assert config["databaseFilterPattern"]["includes"] == ["^starrocks_uat\\.lakehouse_uat$"]
        table = re.compile(config["tableFilterPattern"]["includes"][0])
        assert table.fullmatch("starrocks_uat.lakehouse_uat.default_lhuat.tpch_orders")
        assert not table.fullmatch("starrocks_uat.lakehouse_uat.default_lhuat.tpch_orders_db_brz")
        schemas = config["schemaFilterPattern"]["includes"]
        assert any(re.fullmatch(p, "starrocks_uat.lakehouse_uat.default_lhuat") for p in schemas)
        assert not any(re.fullmatch(p, "default_lhuat") for p in schemas)
    assert configs.starrocks_configs(items, "uat", "profiler", SECRETS, tables={}) == []
