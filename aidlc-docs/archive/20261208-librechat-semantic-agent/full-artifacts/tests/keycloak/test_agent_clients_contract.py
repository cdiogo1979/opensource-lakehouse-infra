"""Keycloak clients of the LibreChat data agent: starrocks-oauth2 and librechat (FR-1.4, FR-3, C2)."""

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("keycloak_bootstrap_agent", ROOT / "infra/keycloak/bootstrap-realm.py")
bootstrap = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bootstrap)
MAIN = (ROOT / "infra/keycloak/bootstrap-realm.py").read_text(encoding="utf-8").split("def main()", 1)[1]
CONTRACT = json.loads((ROOT / "infra/keycloak/realm-contract.json").read_text(encoding="utf-8"))["clients"]


def test_starrocks_oauth2_client():
    client = bootstrap.starrocks_oauth2_client_configuration("s", 8030)
    assert client["clientId"] == "starrocks-oauth2" and client["secret"] == "s"
    assert client["standardFlowEnabled"] and not client["publicClient"]
    assert not client["directAccessGrantsEnabled"] and not client["serviceAccountsEnabled"]
    assert client["redirectUris"] == ["http://localhost:8030/api/oauth2", "http://127.0.0.1:8030/api/oauth2"]
    assert client["redirectUris"] == CONTRACT["starrocks-oauth2"]["redirect_uris"]


def test_librechat_client():
    client = bootstrap.librechat_client_configuration("s", 3080)
    assert client["clientId"] == "librechat" and client["attributes"] == {"pkce.code.challenge.method": "S256"}
    assert client["standardFlowEnabled"] and not client["publicClient"] and not client["directAccessGrantsEnabled"]
    assert client["redirectUris"] == CONTRACT["librechat"]["redirect_uris"]


def test_both_redirects_follow_published_ports():
    for client_id, path in (("starrocks-oauth2", "/api/oauth2"), ("librechat", "/oauth/openid/callback")):
        moved = bootstrap.PORT_MOVABLE_CLIENTS[client_id]
        assert moved(bootstrap.loopback_uris(8030, path), bootstrap.loopback_uris(18030, path))
        assert not moved(bootstrap.loopback_uris(8030, path), bootstrap.loopback_uris(8030, "/other"))


def test_starrocks_client_follows_starrocks_and_librechat_client_is_requested():
    assert 'default=Path(".runtime/credentials/starrocks-oauth2-client-secret")' in MAIN
    assert "starrocks_oauth2_secret = read_secret(args.starrocks_oauth2_secret_file) if starrocks_oauth2 else None" in MAIN
    assert "librechat_secret = read_secret(args.librechat_secret_file) if args.librechat_secret_file else None" in MAIN
    assert 'host_port("STARROCKS_HTTP_PORT", STARROCKS_DEFAULT_HTTP_PORT)' in MAIN and 'host_port("LIBRECHAT_HOST_PORT", LIBRECHAT_DEFAULT_PORT)' in MAIN


def test_starrocks_enabled_reads_env_then_file(monkeypatch, tmp_path):
    env = tmp_path / ".env"
    env.write_text("STARROCKS_ENABLED=false\n")
    monkeypatch.delenv("STARROCKS_ENABLED", raising=False)
    assert bootstrap.starrocks_enabled(env) is False
    assert bootstrap.starrocks_enabled(tmp_path / "none") is True
    monkeypatch.setenv("STARROCKS_ENABLED", "true")
    assert bootstrap.starrocks_enabled(env) is True


def test_runtime_creates_and_stages_the_starrocks_client_secret():
    runtime = (ROOT / "scripts/setup/prepare-runtime.py").read_text(encoding="utf-8")
    assert 'read_or_create("starrocks-oauth2-client-secret", secrets.token_hex(32))' in runtime
    assert '        "starrocks-oauth2-client-secret",\n' in runtime


def test_keycloak_reaches_librechat_under_the_canonical_issuer_host():
    core = (ROOT / "compose.core.yml").read_text(encoding="utf-8")
    assert "      librechat-identity:\n        aliases: [keycloak.localhost]" in core
    networks = core.split("\nnetworks:\n", 1)[1]
    identity = networks.split("  librechat-identity:\n", 1)[1].split("\n  ", 1)[0]
    assert "name: lakehouse-local_librechat-identity" in networks and "internal: true" in networks.split("  librechat-identity:\n", 1)[1][:120]
    assert identity.strip().startswith("name: lakehouse-local_librechat-identity")
