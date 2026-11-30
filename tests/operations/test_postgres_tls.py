"""TLS material of the audit-exporting Postgres databases (polaris-db: intent 20261126-polaris-audit-capture,
BR-6; airflow-postgres: intent 20261130-airflow-audit-exposure, AR-8, AR-9)."""

import importlib.util
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/setup"))
import postgres_tls as tls  # noqa: E402

TARGETS = [tls.POLARIS_DB, tls.AIRFLOW_DB]


@pytest.fixture
def dirs(tmp_path):
    if shutil.which("openssl") is None:
        pytest.skip("openssl not available")
    return tmp_path / "credentials", tmp_path / "mounts"


def san(path):
    return subprocess.run(["openssl", "x509", "-in", str(path), "-noout", "-ext", "subjectAltName"], capture_output=True, text=True).stdout


def subject(path, which):
    return subprocess.run(["openssl", "x509", "-in", str(path), "-noout", f"-{which}"], capture_output=True, text=True).stdout


@pytest.mark.parametrize("target", TARGETS, ids=lambda t: t.host)
def test_certificates_are_created_once_then_validated(dirs, target):
    paths = target.paths(*dirs)
    assert tls.prepare(target, *dirs) == "created"
    for name in ("ca_key", "server_key"):
        assert stat.S_IMODE(paths[name].stat().st_mode) == 0o600
    assert stat.S_IMODE(paths["ca_cert"].stat().st_mode) == 0o644
    assert f"DNS:{target.host}" in san(paths["server_cert"])
    assert target.ca_name in subject(paths["ca_cert"], "subject") and target.ca_name in subject(paths["server_cert"], "issuer")
    before = paths["server_cert"].read_bytes()
    assert tls.prepare(target, *dirs) == "valid" and paths["server_cert"].read_bytes() == before


@pytest.mark.parametrize("target", TARGETS, ids=lambda t: t.host)
def test_partial_or_unsafe_material_is_refused(dirs, target):
    paths = target.paths(*dirs)
    tls.prepare(target, *dirs)
    paths["server_key"].chmod(0o644)
    with pytest.raises(RuntimeError, match="0600"):
        tls.prepare(target, *dirs)
    paths["server_key"].unlink()
    with pytest.raises(RuntimeError, match="incomplete"):
        tls.prepare(target, *dirs)


@pytest.mark.parametrize("target", TARGETS, ids=lambda t: t.host)
def test_a_certificate_close_to_expiry_is_renewed_from_the_same_ca(dirs, target, monkeypatch):
    paths = target.paths(*dirs)
    tls.prepare(target, *dirs)
    ca = paths["ca_cert"].read_bytes()
    monkeypatch.setattr(tls, "RENEW_SECONDS", 400 * 86400)
    assert tls.prepare(target, *dirs) == "renewed"
    assert paths["ca_cert"].read_bytes() == ca


def test_a_certificate_of_one_database_doesnt_validate_for_the_other(dirs):
    tls.prepare(tls.POLARIS_DB, *dirs)
    tls.prepare(tls.AIRFLOW_DB, *dirs)
    polaris, airflow = tls.POLARIS_DB.paths(*dirs), tls.AIRFLOW_DB.paths(*dirs)
    assert subprocess.run(["openssl", "verify", "-CAfile", str(polaris["ca_cert"]), str(airflow["server_cert"])], capture_output=True).returncode != 0


def test_polaris_file_names_and_ca_are_unchanged():
    """AR-9: the generalized code keeps polaris-db's files and CA name (no new material on upgrade)."""
    credentials, mounts = ROOT / ".runtime/credentials", ROOT / ".runtime/container-mounts"
    assert tls.POLARIS_DB.paths() == {
        "ca_key": credentials / "polaris-db-ca-key.pem",
        "ca_cert": mounts / "polaris-db-ca.crt",
        "server_cert": credentials / "polaris-db-server.crt",
        "server_key": credentials / "polaris-db-server-key.pem",
    }
    assert (tls.POLARIS_DB.host, tls.POLARIS_DB.ca_name) == ("polaris-db", "Lakehouse Polaris DB CA")


def test_targets_never_share_a_file():
    first, second = (set(target.paths().values()) for target in TARGETS)
    assert not first & second


@pytest.mark.parametrize("script, target", [("prepare-polaris-db-certificates.py", "POLARIS_DB"), ("prepare-airflow-db-certificates.py", "AIRFLOW_DB")])
def test_the_wrappers_call_the_shared_code_for_their_database(script, target):
    text = (ROOT / "scripts/setup" / script).read_text()
    assert f"postgres_tls.main(postgres_tls.{target})" in text
    spec = importlib.util.spec_from_file_location(script.replace("-", "_")[:-3], ROOT / "scripts/setup" / script)
    spec.loader.exec_module(importlib.util.module_from_spec(spec))  # imports cleanly, does nothing on import
