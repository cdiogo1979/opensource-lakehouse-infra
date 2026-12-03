"""The platform's Spark lineage storage in RustFS (intent 20261202-spark-openlineage-capture, OL-4, OL-7 to OL-11)."""

import importlib.util
import json
import stat
import sys
from pathlib import Path

import pytest
import yaml
from hypothesis import given, settings, strategies as st

ROOT = Path(__file__).resolve().parents[2]


def load(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


lin = load("rustfs_bootstrap_lineage_test", "infra/rustfs/bootstrap-lineage.py")
ck = lin.CHECKPOINT
dp = lin.data_products
names = st.from_regex(r"[a-z0-9][a-z0-9-]{0,15}[a-z0-9]", fullmatch=True)


def test_names_and_users():
    assert lin.write_key_name("default", "uat") == "default-uat"
    assert lin.write_user("audit", "prod") == "lineage-audit-prod" and lin.reader_user("audit") == "lineage-reader-audit"
    for bad in ("Default", "a/b", "-x", "", "x" * 70):
        with pytest.raises(lin.LineageError):
            lin.write_key_name(bad, "uat")


def test_the_write_policy_allows_only_put_and_get_below_its_own_prefix():
    policy = lin.write_policy("default", "uat")
    assert policy["Statement"] == [{"Effect": "Allow", "Action": ["s3:GetObject", "s3:PutObject"], "Resource": ["arn:aws:s3:::lakehouse-lineage/default/uat/*"]}]


def test_the_reader_policy_lists_and_reads_the_lineage_bucket_only():
    statements = lin.reader_policy()["Statement"]
    assert {r for s in statements for r in s["Resource"]} == {"arn:aws:s3:::lakehouse-lineage", "arn:aws:s3:::lakehouse-lineage/*"}
    assert not any("Delete" in a or "Put" in a for s in statements for a in s["Action"])


def test_lifecycle_expires_objects_and_old_versions_after_30_days():
    text = lin.lifecycle_document().decode()
    assert "<Expiration><Days>30</Days></Expiration>" in text and "<NoncurrentDays>30</NoncurrentDays>" in text and "<Status>Enabled</Status>" in text


def test_the_staged_write_key_is_an_aws_credentials_file():
    assert lin.credentials_file({"access_key": "lineage-default-dev", "secret_key": "abc"}) == "[default]\naws_access_key_id = lineage-default-dev\naws_secret_access_key = abc\n"


def test_reader_keys_exist_only_for_products_reading_spark_lineage():
    default = dp.load_product(ROOT / "data-products/default.yaml")
    audit = dp.load_product(ROOT / "data-products/audit.yaml")
    assert lin.readers([default, audit]) == ["audit"]
    assert ("default", "prod") in lin.write_names([default]) and ("default", "dev") in lin.write_names([default])


class FakeClient:
    endpoint = "http://rustfs"

    def __init__(self):
        self.users, self.calls = {}, []

    def request(self, method, path, query, body=b""):
        self.calls.append((method, path, dict(query)))
        if path == "/rustfs/admin/v3/user-info":
            return (200 if query["accessKey"] in self.users else 404), b""
        if path == "/rustfs/admin/v3/add-user":
            self.users[query["accessKey"]] = json.loads(body)["secretKey"]
        return 200, b""


class FakePolicies:
    def __init__(self):
        self.ensured, self.removed = [], []

    def ensure_policy(self, client, name, document, previous=None, *, converge=False, dry_run=False):
        self.ensured.append((name, document))
        return "created"

    def remove_policy(self, client, name, dry_run):
        self.removed.append(name)


def test_a_write_key_is_created_stored_private_and_staged_as_credentials(tmp_path):
    client, policies = FakeClient(), FakePolicies()
    keys = lin.Keys(client, policies, lambda *a: None, tmp_path / "credentials", tmp_path / "mounts")
    assert keys.ensure_write("default", "uat") == "created"
    stored = tmp_path / "credentials/lineage-keys/default-uat"
    staged = tmp_path / "mounts/lineage-keys/default-uat"
    assert stat.S_IMODE(stored.stat().st_mode) == 0o600 and stat.S_IMODE(staged.stat().st_mode) == 0o644
    secret = client.users["lineage-default-uat"]
    assert json.loads(stored.read_text()) == {"access_key": "lineage-default-uat", "secret_key": secret}
    assert staged.read_text() == lin.credentials_file({"access_key": "lineage-default-uat", "secret_key": secret})
    assert policies.ensured == [("lineage-default-uat", lin.write_policy("default", "uat"))]
    assert ("PUT", "/rustfs/admin/v3/set-user-or-group-policy", {"policyName": "lineage-default-uat", "userOrGroup": "lineage-default-uat", "isGroup": "false"}) in client.calls


def test_rotation_changes_the_secret_and_an_unchanged_key_stays(tmp_path):
    class Probe:
        def __init__(self, endpoint, access, secret):
            pass

        def request(self, *a):
            return 404, b""

    client = FakeClient()
    keys = lin.Keys(client, FakePolicies(), Probe, tmp_path / "c", tmp_path / "m")
    keys.ensure_write("default", "uat")
    first = client.users["lineage-default-uat"]
    assert keys.ensure_write("default", "uat") == "unchanged" and client.users["lineage-default-uat"] == first
    assert keys.ensure_write("default", "uat", rotate=True) == "rotated" and client.users["lineage-default-uat"] != first


def test_prune_removes_keys_of_products_no_longer_in_the_model(tmp_path):
    client, policies = FakeClient(), FakePolicies()
    keys = lin.Keys(client, policies, lambda *a: None, tmp_path / "c", tmp_path / "m")
    keys.ensure_write("default", "uat")
    keys.ensure_write("gone", "dev")
    keys.ensure_reader("audit")
    assert keys.prune(["default-uat"], ["audit"]) == ["gone-dev"]
    assert not (tmp_path / "m/lineage-keys/gone-dev").exists() and not (tmp_path / "c/lineage-keys/gone-dev").exists()
    assert policies.removed == ["lineage-gone-dev"] and (tmp_path / "m/lineage-keys/default-uat").exists()


def test_checkpoint_keys_are_untouched():
    assert ck.checkpoint_policy("bucket-default-uat")["Statement"][1]["Resource"] == ["arn:aws:s3:::bucket-default-uat/checkpoints/*"]
    text = (ROOT / "infra/rustfs/bootstrap-checkpoint-keys.py").read_text()
    assert "lineage" not in text.lower()


@settings(derandomize=True, max_examples=200)
@given(names, names, names, names)
def test_write_policies_never_reach_another_prefix(product, environment, other_product, other_environment):
    resources = lin.write_policy(product, environment)["Statement"][0]["Resource"]
    assert resources == [f"arn:aws:s3:::lakehouse-lineage/{product}/{environment}/*"]
    if (product, environment) != (other_product, other_environment):
        assert resources != lin.write_policy(other_product, other_environment)["Statement"][0]["Resource"]


def test_the_audit_product_declares_the_source():
    audit = yaml.safe_load((ROOT / "data-products/audit.yaml").read_text())
    assert audit["platform_sources"]["spark_lineage"] == {"owner": "read", "developer": "read", "analyst": "none", "writer": "read"}
