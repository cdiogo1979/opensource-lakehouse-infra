#!/usr/bin/env python3
"""Bootstrap Metabase for the lakehouse (BR-11): setup, LDAP, the sync's API key, the
StarRocks connections, and "All Users" closed. Run from the host by start-metabase.

1. First-run setup with the break-glass admin metabase-admin@lakehouse.local.
2. LDAP sign-in (ldaps://ldap:636, bind cn=metabase), group sync off.
3. The API key "lakehouse-sync" in the Administrators group, written to
   .runtime/credentials/metabase-api-key (0600) and staged for the sync. Never printed.
4. One connection "<product> (<env>)" per StarRocks BI user, with verified TLS and a
   schema inclusion filter of the product's database.
5. "All Users" may not query the managed connections and has no access to the root
   collection (Metabase grants both by default).
6. When the OpenMetadata module is enabled (its secrets exist, intent 20261217-openmetadata):
   the group "OpenMetadata ingestion", reading the products' collections and their
   sub-collections and no query creation, and its API key "openmetadata-ingest", written to
   .runtime/credentials/openmetadata-metabase-api-key (0600) and staged for the ingestion task.

Idempotent: a second run changes nothing. Connections of removed products are reported,
not deleted. Secrets are read from files and never printed; errors name the operation
and the HTTP status, never a response body.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "infra" / "starrocks"))
import starrocks_common as sr  # noqa: E402

CREDENTIALS = ROOT / ".runtime" / "credentials"
ADMIN_EMAIL = "metabase-admin@lakehouse.local"
SITE_NAME = "Lakehouse"
API_KEY_NAME = "lakehouse-sync"
API_KEY_FILE = "metabase-api-key"
ADMINISTRATORS = "Administrators"
ALL_USERS = "All Users"
ENGINE = "starrocks"
FE_HOST, FE_PORT = "starrocks-fe", 9030
# The FE's certificate is checked against the platform CA (mounted into the container).
TLS_OPTIONS = "useSSL=true&sslMode=verify-full&serverSslCert=/run/certs/starrocks-ca.crt"
LDAP_SETTINGS = {
    "ldap-host": "ldap",
    "ldap-port": 636,
    "ldap-security": "ssl",
    "ldap-bind-dn": "cn=metabase,ou=services,dc=lakehouse,dc=local",
    "ldap-user-base": "ou=people,dc=lakehouse,dc=local",
    "ldap-user-filter": "(&(objectClass=inetOrgPerson)(|(uid={login})(mail={login})))",
    "ldap-attribute-email": "mail",
    "ldap-attribute-firstname": "givenName",
    "ldap-attribute-lastname": "sn",
    "ldap-group-sync": False,
    "ldap-enabled": True,
}
# Metabase answers with this in place of a stored secret; sending it back keeps the secret.
MASKED = "**MetabasePass**"


class BootstrapError(Exception):
    """A safe failure: names the operation, never a secret or a response body."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


# Metabase tests a new connection before saving it and answers 400 when the test fails. The first
# test can fail transiently while Metabase starts syncing the connection created just before
# ("could not load system variables"; Build and Test), so a create is tried a few times.
CREATE_ATTEMPTS = 4
CREATE_RETRY_SECONDS = 10


# ---- Pure planning ----

@dataclass(frozen=True)
class Connection:
    name: str
    details: dict


def connection_name(user: sr.BiUser) -> str:
    return f"{user.product} ({user.environment})"


def connection_details(user: sr.BiUser, password: str) -> dict:
    """The community driver's properties (trial M-3, M-5)."""
    return {
        "host": FE_HOST,
        "port": FE_PORT,
        "catalog": user.catalog,
        "dbname": user.database,
        "user": user.name,
        "password": password,
        "additional-options": TLS_OPTIONS,
        # dbname alone doesn't limit the sync to the product's database (trial M-5).
        "schema-filters-type": "inclusion",
        "schema-filters-patterns": user.database,
    }


def desired_connections(users: tuple[sr.BiUser, ...], passwords: dict[str, str]) -> list[Connection]:
    return [Connection(connection_name(user), connection_details(user, passwords[user.name])) for user in users]


def plan_connection(current: dict | None, desired: Connection, rotate: bool = False) -> tuple[str, dict]:
    """("create" | "update" | "equal", the details to send). The password is sent on create
    and with ``rotate``; otherwise Metabase keeps the stored one (MASKED)."""
    if current is None:
        return "create", desired.details
    if current.get("engine") != ENGINE:
        raise BootstrapError(f"Connection {desired.name!r} exists with another engine; no changes applied.")
    stored = current.get("details") or {}
    drift = [key for key, value in desired.details.items() if key != "password" and str(stored.get(key)) != str(value)]
    if not drift and not rotate:
        return "equal", {}
    details = dict(desired.details)
    if not rotate:
        details["password"] = MASKED
    return "update", details


def unmanaged_connections(databases: list[dict], desired: list[Connection]) -> list[str]:
    """StarRocks connections that look like the platform's but match no BI user (a removed product)."""
    names = {connection.name for connection in desired}
    return sorted(db["name"] for db in databases if db.get("engine") == ENGINE and db.get("name") not in names)


def data_permissions_patch(graph: dict, group_id: int, database_ids: list[int]) -> dict:
    """The "All Users" entries that still allow queries on managed connections (BR-2.1)."""
    current = (graph.get("groups") or {}).get(str(group_id)) or {}
    patch = {}
    for database_id in database_ids:
        entry = current.get(str(database_id)) or {}
        if entry.get("create-queries", "no") != "no":  # Metabase leaves the default ("no") out of the graph
            patch[str(database_id)] = {"view-data": "unrestricted", "create-queries": "no"}
    return patch


def root_collection_patch(graph: dict, group_id: int) -> dict:
    current = (graph.get("groups") or {}).get(str(group_id)) or {}
    return {} if current.get("root", "none") == "none" else {"root": "none"}  # "none" is left out of the graph


def ldap_drift(settings: dict[str, object]) -> list[str]:
    return [key for key, value in LDAP_SETTINGS.items() if str(settings.get(key)).lower() != str(value).lower()]


# ---- Metabase API ----

class MetabaseApi:
    def __init__(self, base_url: str, timeout: int = 60) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session: str | None = None

    def request(self, method: str, path: str, body: object | None = None, *, operation: str,
                expected: tuple[int, ...] = (200,), api_key: str | None = None) -> object:
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if api_key:
            headers["X-API-Key"] = api_key
        elif self.session:
            headers["X-Metabase-Session"] = self.session
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(self.base_url + path, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                status, text = response.status, response.read()
        except urllib.error.HTTPError as error:
            status, text = error.code, b""
        except (urllib.error.URLError, OSError) as error:
            raise BootstrapError(f"Metabase is unreachable during: {operation}") from error
        if status not in expected:
            raise BootstrapError(f"Metabase refused {operation} (HTTP {status})", status)
        try:
            return json.loads(text) if text else None
        except ValueError:
            return None

    def status(self, method: str, path: str, *, api_key: str | None = None) -> int:
        headers = {"X-API-Key": api_key} if api_key else ({"X-Metabase-Session": self.session} if self.session else {})
        try:
            with urllib.request.urlopen(urllib.request.Request(self.base_url + path, method=method, headers=headers), timeout=self.timeout) as response:
                return response.status
        except urllib.error.HTTPError as error:
            return error.code
        except (urllib.error.URLError, OSError):
            return 0

    def wait_healthy(self, seconds: int) -> None:
        deadline = time.monotonic() + seconds
        while self.status("GET", "/api/health") != 200:
            if time.monotonic() >= deadline:
                raise BootstrapError("Metabase did not become healthy")
            time.sleep(3)


# ---- Steps ----

def ensure_setup(api: MetabaseApi, admin_password: str) -> str:
    properties = api.request("GET", "/api/session/properties", operation="read session properties")
    if properties.get("has-user-setup"):
        return "already-set-up"
    api.request("POST", "/api/setup", {
        "token": properties.get("setup-token"),
        "user": {"first_name": "Metabase", "last_name": "Admin", "email": ADMIN_EMAIL, "password": admin_password, "site_name": SITE_NAME},
        "prefs": {"site_name": SITE_NAME, "site_locale": "en", "allow_tracking": False},
    }, operation="first-run setup")
    return "set-up"


def login(api: MetabaseApi, admin_password: str) -> None:
    session = api.request("POST", "/api/session", {"username": ADMIN_EMAIL, "password": admin_password}, operation="break-glass admin login")
    api.session = (session or {}).get("id")
    if not api.session:
        raise BootstrapError("Metabase returned no session for the break-glass admin")


def ensure_ldap(api: MetabaseApi, bind_password: str, force: bool) -> str:
    # A setting at its default reads as value null, with the default beside it.
    settings = {item.get("key"): item.get("default") if item.get("value") is None else item.get("value")
                for item in api.request("GET", "/api/setting", operation="read settings") or []}
    if not ldap_drift(settings) and not force:
        return "unchanged"
    api.request("PUT", "/api/ldap/settings", {**LDAP_SETTINGS, "ldap-password": bind_password}, operation="set LDAP settings",
                expected=(200, 204))
    return "set"


def group_ids(api: MetabaseApi) -> dict[str, int]:
    return {group["name"]: group["id"] for group in api.request("GET", "/api/permissions/group", operation="list groups") or []}


OPENMETADATA_GROUP = "OpenMetadata ingestion"
OPENMETADATA_KEY_NAME = "openmetadata-ingest"
OPENMETADATA_KEY_FILE = "openmetadata-metabase-api-key"
OPENMETADATA_MARKER = "openmetadata-db-password"  # written by prepare-openmetadata.py: the module is enabled


def product_collection_ids(collections: list[dict], products: list[str]) -> list[int]:
    """The top-level collection of each product and every collection below it (BR-1.3)."""
    tops = {c["id"]: c["name"] for c in collections
            if isinstance(c.get("id"), int) and c.get("location") == "/" and c.get("name") in products and not c.get("personal_owner_id")}
    found = set(tops)
    for collection in collections:
        location = collection.get("location") or ""
        if isinstance(collection.get("id"), int) and any(location.startswith(f"/{top}/") for top in tops):
            found.add(collection["id"])
    return sorted(found)


def ensure_openmetadata_access(api: MetabaseApi, credentials: Path, database_ids: list[int]) -> str:
    groups = group_ids(api)
    if OPENMETADATA_GROUP not in groups:
        created = api.request("POST", "/api/permissions/group", {"name": OPENMETADATA_GROUP}, operation="create the OpenMetadata group")
        groups[OPENMETADATA_GROUP] = created["id"]
    group = groups[OPENMETADATA_GROUP]
    collections = api.request("GET", "/api/collection", operation="list collections") or []
    wanted = product_collection_ids(collections, [p.name for p in sr.PRODUCTS])
    graph = api.request("GET", "/api/collection/graph", operation="read collection permissions")
    current = (graph.get("groups") or {}).get(str(group)) or {}
    patch = {str(cid): "read" for cid in wanted if current.get(str(cid)) != "read"}
    if patch:
        api.request("PUT", "/api/collection/graph", {"revision": graph["revision"], "groups": {str(group): patch}},
                    operation="let OpenMetadata read the product collections")
    data = api.request("GET", "/api/permissions/graph", operation="read data permissions")
    entries = (data.get("groups") or {}).get(str(group)) or {}
    data_patch = {str(d): {"view-data": "unrestricted", "create-queries": "no"} for d in database_ids
                  if (entries.get(str(d)) or {}).get("view-data") != "unrestricted"}
    if data_patch:
        api.request("PUT", "/api/permissions/graph", {"revision": data["revision"], "groups": {str(group): data_patch}},
                    operation="let OpenMetadata read connection metadata")
    return ensure_api_key(api, credentials, group, OPENMETADATA_KEY_NAME, OPENMETADATA_KEY_FILE)


def ensure_api_key(api: MetabaseApi, credentials: Path, administrators: int, name: str = API_KEY_NAME, file: str = API_KEY_FILE) -> str:
    path = credentials / file
    if path.is_file() and not path.is_symlink():
        key = path.read_text(encoding="utf-8").strip()
        if key and api.status("GET", "/api/user/current", api_key=key) == 200:
            return "unchanged"
    keys = api.request("GET", "/api/api-key", operation="list API keys") or []
    existing = next((item for item in keys if item.get("name") == name), None)
    if existing:
        result = api.request("PUT", f"/api/api-key/{existing['id']}/regenerate", operation=f"regenerate the API key {name}")
    else:
        result = api.request("POST", "/api/api-key", {"name": name, "group_id": administrators}, operation=f"create the API key {name}")
    key = (result or {}).get("unmasked_key")
    if not key:
        raise BootstrapError("Metabase returned no API key")
    write_private(path, key + "\n")
    return "regenerated" if existing else "created"


def write_private(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(text)
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def create_connection(api: MetabaseApi, connection: Connection, details: dict, sleep=time.sleep) -> dict:
    for attempt in range(1, CREATE_ATTEMPTS + 1):
        try:
            return api.request("POST", "/api/database", {"engine": ENGINE, "name": connection.name, "details": details, "is_full_sync": True},
                               operation=f"create connection {connection.name}")
        except BootstrapError as error:
            if error.status != 400 or attempt == CREATE_ATTEMPTS:
                raise
            sleep(CREATE_RETRY_SECONDS)
    raise AssertionError("unreachable")


def ensure_connections(api: MetabaseApi, desired: list[Connection], rotate: bool, sleep=time.sleep) -> tuple[dict[str, int], dict[str, list[str]]]:
    listing = api.request("GET", "/api/database", operation="list connections")
    databases = listing.get("data", []) if isinstance(listing, dict) else (listing or [])
    by_name = {db["name"]: db for db in databases}
    ids: dict[str, int] = {}
    report: dict[str, list[str]] = {"created": [], "updated": [], "unchanged": [], "unmanaged": unmanaged_connections(databases, desired)}
    for connection in desired:
        current = by_name.get(connection.name)
        if current is not None:
            current = api.request("GET", f"/api/database/{current['id']}", operation=f"read connection {connection.name}")
        action, details = plan_connection(current, connection, rotate)
        if action == "create":
            created = create_connection(api, connection, details, sleep)
            ids[connection.name] = created["id"]
            report["created"].append(connection.name)
        else:
            ids[connection.name] = current["id"]
            if action == "update":
                api.request("PUT", f"/api/database/{current['id']}", {"details": details}, operation=f"update connection {connection.name}")
                report["updated"].append(connection.name)
            else:
                report["unchanged"].append(connection.name)
    return ids, report


def remove_sample_content(api: MetabaseApi) -> list[str]:
    """Setup adds a sample SQLite database, which every person could query with native SQL, and an
    "Examples" collection built on it (found in Build and Test). Both go: the database is deleted
    and the collection archived. Metabase doesn't add them again at restart."""
    removed: list[str] = []
    listing = api.request("GET", "/api/database", operation="list connections")
    for database in (listing.get("data", []) if isinstance(listing, dict) else (listing or [])):
        if database.get("is_sample"):
            api.request("DELETE", f"/api/database/{database['id']}", operation="delete the sample database", expected=(200, 204))
            removed.append("sample database")
    for collection in api.request("GET", "/api/collection", operation="list collections") or []:
        if collection.get("is_sample") and not collection.get("archived"):
            api.request("PUT", f"/api/collection/{collection['id']}", {"archived": True}, operation="archive the sample collection")
            removed.append("sample collection")
    return removed


def close_all_users(api: MetabaseApi, all_users: int, database_ids: list[int]) -> list[str]:
    """BR-2.1 and BR-2.2 for "All Users": no queries on managed connections, no root collection."""
    changed = []
    graph = api.request("GET", "/api/permissions/graph", operation="read data permissions")
    patch = data_permissions_patch(graph, all_users, database_ids)
    if patch:
        api.request("PUT", "/api/permissions/graph", {"revision": graph["revision"], "groups": {str(all_users): patch}},
                    operation="close data permissions of All Users")
        changed.append("data")
    collections = api.request("GET", "/api/collection/graph", operation="read collection permissions")
    root = root_collection_patch(collections, all_users)
    if root:
        api.request("PUT", "/api/collection/graph", {"revision": collections["revision"], "groups": {str(all_users): root}},
                    operation="close the root collection to All Users")
        changed.append("root collection")
    return changed


def stage_openmetadata_key(credentials: Path) -> None:
    """A container-readable copy for the DAG's metabase task (.runtime/container-mounts/openmetadata)."""
    target = ROOT / ".runtime" / "container-mounts" / "openmetadata" / "metabase-api-key"
    data = (credentials / OPENMETADATA_KEY_FILE).read_text(encoding="utf-8")
    write_private(target, data)
    target.chmod(0o644)


def stage_api_key() -> None:
    spec = importlib.util.spec_from_file_location("prepare_runtime", ROOT / "scripts/setup/prepare-runtime.py")
    runtime = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runtime)  # type: ignore[union-attr]
    runtime.stage_readonly_mount(API_KEY_FILE, 0o644)


def read_passwords(credentials: Path) -> dict[str, str]:
    return {user.name: sr.read_secret(credentials / user.password_file) for user in sr.BI_USERS}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default=f"http://127.0.0.1:{sr.env_setting('METABASE_HOST_PORT', '3000')}")
    parser.add_argument("--credentials-dir", type=Path, default=CREDENTIALS)
    parser.add_argument("--wait-seconds", type=int, default=300)
    parser.add_argument("--rotate-bi", action="store_true", help="send the BI passwords from their files again (after reconcile --rotate-bi)")
    parser.add_argument("--force-ldap", action="store_true", help="send the LDAP settings and bind password again")
    args = parser.parse_args(argv)
    api = MetabaseApi(args.url)
    try:
        sr.require_products()
        admin_password = sr.read_secret(args.credentials_dir / "metabase-admin-password")
        bind_password = sr.read_secret(args.credentials_dir / "ldap-metabase-password")
        passwords = read_passwords(args.credentials_dir)
        api.wait_healthy(args.wait_seconds)
        setup = ensure_setup(api, admin_password)
        login(api, admin_password)
        ldap = ensure_ldap(api, bind_password, args.force_ldap)
        groups = group_ids(api)
        if ADMINISTRATORS not in groups or ALL_USERS not in groups:
            raise BootstrapError("Metabase's built-in groups are missing")
        key = ensure_api_key(api, args.credentials_dir, groups[ADMINISTRATORS])
        stage_api_key()
        removed = remove_sample_content(api)
        ids, connections = ensure_connections(api, desired_connections(sr.BI_USERS, passwords), args.rotate_bi)
        closed = close_all_users(api, groups[ALL_USERS], sorted(ids.values()))
        openmetadata = "not enabled"
        if (args.credentials_dir / OPENMETADATA_MARKER).is_file():
            openmetadata = "key " + ensure_openmetadata_access(api, args.credentials_dir, sorted(ids.values()))
            stage_openmetadata_key(args.credentials_dir)
    except (BootstrapError, sr.StarRocksError, RuntimeError) as error:
        print(f"ERROR: Metabase bootstrap failed: {error}. Run it again after fixing the cause; completed steps are kept.", file=sys.stderr)
        return 1
    finally:
        if api.session:
            api.status("DELETE", "/api/session")
    for name in connections["unmanaged"]:
        print(f"WARNING: connection {name!r} matches no data product; left in place (its saved questions would be lost).")
    unchanged = setup == "already-set-up" and ldap == "unchanged" and key == "unchanged" and not connections["created"] \
        and not connections["updated"] and not closed and not removed and openmetadata in ("not enabled", "key unchanged")
    if unchanged:
        print(f"Metabase bootstrap: unchanged ({len(ids)} connections).")
    else:
        print(f"Metabase bootstrap: setup {setup}; LDAP {ldap}; API key {key}; connections created {connections['created']}, "
              f"updated {connections['updated']}, unchanged {len(connections['unchanged'])}; All Users closed: {closed or 'unchanged'}; "
              f"removed: {removed or 'nothing'}; OpenMetadata ingestion: {openmetadata}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
