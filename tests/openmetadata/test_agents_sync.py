"""Task ``agents`` against a fake OpenMetadata and a fake MCP connector (BR-A1 to BR-A7)."""

from __future__ import annotations

import copy
import itertools
import json

import pytest
import yaml

from om_strategies import ROOT

from lakehouse_openmetadata import agents, agents_model as am
from lakehouse_openmetadata.om_client import OpenMetadataError

LIBRECHAT = yaml.safe_load((ROOT / "infra/librechat/librechat.yaml").read_text())
PRODUCTS = ["audit", "default"]
TOOLS = {"semantic-models": ["list_models", "describe_model"],
         "starrocks": ["read_query", "table_overview", "db_summary", "set_session_db", "oauth2_login", "oauth2_logout"]}
COLLECTIONS = {"/v1/services/mcpServices": "mcpService", "/v1/services/llmServices": "llmService", "/v1/mcpServers": "mcpServer",
               "/v1/llmModels": "llmModel", "/v1/aiApplications": "aiApplication", "/v1/dataProducts": "dataProduct", "/v1/users": "user"}


class FakeOM:
    """Entities keyed by (collection, FQN); versions move only when a write changes something."""

    def __init__(self) -> None:
        self.ids = itertools.count(1)
        self.entities: dict[tuple[str, str], dict] = {}
        self.writes: list[tuple[str, str]] = []
        for name, admin in (("admin", True), ("platform-admin", True), ("ingestion-bot", True), ("alice", False)):
            self._new("/v1/users", name, {"isAdmin": admin, "isBot": name.endswith("bot")})
        for product in PRODUCTS:
            self._new("/v1/dataProducts", product, {})

    def _new(self, collection: str, fqn: str, fields: dict) -> dict:
        entity = {"id": f"{COLLECTIONS[collection]}-{next(self.ids)}", "name": fqn.rsplit(".", 1)[-1] if collection in (
            "/v1/mcpServers", "/v1/llmModels") else fqn, "fullyQualifiedName": fqn, "version": 0.1, "deleted": False, **fields}
        self.entities[(collection, fqn)] = entity
        return entity

    def _by_id(self, path: str) -> tuple[str, dict]:
        collection, _, entity_id = path.rpartition("/")
        entity = next(e for (c, _), e in self.entities.items() if c == collection and e["id"] == entity_id)
        return collection, entity

    def _find(self, path: str) -> dict | None:
        collection, _, fqn = path.partition("/name/")
        return self.entities.get((collection, fqn))

    def _changed(self, entity: dict, before: dict) -> None:
        if {k: v for k, v in entity.items() if k != "version"} != {k: v for k, v in before.items() if k != "version"}:
            entity["version"] = round(entity["version"] + 0.1, 1)

    # client API
    def get_or_none(self, path, **query):
        entity = self._find(path)
        if entity is None or (entity["deleted"] and query.get("include") != "all"):
            return None
        return copy.deepcopy(entity)

    def get(self, path, **query):
        entity = self.get_or_none(path, **query)
        if entity is None:
            raise OpenMetadataError("GET", path, 404)
        return entity

    def list_all(self, path, **query):
        out = [copy.deepcopy(e) for (c, _), e in self.entities.items() if c == path and not e["deleted"]]
        if "service" in query:
            out = [e for e in out if e.get("service", {}).get("name") == query["service"]]
        if query.get("isAdmin") == "true":
            out = [e for e in out if e.get("isAdmin")]
        return out

    def put(self, path, body):
        if path.endswith("/restore"):
            _, entity = self._by_id(path.removesuffix("/restore") + "/" + body["id"])
            entity["deleted"] = False
            self.writes.append(("restore", entity["fullyQualifiedName"]))
            return copy.deepcopy(entity)
        fqn = f"{body['service']}.{body['name']}" if "service" in body else body["name"]
        entity = self.entities.get((path, fqn))
        extra = dict(body)
        if "service" in body:
            extra["service"] = {"name": body["service"], "type": "llmService"}
        if entity is None:
            entity = self._new(path, fqn, extra)
        else:
            before = copy.deepcopy(entity)
            for key, value in extra.items():
                if key == "description" and entity.get("description"):
                    continue  # PUT keeps a non-empty description
                entity[key] = value
            self._changed(entity, before)
        self.writes.append(("put", fqn))
        return copy.deepcopy(entity)

    def patch(self, path, operations):
        _, entity = self._by_id(path)
        before = copy.deepcopy(entity)
        for op in operations:
            assert op["op"] == "add"
            entity[op["path"].strip("/")] = copy.deepcopy(op["value"])
        self._changed(entity, before)
        self.writes.append(("patch", entity["fullyQualifiedName"]))

    def delete(self, path, **query):
        assert "hardDelete" not in query  # soft only (BR-A6)
        _, entity = self._by_id(path)
        entity["deleted"] = True
        self.writes.append(("delete", entity["fullyQualifiedName"]))


def connector(om: FakeOM, error: str | None = None):
    """The MCP connector's effect (trial T-1): it needs its service and keeps descriptions and owners."""

    def run(connection):
        service = om.get_or_none(f"/v1/services/mcpServices/name/{am.MCP_SERVICE}")
        if service is None:
            raise RuntimeError("Entity not found: mcpService")
        for server in connection["servers"]:
            name = am.server_name(server["name"])
            key = ("/v1/mcpServers", f"{am.MCP_SERVICE}.{name}")
            info = {"serverName": f"srv-{name}", "serverVersion": "1.0"}
            tools = [] if error else [{"name": t} for t in TOOLS.get(server["name"], ["x"])]
            fields = {"service": {"name": am.MCP_SERVICE, "type": "mcpService"}, "serverInfo": info, "tools": tools,
                      "capabilities": {"toolsSupported": True}, "usedByApplications": []}
            entity = om.entities.get(key)
            if entity is None:
                entity = om._new(*key, fields)
                entity["description"] = f"srv-{name} 1.0"
            else:
                before = copy.deepcopy(entity)
                entity.update(fields)
                entity["deleted"] = False
                om._changed(entity, before)
            if error and not entity.get("description", "").startswith("A person"):
                entity["description"] = f"MCP server: {server['name']} (Connection error: {error})"
    return run


def sync(om, config=LIBRECHAT, up=lambda url: True, error=None, products=PRODUCTS):
    return agents.AgentsSync(om, config, products, connector(om, error), up)


def test_first_run_catalogs_everything():
    om = FakeOM()
    report = sync(om).run()
    assert report["failed"] == [] and report["notes"] == []
    assert (report["servers"], report["tools"], report["models"], report["agents"]) == (2, 8, 2, 1)
    admin = om.entities[("/v1/users", "platform-admin")]["id"]
    for key in (("/v1/services/mcpServices", "librechat_mcp"), ("/v1/services/llmServices", "anthropic"),
                ("/v1/mcpServers", "librechat_mcp.starrocks"), ("/v1/llmModels", "anthropic.claude-haiku-5-5"),
                ("/v1/aiApplications", "lakehouse-data-agent")):
        assert [o["id"] for o in om.entities[key]["owners"]] == [admin], key  # D-1; not admin or bots
    app = om.entities[("/v1/aiApplications", "lakehouse-data-agent")]
    ids = {k[1]: e["id"] for k, e in om.entities.items()}
    assert app["primaryModel"]["id"] == ids["anthropic.claude-sonnet-5-5"]
    assert sorted((c["model"]["id"], c["purpose"]) for c in app["modelConfigurations"]) == sorted(
        [(ids["anthropic.claude-sonnet-5-5"], "Primary"), (ids["anthropic.claude-haiku-5-5"], "CostOptimization")])
    assert sorted(r["id"] for r in app["mcpServers"]) == sorted([ids["librechat_mcp.semantic-models"], ids["librechat_mcp.starrocks"]])
    assert sorted(r["id"] for r in app["dataSources"]) == sorted([ids["audit"], ids["default"]])
    assert app["sourceCode"] == am.SOURCE_MARKER and app["displayName"] == "Lakehouse Data Agent"
    server = om.entities[("/v1/mcpServers", "librechat_mcp.semantic-models")]
    assert server["description"].startswith("Lakehouse semantic models. MCP server")  # replaced the connector's default
    service = om.entities[("/v1/services/mcpServices", "librechat_mcp")]
    assert "apiKey" not in json.dumps(service) and service["connection"]["config"]["discoveryMethod"] == "DirectConnection"


def test_second_run_writes_nothing():
    om = FakeOM()
    sync(om).run()
    versions = {k: e["version"] for k, e in om.entities.items()}
    om.writes.clear()
    report = sync(om).run()
    assert report["changed"] == [] and report["deleted"] == [] and report["failed"] == []
    assert {k: e["version"] for k, e in om.entities.items()} == versions
    assert [w for w in om.writes if w[0] != "put" or w[1] != am.MCP_SERVICE] == []  # only the service's own PUT


def test_skip_when_librechat_is_down():
    om = FakeOM()
    with pytest.raises(agents.Skipped):
        sync(om, up=lambda url: False).run()
    assert om.writes == []


def test_one_server_down_fails_and_writes_nothing():
    om = FakeOM()
    report = sync(om, up=lambda url: "starrocks" not in url).run()
    assert report["failed"] == ["MCP server starrocks: not reachable"] and om.writes == []


def test_config_problem_fails_and_writes_nothing():
    om = FakeOM()
    config = copy.deepcopy(LIBRECHAT)
    config["modelSpecs"]["list"][0]["mcpServers"].append("ghost")
    report = sync(om, config=config).run()
    assert report["failed"] == ["model spec 'lakehouse-data-agent': unknown MCP server(s) ghost"] and om.writes == []


def test_connection_error_fails_the_task():
    om = FakeOM()
    report = sync(om, error="refused").run()
    assert "librechat_mcp.starrocks: the MCP connector could not connect" in report["failed"]


def test_connector_failure_is_reported():
    om = FakeOM()

    def broken(connection):
        raise RuntimeError("FAILED: 1 record(s) failed, first starrocks")
    report = agents.AgentsSync(om, LIBRECHAT, PRODUCTS, broken, lambda url: True).run()
    assert report["failed"][0].startswith("librechat_mcp: MCP connector: FAILED")


def test_removals_are_soft_deleted_and_come_back():
    om = FakeOM()
    sync(om).run()
    smaller = copy.deepcopy(LIBRECHAT)
    del smaller["mcpServers"]["starrocks"]
    smaller["modelSpecs"]["list"][0]["mcpServers"] = ["semantic-models"]
    smaller["endpoints"]["anthropic"]["titleConvo"] = False
    report = sync(om, config=smaller).run()
    assert sorted(report["deleted"]) == ["anthropic.claude-haiku-5-5", "librechat_mcp.starrocks"]
    app = om.entities[("/v1/aiApplications", "lakehouse-data-agent")]
    assert len(app["mcpServers"]) == 1 and [c["purpose"] for c in app["modelConfigurations"]] == ["Primary"]
    gone = copy.deepcopy(smaller)
    gone["modelSpecs"]["list"] = []
    assert sync(om, config=gone).run()["deleted"] == ["anthropic.claude-sonnet-5-5", "lakehouse-data-agent"]
    report = sync(om).run()  # everything back: restored, not duplicated
    assert report["failed"] == [] and report["agents"] == 1
    assert ("restore", "lakehouse-data-agent") in om.writes and ("restore", "anthropic.claude-haiku-5-5") in om.writes


def test_people_descriptions_and_hand_made_applications_stay():
    om = FakeOM()
    sync(om).run()
    for key in (("/v1/aiApplications", "lakehouse-data-agent"), ("/v1/mcpServers", "librechat_mcp.starrocks")):
        om.entities[key]["description"] = "A person wrote this."
    sync(om).run()
    assert om.entities[("/v1/aiApplications", "lakehouse-data-agent")]["description"] == "A person wrote this."
    assert om.entities[("/v1/mcpServers", "librechat_mcp.starrocks")]["description"] == "A person wrote this."
    other = FakeOM()
    other._new("/v1/aiApplications", "lakehouse-data-agent", {"sourceCode": "hand made"})
    report = sync(other).run()
    assert report["notes"] == ["lakehouse-data-agent: an application made by hand has this name; left alone"]
    assert other.entities[("/v1/aiApplications", "lakehouse-data-agent")]["sourceCode"] == "hand made"


def test_missing_data_product_is_a_note():
    om = FakeOM()
    report = sync(om, products=["audit", "default", "sales"]).run()
    assert report["failed"] == [] and report["notes"] == ["lakehouse-data-agent: dataProduct sales not in the catalog yet"]


def test_report_holds_no_secrets_or_instructions():
    om = FakeOM()
    report = json.dumps(sync(om, error="refused").run())
    spec = LIBRECHAT["modelSpecs"]["list"][0]
    assert spec["preset"]["promptPrefix"].splitlines()[0] not in report
    assert "http://" not in report and "LIBRECHAT_USER_USERNAME" not in report


def test_probe_reachability(monkeypatch):
    import urllib.error

    def fake(kind):
        def urlopen(request, timeout):
            if kind == "http-error":
                raise urllib.error.HTTPError(request.full_url, 406, "x", {}, None)
            if kind == "down":
                raise urllib.error.URLError(OSError("Temporary failure in name resolution"))

            class Answer:
                def __enter__(self):
                    return self

                def __exit__(self, *exc):
                    return False
            return Answer()
        return urlopen
    for kind, expected in (("ok", True), ("http-error", True), ("down", False)):
        monkeypatch.setattr(agents.urllib.request, "urlopen", fake(kind))
        assert agents.probe("http://starrocks-mcp:8000/mcp") is expected


def test_status_line():
    import importlib.util

    spec = importlib.util.spec_from_file_location("openmetadata_status_for_agents", ROOT / "scripts/operations/openmetadata-status.py")
    status = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(status)
    assert "not written yet" in status.agent_catalog_line([], [], [])
    om = FakeOM()
    sync(om).run()
    line = status.agent_catalog_line(om.list_all("/v1/mcpServers", service=am.MCP_SERVICE), om.list_all("/v1/aiApplications"),
                                     om.list_all("/v1/llmModels", service="anthropic"))
    assert line == "  Agent catalog: Lakehouse Data Agent; 2 MCP server(s) with 8 tool(s); 2 model(s)"
