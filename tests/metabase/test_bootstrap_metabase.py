"""bootstrap-metabase.py against a fake Metabase API (BR-11, BR-2.1, BR-2.2)."""

import importlib.util
import stat
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("bootstrap_metabase", ROOT / "infra/metabase/bootstrap-metabase.py")
bootstrap = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = bootstrap  # dataclasses look the module up while it loads
SPEC.loader.exec_module(bootstrap)
sr = bootstrap.sr


class FakeMetabase:
    """Just enough of Metabase's API: setup, session, settings, groups, keys, databases, graphs."""

    def __init__(self):
        self.set_up = False
        self.settings = {}
        self.keys = {}  # id -> (name, key)
        self.databases = {}
        self.data_graph = {"revision": 1, "groups": {"1": {}, "2": {}}}
        self.collection_graph = {"revision": 1, "groups": {"1": {"root": "write"}, "2": {"root": "write"}}}
        self.writes = []
        self.session = None

    def request(self, method, path, body=None, *, operation, expected=(200,), api_key=None):
        if method != "GET":
            self.writes.append((method, path))
        if path == "/api/session/properties":
            return {"has-user-setup": self.set_up, "setup-token": "tok"}
        if path == "/api/setup":
            assert body["token"] == "tok" and body["prefs"]["allow_tracking"] is False
            self.set_up = True
            self.databases[1] = {"name": "Sample Database", "engine": "sqlite", "is_sample": True, "details": {}}
            self.collections = {2: {"id": 2, "name": "Examples", "is_sample": True, "archived": False}}
            return {"id": "s"}
        if path == "/api/session":
            assert body == {"username": bootstrap.ADMIN_EMAIL, "password": "admin-pw"}
            return {"id": "session-1"}
        if path == "/api/setting":  # a setting at its default reads as value null, with the default beside it
            defaults = {"ldap-attribute-email": "mail", "ldap-attribute-firstname": "givenName", "ldap-attribute-lastname": "sn",
                        "ldap-group-sync": False}
            return [{"key": key, "value": None if defaults.get(key, object()) == value else value, "default": defaults.get(key)}
                    for key, value in self.settings.items()]
        if path == "/api/ldap/settings":
            assert body["ldap-password"] == "bind-pw"
            self.settings = {key: value for key, value in body.items() if key != "ldap-password"}
            return None
        if path == "/api/permissions/group":
            return [{"id": 1, "name": "All Users"}, {"id": 2, "name": "Administrators"}]
        if path == "/api/api-key" and method == "GET":
            return [{"id": key_id, "name": name} for key_id, (name, _) in self.keys.items()]
        if path == "/api/api-key":
            assert body == {"name": "lakehouse-sync", "group_id": 2}
            self.keys[7] = (body["name"], "mb_key_1")
            return {"unmasked_key": "mb_key_1"}
        if path.endswith("/regenerate"):
            self.keys[7] = ("lakehouse-sync", "mb_key_2")
            return {"unmasked_key": "mb_key_2"}
        if path == "/api/database" and method == "GET":
            return {"data": [{"id": i, "name": d["name"], "engine": d["engine"], "is_sample": d.get("is_sample", False)}
                             for i, d in self.databases.items()]}
        if path == "/api/collection" and method == "GET":
            return [dict(c) for c in getattr(self, "collections", {}).values()]
        if path.startswith("/api/collection/") and path != "/api/collection/graph" and method == "PUT":
            self.collections[int(path.rsplit("/", 1)[1])].update(body)
            return None
        if path.startswith("/api/database/") and method == "DELETE":
            del self.databases[int(path.rsplit("/", 1)[1])]
            return None
        if path == "/api/database":
            new_id = len(self.databases) + 10
            self.databases[new_id] = {"name": body["name"], "engine": body["engine"], "details": {**body["details"], "password": bootstrap.MASKED}}
            # Metabase lets All Users query a new connection.
            self.data_graph["groups"]["1"][str(new_id)] = {"view-data": "unrestricted", "create-queries": "query-builder-and-native"}
            self.sent_passwords = getattr(self, "sent_passwords", []) + [body["details"]["password"]]
            return {"id": new_id}
        if path.startswith("/api/database/"):
            db_id = int(path.rsplit("/", 1)[1])
            if method == "GET":
                return {"id": db_id, **self.databases[db_id]}
            self.databases[db_id]["details"] = {**body["details"], "password": bootstrap.MASKED}
            self.sent_passwords = getattr(self, "sent_passwords", []) + [body["details"]["password"]]
            return {"id": db_id}
        if path == "/api/permissions/graph":
            if method == "GET":
                return self.data_graph
            assert body["revision"] == self.data_graph["revision"]
            for group, entries in body["groups"].items():  # Metabase leaves the default create-queries ("no") out
                self.data_graph["groups"].setdefault(group, {}).update(
                    {db: {k: v for k, v in e.items() if not (k == "create-queries" and v == "no")} for db, e in entries.items()})
            self.data_graph["revision"] += 1
            return self.data_graph
        if path == "/api/collection/graph":
            if method == "GET":
                return self.collection_graph
            for group, entries in body["groups"].items():  # Metabase leaves "none" out
                merged = {**self.collection_graph["groups"][group], **entries}
                self.collection_graph["groups"][group] = {c: level for c, level in merged.items() if level != "none"}
            self.collection_graph["revision"] += 1
            return self.collection_graph
        raise AssertionError((method, path))

    def status(self, method, path, *, api_key=None):
        if path == "/api/health":
            return 200
        if path == "/api/user/current":
            return 200 if any(key == api_key for _, key in self.keys.values()) else 401
        return 204


@pytest.fixture
def setup(monkeypatch, tmp_path):
    credentials = tmp_path / "credentials"
    credentials.mkdir()
    (credentials / "metabase-admin-password").write_text("admin-pw\n")
    (credentials / "ldap-metabase-password").write_text("bind-pw\n")
    for user in sr.BI_USERS:
        (credentials / user.password_file).write_text(f"pw-{user.name}\n")
    fake = FakeMetabase()
    real = bootstrap.MetabaseApi

    def make(_url):
        api = real("http://metabase.test")
        api.request = fake.request
        api.status = fake.status
        return api

    monkeypatch.setattr(bootstrap, "MetabaseApi", make)
    monkeypatch.setattr(bootstrap, "stage_api_key", lambda: None)
    return fake, ["--credentials-dir", str(credentials)], credentials


def test_first_run_sets_everything_up_and_second_run_is_unchanged(setup, capsys):
    fake, args, credentials = setup
    assert bootstrap.main(args) == 0
    out = capsys.readouterr().out
    assert "setup set-up; LDAP set; API key created" in out
    names = sorted(d["name"] for d in fake.databases.values())
    assert names == sorted(f"{u.product} ({u.environment})" for u in sr.BI_USERS)
    assert stat.S_IMODE((credentials / "metabase-api-key").stat().st_mode) == 0o600
    assert (credentials / "metabase-api-key").read_text() == "mb_key_1\n" and "mb_key_1" not in out
    assert fake.settings["ldap-group-sync"] is False and fake.settings["ldap-security"] == "ssl"
    # All Users: no queries on managed connections, no root collection.
    assert all(entry == {"view-data": "unrestricted"} for entry in fake.data_graph["groups"]["1"].values())  # "no" is left out
    assert set(fake.data_graph["groups"]["1"]) == {str(i) for i in fake.databases}
    assert "root" not in fake.collection_graph["groups"]["1"] and fake.collection_graph["groups"]["2"]["root"] == "write"
    # The sample database is deleted and its Examples collection archived.
    assert not any(d.get("is_sample") for d in fake.databases.values()) and fake.collections[2]["archived"] is True
    assert "removed: ['sample database', 'sample collection']" in out
    assert not any(f"pw-{u.name}" in out for u in sr.BI_USERS)

    fake.writes.clear()
    assert bootstrap.main(args) == 0
    assert "Metabase bootstrap: unchanged" in capsys.readouterr().out
    assert fake.writes == [("POST", "/api/session")]  # only the login


def test_connection_details_verify_tls_and_filter_the_schema():
    user = next(u for u in sr.BI_USERS if u.name == "srv-default-bi")
    details = bootstrap.connection_details(user, "pw")
    assert details == {
        "host": "starrocks-fe", "port": 9030, "catalog": "lakehouse", "dbname": "default_lh", "user": "srv-default-bi", "password": "pw",
        "additional-options": "useSSL=true&sslMode=verify-full&serverSslCert=/run/certs/starrocks-ca.crt",
        "schema-filters-type": "inclusion", "schema-filters-patterns": "default_lh",
    }


def test_drifted_connection_is_updated_without_resending_the_password_unless_rotating(setup, capsys):
    fake, args, _ = setup
    assert bootstrap.main(args) == 0
    capsys.readouterr()
    db_id = next(i for i, d in fake.databases.items() if d["name"] == "default (prod)")
    fake.databases[db_id]["details"]["schema-filters-type"] = "all"
    fake.sent_passwords = []
    assert bootstrap.main(args) == 0
    assert "updated ['default (prod)']" in capsys.readouterr().out and fake.sent_passwords == [bootstrap.MASKED]
    fake.sent_passwords = []
    assert bootstrap.main([*args, "--rotate-bi"]) == 0
    assert sorted(fake.sent_passwords) == sorted(f"pw-{u.name}" for u in sr.BI_USERS)


def test_rejected_api_key_is_regenerated(setup, capsys):
    fake, args, credentials = setup
    assert bootstrap.main(args) == 0
    (credentials / "metabase-api-key").write_text("stale\n")
    assert bootstrap.main(args) == 0
    assert "API key regenerated" in capsys.readouterr().out
    assert (credentials / "metabase-api-key").read_text() == "mb_key_2\n"


def test_connections_of_removed_products_are_reported_not_deleted(setup, capsys):
    fake, args, _ = setup
    fake.databases[99] = {"name": "gone (prod)", "engine": "starrocks", "details": {}}
    fake.databases[98] = {"name": "Sample Database", "engine": "h2", "details": {}}
    assert bootstrap.main(args) == 0
    out = capsys.readouterr().out
    assert "connection 'gone (prod)' matches no data product; left in place" in out and "Sample Database" not in out
    assert 99 in fake.databases and ("DELETE", "/api/database/99") not in fake.writes


def test_a_connection_with_another_engine_is_refused():
    connection = bootstrap.Connection("default (prod)", {"host": "x"})
    with pytest.raises(bootstrap.BootstrapError, match="another engine"):
        bootstrap.plan_connection({"engine": "postgres", "details": {}}, connection)


def test_missing_secret_fails_before_any_call(setup, capsys):
    fake, args, credentials = setup
    (credentials / "ldap-metabase-password").unlink()
    assert bootstrap.main(args) == 1
    assert "ldap-metabase-password" in capsys.readouterr().err and fake.writes == []


def test_http_errors_name_the_operation_not_the_body(monkeypatch):
    import urllib.error

    def refuse(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 400, "Bad", {}, None)

    monkeypatch.setattr(bootstrap.urllib.request, "urlopen", refuse)
    with pytest.raises(bootstrap.BootstrapError, match=r"Metabase refused create connection x \(HTTP 400\)"):
        bootstrap.MetabaseApi("http://m").request("POST", "/api/database", {"details": {"password": "secret"}}, operation="create connection x")


def test_a_refused_connection_create_is_retried_then_reported():
    connection = bootstrap.Connection("default (uat)", {"password": "pw"})

    class Flaky:
        def __init__(self, failures, status=400):
            self.failures, self.status, self.calls = failures, status, 0

        def request(self, method, path, body=None, *, operation, expected=(200,), api_key=None):
            self.calls += 1
            if self.calls <= self.failures:
                raise bootstrap.BootstrapError(f"Metabase refused {operation} (HTTP {self.status})", self.status)
            return {"id": 11}

    pauses = []
    api = Flaky(failures=2)
    assert bootstrap.create_connection(api, connection, {"password": "pw"}, pauses.append) == {"id": 11}
    assert api.calls == 3 and pauses == [bootstrap.CREATE_RETRY_SECONDS] * 2

    api = Flaky(failures=bootstrap.CREATE_ATTEMPTS)
    with pytest.raises(bootstrap.BootstrapError, match="create connection default \\(uat\\) \\(HTTP 400\\)"):
        bootstrap.create_connection(api, connection, {"password": "pw"}, pauses.append)
    assert api.calls == bootstrap.CREATE_ATTEMPTS

    api = Flaky(failures=1, status=403)  # only a failed connection test (400) is retried
    with pytest.raises(bootstrap.BootstrapError):
        bootstrap.create_connection(api, connection, {"password": "pw"}, pauses.append)
    assert api.calls == 1
