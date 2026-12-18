"""The OpenMetadata step of the product scripts (BR-D7): optional module, errors, no secrets."""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("openmetadata_product_sync", ROOT / "scripts/operations/openmetadata-product-sync.py")
sync = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sync)


@pytest.fixture
def secrets(tmp_path, monkeypatch):
    token, keycloak = tmp_path / "token", tmp_path / "keycloak"
    token.write_text("s3cr3t-token\n")
    keycloak.write_text("s3cr3t-keycloak\n")
    monkeypatch.setattr(sync, "TOKEN_FILE", token)
    monkeypatch.setattr(sync, "KEYCLOAK_SECRET_FILE", keycloak)
    return token


def test_not_running_is_a_notice_and_success(secrets, monkeypatch, capsys):
    monkeypatch.setattr(sync, "running", lambda base: False)
    assert sync.main([]) == 0
    assert "OpenMetadata is not running" in capsys.readouterr().out


def test_not_installed_is_a_notice_and_success(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sync, "TOKEN_FILE", tmp_path / "missing")
    monkeypatch.setattr(sync, "running", lambda base: True)
    assert sync.main(["--dry-run"]) == 0
    assert "OpenMetadata is not running" in capsys.readouterr().out


def test_a_failure_exits_1_and_prints_no_secret(secrets, monkeypatch, capsys):
    import lakehouse_openmetadata.access as access

    class Broken:
        def __init__(self, *args, **kwargs):
            raise RuntimeError("Keycloak service-account login failed (openmetadata-sync)")

    monkeypatch.setattr(sync, "running", lambda base: True)
    monkeypatch.setattr(access, "Keycloak", Broken)
    assert sync.main([]) == 1
    out = capsys.readouterr()
    assert "OpenMetadata sync failed" in out.err and "rerun" in out.err
    assert "s3cr3t" not in out.out + out.err


def test_port_comes_from_the_environment_then_env_file(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENMETADATA_HOST_PORT", "9595")
    assert sync.host_port() == "9595"
    monkeypatch.delenv("OPENMETADATA_HOST_PORT")
    monkeypatch.setattr(sync, "ROOT", tmp_path)
    (tmp_path / ".env").write_text("A=1\nOPENMETADATA_HOST_PORT=8686\n")
    assert sync.host_port() == "8686"
    (tmp_path / ".env").write_text("A=1\n")
    assert sync.host_port() == "8585"
