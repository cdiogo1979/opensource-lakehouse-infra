"""Spark lineage settings in lakehouse_spark (intent 20261202-spark-openlineage-capture, OL-1 to OL-6, OL-8)."""

import json
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pytest
from hypothesis import given, settings, strategies as st

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "infra/workload-python/python"))
import lakehouse_spark as ls  # noqa: E402

NOW = datetime(2026, 12, 2, 10, 30, tzinfo=timezone.utc)
RUN = "9fb39fa0-2663-437c-b0f5-e1c5508e7cab"
AIRFLOW_ENV = {"LAKEHOUSE_TOKEN_PROVIDER": "airflow", **{name: f"value-{i}" for i, name in enumerate(ls.AIRFLOW_SETTINGS)}}
names = st.from_regex(r"[a-z0-9][a-z0-9-]{0,20}[a-z0-9]", fullmatch=True)


@pytest.fixture
def keys(tmp_path, monkeypatch):
    writers, readers = tmp_path / "lineage", tmp_path / "readers"
    writers.mkdir()
    readers.mkdir()
    monkeypatch.setattr(ls, "LINEAGE_KEY_DIR", writers)
    monkeypatch.setattr(ls, "LINEAGE_READER_KEY_DIR", readers)
    return writers, readers


def test_the_prefix_is_product_environment_utc_day_and_run():
    assert ls.lineage_prefix("default", "uat", NOW, RUN) == f"default/uat/2026-12-02/{RUN}/"
    late = datetime(2026, 12, 2, 23, 30, tzinfo=timezone(__import__("datetime").timedelta(hours=-5)))
    assert ls.lineage_prefix("default", "uat", late, RUN).startswith("default/uat/2026-12-03/")
    for bad in (("Default", "uat"), ("default", "u/at"), ("-x", "uat"), ("default", "")):
        with pytest.raises(ValueError):
            ls.lineage_prefix(*bad, NOW, RUN)
    with pytest.raises(ValueError):
        ls.lineage_prefix("default", "uat", NOW, "not-a-uuid")


def test_settings_add_the_listener_the_s3_transport_and_disable_risky_facets():
    s = ls.lineage_settings("audit", "prod", RUN, NOW)
    assert s == {
        "spark.extraListeners": "io.openlineage.spark.agent.OpenLineageSparkListener",
        "spark.openlineage.transport.type": "transform",
        "spark.openlineage.transport.transformerClass": "local.lakehouse.spark.lineage.LineageBucketInputs",
        "spark.openlineage.transport.transformerProperties.namespace": "s3://lakehouse-lineage",
        "spark.openlineage.transport.transport.type": "s3",
        "spark.openlineage.transport.transport.endpoint": "http://rustfs:9000",
        "spark.openlineage.transport.transport.bucketName": "lakehouse-lineage",
        "spark.openlineage.transport.transport.fileNamePrefix": f"audit/prod/2026-12-02/{RUN}/",
        "spark.openlineage.namespace": "lakehouse.audit.prod",
        "spark.openlineage.facets.disabled": "[spark_unknown;spark.logicalPlan;debug]",
    }


def test_no_key_means_no_lineage_at_all(keys):
    assert ls._session_lineage({**AIRFLOW_ENV, "LAKEHOUSE_PRODUCT": "default", "LAKEHOUSE_ENVIRONMENT": "uat"}, NOW) == {}
    assert ls._session_lineage({"JUPYTERHUB_API_TOKEN": "t", "LAKEHOUSE_PRODUCT": "default"}, NOW) == {}
    assert ls._session_lineage({"JUPYTERHUB_API_TOKEN": "t"}, NOW) == {}
    (keys[0] / "default-uat").mkdir()  # a folder, not a key file
    assert ls._session_lineage({**AIRFLOW_ENV, "LAKEHOUSE_PRODUCT": "default", "LAKEHOUSE_ENVIRONMENT": "uat"}, NOW) == {}


def test_an_airflow_task_uses_the_factory_run_id_and_parent_and_never_sets_the_jvm_option(keys):
    (keys[0] / "default-uat").write_text("[default]\n")
    environ = {**AIRFLOW_ENV, "LAKEHOUSE_PRODUCT": "default", "LAKEHOUSE_ENVIRONMENT": "uat", "LAKEHOUSE_LINEAGE_RUN_ID": RUN,
               "LAKEHOUSE_LINEAGE_PARENT_NAMESPACE": "lakehouse.default.uat", "LAKEHOUSE_LINEAGE_PARENT_NAME": "default-uat-tpch_medallion.submit_tpch_region_load",
               "LAKEHOUSE_LINEAGE_PARENT_RUN_ID": RUN}
    s = ls._session_lineage(environ, NOW)
    assert s["spark.openlineage.transport.transport.fileNamePrefix"] == f"default/uat/2026-12-02/{RUN}/"
    assert (s["spark.openlineage.parentJobNamespace"], s["spark.openlineage.parentJobName"], s["spark.openlineage.parentRunId"]) == (
        "lakehouse.default.uat", "default-uat-tpch_medallion.submit_tpch_region_load", RUN)
    assert "spark.driver.extraJavaOptions" not in s  # set by the factory on spark-submit (OL-6)


def test_a_partial_parent_is_left_out(keys):
    (keys[0] / "default-uat").write_text("[default]\n")
    s = ls._session_lineage({**AIRFLOW_ENV, "LAKEHOUSE_PRODUCT": "default", "LAKEHOUSE_ENVIRONMENT": "uat", "LAKEHOUSE_LINEAGE_PARENT_NAME": "x"}, NOW)
    assert not any(key.startswith("spark.openlineage.parent") for key in s)


def test_a_jupyter_session_gets_a_new_run_and_the_key_on_the_driver_jvm_only(keys):
    (keys[0] / "default-dev").write_text("[default]\n")
    s = ls._session_lineage({"JUPYTERHUB_API_TOKEN": "t", "LAKEHOUSE_PRODUCT": "default"}, NOW)
    run = s["spark.openlineage.transport.transport.fileNamePrefix"].split("/")[3]
    assert uuid.UUID(run) and s["spark.openlineage.namespace"] == "lakehouse.default.dev"
    assert s["spark.driver.extraJavaOptions"] == f"-Daws.sharedCredentialsFile={keys[0] / 'default-dev'}"


def test_reader_settings_give_s3a_the_reader_key_for_the_lineage_bucket_only(keys):
    assert ls.lineage_reader_settings("audit") == {}
    (keys[1] / "audit").write_text(json.dumps({"access_key": "lineage-reader-audit", "secret_key": "s" * 40}))
    assert ls.lineage_reader_settings("audit") == {
        "spark.hadoop.fs.s3a.bucket.lakehouse-lineage.access.key": "lineage-reader-audit",
        "spark.hadoop.fs.s3a.bucket.lakehouse-lineage.secret.key": "s" * 40,
    }
    assert ls.lineage_reader_settings("../audit") == {} and ls.lineage_reader_settings(None) == {}


def test_quiet_loggers_include_the_openlineage_noise():
    assert {"io.openlineage.spark.agent.lifecycle.ContextFactory", "io.openlineage.spark.agent.lifecycle.SparkOpenLineageExtensionVisitorWrapper"} <= set(ls.QUIET_LOGGERS)


@settings(derandomize=True, max_examples=200)
@given(names, names, st.uuids(), st.dictionaries(st.sampled_from(["LAKEHOUSE_INITIAL_ACCESS_TOKEN", "LAKEHOUSE_RUN_CAPABILITY", "AWS_SECRET_ACCESS_KEY"]), st.text(min_size=12, max_size=30)))
def test_settings_are_stable_and_never_carry_an_environment_secret(product, environment, run, secrets):
    first = ls.lineage_settings(product, environment, str(run), NOW)
    assert first == ls.lineage_settings(product, environment, str(run), NOW)
    assert first["spark.openlineage.transport.transport.fileNamePrefix"] == ls.lineage_prefix(product, environment, NOW, str(run))
    assert all(f in first["spark.openlineage.facets.disabled"] for f in ("spark_unknown", "spark.logicalPlan", "debug"))
    values = " ".join(first.values())
    assert not any(secret in values for secret in secrets.values() if secret.strip() and secret not in (product, environment))
