"""Spark lineage keys for Jupyter servers (intent 20261202-spark-openlineage-capture, OL-1, OL-8, OL-13)."""

from pathlib import Path

import yaml

from infra.jupyter.hub import lakehouse_policy as policy

ROOT = Path(__file__).resolve().parents[2]
dp = policy.data_products
DEFAULT = dp.load_product(ROOT / "data-products/default.yaml")
AUDIT = dp.load_product(ROOT / "data-products/audit.yaml")


def groups(product, role):
    return [product.group(role)]


def test_owners_and_developers_get_their_products_dev_write_keys_only():
    assert policy.lineage_key_names(groups(DEFAULT, "developer"), [DEFAULT, AUDIT]) == ("default-dev",)
    assert policy.lineage_key_names(groups(DEFAULT, "owner") + groups(AUDIT, "developer"), [DEFAULT, AUDIT]) == ("audit-dev", "default-dev")
    assert policy.lineage_key_names(groups(DEFAULT, "analyst"), [DEFAULT, AUDIT]) == ()
    assert policy.lineage_key_names("not-a-list", [DEFAULT]) == () and policy.lineage_key_names([1], [DEFAULT]) == ()


def test_reader_keys_only_for_products_reading_spark_lineage():
    assert policy.lineage_reader_names(groups(AUDIT, "developer"), [DEFAULT, AUDIT]) == ("audit",)
    assert policy.lineage_reader_names(groups(DEFAULT, "owner"), [DEFAULT, AUDIT]) == ()
    assert policy.lineage_reader_names(groups(AUDIT, "analyst"), [DEFAULT, AUDIT]) == ()


def test_volumes_skip_missing_keys_and_unsafe_folders(tmp_path):
    staged = tmp_path / "lineage-keys"
    staged.mkdir()
    (staged / "default-dev").write_text("[default]\n")
    volumes = policy.lineage_key_volumes(("default-dev", "audit-dev"), "/host/lineage-keys", staged, "lineage-keys", "/run/secrets/lakehouse-lineage")
    assert volumes == {"/host/lineage-keys/default-dev": {"bind": "/run/secrets/lakehouse-lineage/default-dev", "mode": "ro"}}
    assert policy.lineage_key_volumes(("default-dev",), "relative/lineage-keys", staged, "lineage-keys", "/x") == {}
    assert policy.lineage_key_volumes(("default-dev",), "/host/other", staged, "lineage-keys", "/x") == {}
    assert policy.lineage_key_volumes(("default-dev",), "", staged, "lineage-keys", "/x") == {}


def test_the_hub_mounts_the_staged_folders_and_configures_the_spawner():
    compose = yaml.safe_load((ROOT / "compose.jupyter.yml").read_text())["services"]["jupyterhub"]
    assert "./.runtime/container-mounts/lineage-keys:/run/secrets/lineage-keys:ro" in compose["volumes"]
    assert "./.runtime/container-mounts/lineage-reader-keys:/run/secrets/lineage-reader-keys:ro" in compose["volumes"]
    config = (ROOT / "infra/jupyter/hub/jupyterhub_config.py").read_text()
    assert 'lineage_keys_host_dir = os.environ.get("JUPYTERHUB_LINEAGE_KEYS_HOST_DIR", "")' in config
