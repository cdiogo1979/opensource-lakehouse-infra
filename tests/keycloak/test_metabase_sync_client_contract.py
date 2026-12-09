"""Keycloak client metabase-sync: a service account that reads users and groups only (C5)."""

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("keycloak_bootstrap_metabase", ROOT / "infra/keycloak/bootstrap-realm.py")
bootstrap = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bootstrap)
MAIN = (ROOT / "infra/keycloak/bootstrap-realm.py").read_text(encoding="utf-8").split("def main()", 1)[1]
CONTRACT = json.loads((ROOT / "infra/keycloak/realm-contract.json").read_text(encoding="utf-8"))["clients"]
CORE = (ROOT / "compose.core.yml").read_text(encoding="utf-8")


def test_client_has_only_the_client_credentials_flow():
    client = bootstrap.metabase_sync_client_configuration("s")
    assert client["clientId"] == "metabase-sync" and client["secret"] == "s"
    assert client["serviceAccountsEnabled"] and not client["publicClient"]
    assert not client["standardFlowEnabled"] and not client["directAccessGrantsEnabled"]
    assert "redirectUris" not in client


def test_contract_names_the_narrow_roles_and_secret_file():
    entry = CONTRACT["metabase-sync"]
    assert entry["service_account_roles"] == {"realm-management": list(bootstrap.METABASE_SYNC_ROLES)}
    assert bootstrap.METABASE_SYNC_ROLES == ("view-users", "query-groups")
    assert entry["secret_file"] == ".runtime/credentials/metabase-sync-client-secret"


def test_client_is_created_only_when_requested():
    assert "metabase_sync_secret = read_secret(args.metabase_sync_secret_file) if args.metabase_sync_secret_file else None" in MAIN
    assert "grant_service_account_roles(api, metabase_sync, METABASE_SYNC_ROLES)" in MAIN
    assert "metabase-sync-client=not-requested" in MAIN


class FakeApi:
    def __init__(self, held):
        self.held = held
        self.posted = []

    def request(self, method, path, payload=None, query=None):
        if method == "GET" and path.endswith("/clients") and query == {"clientId": "realm-management"}:
            return 200, [{"id": "rm", "clientId": "realm-management"}]
        if path.endswith("/service-account-user"):
            return 200, {"id": "sa"}
        if method == "GET" and path.endswith("/users/sa/role-mappings/clients/rm"):
            return 200, [{"id": name, "name": name} for name in self.held]
        if method == "GET" and "/clients/rm/roles/" in path:
            name = path.rsplit("/", 1)[1]
            return 200, {"id": name, "name": name}
        if method == "POST":
            self.posted.append((path, payload))
            return 204, None
        raise AssertionError((method, path, query))


@pytest.mark.parametrize("held, added", [((), ["view-users", "query-groups"]), (("view-users",), ["query-groups"]),
                                         (("view-users", "query-groups"), None)])
def test_service_account_roles_are_added_once(monkeypatch, held, added):
    monkeypatch.setattr(bootstrap, "find_client", lambda api, client_id: {"id": "rm"} if client_id == "realm-management" else None)
    api = FakeApi(held)
    bootstrap.grant_service_account_roles(api, {"id": "client"}, bootstrap.METABASE_SYNC_ROLES)
    if added is None:
        assert api.posted == []
    else:
        assert api.posted == [("/admin/realms/lakehouse/users/sa/role-mappings/clients/rm", [{"id": n, "name": n} for n in added])]


def test_identity_network_joins_ldap_and_keycloak_only_internally():
    ldap = CORE[CORE.index("  ldap:\n"):CORE.index("  keycloak:\n")]
    keycloak = CORE[CORE.index("  keycloak:\n"):CORE.index("  polaris-db:\n")]
    assert "networks: [core, metabase-identity]" in ldap
    assert "      metabase-identity: {}\n" in keycloak
    networks = CORE[CORE.index("\nnetworks:\n"):]
    block = networks.split("  metabase-identity:\n", 1)[1][:120]
    assert "name: lakehouse-local_metabase-identity" in block and "internal: true" in block
