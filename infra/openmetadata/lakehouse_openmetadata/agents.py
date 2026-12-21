"""Task ``agents``: the LibreChat data agent, its MCP servers and models in OpenMetadata (intent 20261221-openmetadata-ai-agents).

Flow (business-logic-model): wanted state from ``librechat.yaml`` -> probe the MCP servers (none
answers: skip; some: fail, nothing written) -> MCP service, then OpenMetadata's MCP connector ->
LLM service and models -> applications -> soft-deletes -> report (names and counts only).
"""

from __future__ import annotations

import json
import logging
import os
import socket
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable, Mapping

from . import agents_model as am
from .om_client import OpenMetadata, OpenMetadataError

LOGGER = logging.getLogger(__name__)
LIBRECHAT_CONFIG = Path(os.environ.get("LAKEHOUSE_LIBRECHAT_CONFIG", "/opt/lakehouse/librechat/librechat.yaml"))
PROTECTED_USERS = frozenset({"admin", "ingestion-bot", "lakehouse-sync-bot"})  # as the access sync (BR-A4)
PROBE_TIMEOUT = 5.0
_INITIALIZE = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                          "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                                     "clientInfo": {"name": "lakehouse-openmetadata-probe", "version": "1"}}}).encode()
APPLICATION_READ = ",".join(f for f in am.APPLICATION_FIELDS if f not in ("displayName", "applicationType",
                                                                       "developmentStage", "sourceCode"))


class Skipped(Exception):
    """LibreChat isn't running: no MCP server answers (BR-A7)."""


def load_config(path: Path = LIBRECHAT_CONFIG) -> dict:
    import yaml

    try:
        config = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as error:  # the file name and error kind only (BR-A7)
        raise RuntimeError(f"{path.name} could not be read ({type(error).__name__})") from None
    if not isinstance(config, dict):
        raise RuntimeError(f"{path.name} is not a mapping")
    return config


def probe(url: str, timeout: float = PROBE_TIMEOUT) -> bool:
    """True when the server answers HTTP at all, even an error status; false on no name, refusal or timeout (T-5)."""
    request = urllib.request.Request(url, _INITIALIZE, {"Content-Type": "application/json",
                                                        "Accept": "application/json, text/event-stream"})
    try:
        with urllib.request.urlopen(request, timeout=timeout):  # noqa: S310 - the config's http(s) URLs only
            return True
    except urllib.error.HTTPError:
        return True
    except (urllib.error.URLError, socket.timeout, OSError):
        return False


class AgentsSync:
    def __init__(self, om: OpenMetadata, config: Mapping, data_products: list[str],
                 run_connector: Callable[[dict], None], probe: Callable[[str], bool] = probe) -> None:
        self.om, self.config, self.data_products = om, config, data_products
        self.run_connector, self.probe = run_connector, probe
        self.report: dict = {"skipped": False, "servers": 0, "tools": 0, "models": 0, "agents": 0,
                             "changed": [], "deleted": [], "notes": [], "failed": []}

    # -- helpers ---------------------------------------------------------------------------
    def _fail(self, name: str, error: Exception | str) -> None:
        reason = f"HTTP {error.status}" if isinstance(error, OpenMetadataError) else str(error)
        self.report["failed"].append(f"{name}: {reason}")

    def _patch(self, name: str, path: str, operations: list[dict]) -> None:
        if operations:
            self.om.patch(path, operations)
            if name not in self.report["changed"]:
                self.report["changed"].append(name)

    def _ensure(self, name: str, collection: str, fqn: str, body: dict, fields: str = "owners") -> dict:
        """The entity, created when missing and restored when soft-deleted."""
        entity = self.om.get_or_none(f"{collection}/name/{fqn}", fields=fields, include="all")
        if entity is not None and entity.get("deleted"):
            self.om.put(f"{collection}/restore", {"id": entity["id"]})
            self.report["changed"].append(name)
            entity = self.om.get(f"{collection}/name/{fqn}", fields=fields)
        if entity is None:
            self.om.put(collection, body)
            self.report["changed"].append(name)
            entity = self.om.get(f"{collection}/name/{fqn}", fields=fields)
        return entity

    def _admins(self) -> dict[str, str]:
        return {u["name"]: u["id"] for u in self.om.list_all("/v1/users", isAdmin="true")
                if u.get("isAdmin") and not u.get("isBot") and u["name"] not in PROTECTED_USERS}

    # -- the run ---------------------------------------------------------------------------
    def run(self) -> dict:
        admins = self._admins()
        desired = am.desired(self.config, self.data_products, admins)
        if desired.problems:
            self.report["failed"].extend(desired.problems)
            return self.report
        if not admins:
            self.report["notes"].append("no platform admins in OpenMetadata yet; owners left as they are")
        owner_ids = [admins[n] for n in desired.owners]

        answering = {s.key: self.probe(s.url) for s in desired.servers}
        if desired.servers and not any(answering.values()):
            self.report["skipped"] = True
            raise Skipped("LibreChat isn't running (no MCP server answers); the agent catalog is left as it is")
        down = sorted(k for k, up in answering.items() if not up)
        if down:
            self.report["failed"].extend(f"MCP server {k}: not reachable" for k in down)
            return self.report

        server_ids = self._servers(desired, owner_ids)
        model_ids = self._models(desired, owner_ids)
        self._applications(desired, owner_ids, server_ids | model_ids)
        self._deletes(desired)
        return self.report

    def _servers(self, desired: am.Desired, owner_ids: list[str]) -> dict:
        ids: dict = {}
        connection = am.mcp_connection(desired.servers)
        try:
            # Written each run, not compared: the connection's URLs read back masked (trial T-1).
            # The connector doesn't create its service, so this comes first.
            existing = self.om.get_or_none(f"/v1/services/mcpServices/name/{am.MCP_SERVICE}", include="all")
            if existing is not None and existing.get("deleted"):
                self.om.put("/v1/services/mcpServices/restore", {"id": existing["id"]})
            self.om.put("/v1/services/mcpServices", {"name": am.MCP_SERVICE, "serviceType": "Mcp", "connection": {"config": connection}})
            service = self.om.get(f"/v1/services/mcpServices/name/{am.MCP_SERVICE}", fields="owners")
            if existing is None or existing.get("deleted") or existing.get("version") != service.get("version"):
                self.report["changed"].append(am.MCP_SERVICE)
            self._patch(am.MCP_SERVICE, f"/v1/services/mcpServices/{service['id']}", am.owners_patch(service.get("owners"), owner_ids))
            self.run_connector(connection)
        except Exception as error:  # noqa: BLE001 - reported per entity, the task fails at the end
            self._fail(am.MCP_SERVICE, error if isinstance(error, OpenMetadataError) else f"MCP connector: {error}")
            return ids
        current = {s["name"]: s for s in self.om.list_all("/v1/mcpServers", service=am.MCP_SERVICE,
                                                         fields="owners,tools,capabilities")}
        for spec in desired.servers:
            fqn, server = f"{am.MCP_SERVICE}.{spec.name}", current.get(spec.name)
            if server is None:
                self._fail(fqn, "not written by the MCP connector")
                continue
            ids[("mcpServer", fqn)] = server["id"]
            self.report["servers"] += 1
            self.report["tools"] += len(server.get("tools") or [])
            if "(Connection error:" in (server.get("description") or ""):
                self._fail(fqn, "the MCP connector could not connect")
            elif (server.get("capabilities") or {}).get("toolsSupported") and not server.get("tools"):
                self._fail(fqn, "no tools listed")
            try:
                path = f"/v1/mcpServers/{server['id']}"
                self._patch(fqn, path, am.owners_patch(server.get("owners"), owner_ids)
                            + am.description_patch(server.get("description"), am.server_description(spec),
                                                   am.server_defaults(spec.key, server.get("serverInfo"))))
            except OpenMetadataError as error:
                self._fail(fqn, error)
        return ids

    def _models(self, desired: am.Desired, owner_ids: list[str]) -> dict:
        ids: dict = {}
        for service_name in sorted({m.service for m in desired.models}):
            provider = am.LLM_SERVICES_BY_SERVICE[service_name]
            try:
                service = self._ensure(service_name, "/v1/services/llmServices", service_name,
                                       {"name": service_name, "serviceType": provider, "connection": {"config": {"type": provider}}})
                self._patch(service_name, f"/v1/services/llmServices/{service['id']}", am.owners_patch(service.get("owners"), owner_ids))
            except OpenMetadataError as error:
                self._fail(service_name, error)
                continue
            for model in (m for m in desired.models if m.service == service_name):
                fqn = f"{service_name}.{model.name}"
                try:
                    entity = self._ensure(fqn, "/v1/llmModels", fqn, {"name": model.name, "service": service_name,
                                                                      "modelProvider": provider, "providerModelId": model.name,
                                                                      "baseModel": model.name})
                    ids[("llmModel", fqn)] = entity["id"]
                    self.report["models"] += 1
                    self._patch(fqn, f"/v1/llmModels/{entity['id']}", am.owners_patch(entity.get("owners"), owner_ids)
                                + am.description_patch(entity.get("description"), am.model_description(model, desired.agents)))
                except OpenMetadataError as error:
                    self._fail(fqn, error)
        return ids

    def _applications(self, desired: am.Desired, owner_ids: list[str], ids: dict) -> None:
        for product in sorted({p for a in desired.agents for p in a.data_products}):
            entity = self.om.get_or_none(f"/v1/dataProducts/name/{product}")
            if entity is not None:
                ids[("dataProduct", product)] = entity["id"]
        for agent in desired.agents:
            try:
                current = self.om.get_or_none(f"/v1/aiApplications/name/{agent.name}", fields=APPLICATION_READ, include="all")
                if current is not None and current.get("sourceCode") != am.SOURCE_MARKER:
                    self.report["notes"].append(f"{agent.name}: an application made by hand has this name; left alone")
                    continue
                current = self._ensure(agent.name, "/v1/aiApplications", agent.name,
                                       {"name": agent.name, "displayName": agent.display_name, "applicationType": am.APPLICATION_TYPE,
                                        "sourceCode": am.SOURCE_MARKER, "description": am.application_description(agent)},
                                       fields=APPLICATION_READ)
                wanted, notes = am.application_wanted(agent, ids, owner_ids)
                self.report["notes"].extend(notes)
                if not owner_ids:
                    wanted.pop("owners")
                self._patch(agent.name, f"/v1/aiApplications/{current['id']}", am.application_patch(current, wanted)
                            + am.description_patch(current.get("description"), am.application_description(agent)))
                self.report["agents"] += 1
            except OpenMetadataError as error:
                self._fail(agent.name, error)

    def _deletes(self, desired: am.Desired) -> None:
        """Soft-delete what left librechat.yaml (BR-A6); only the sync's own entities are listed."""
        try:
            managed = self._unwanted(desired)
        except OpenMetadataError as error:
            self._fail("soft-deletes", error)
            return
        for collection, name, entity_id in managed:
            try:
                self.om.delete(f"{collection}/{entity_id}")
                self.report["deleted"].append(name)
            except OpenMetadataError as error:
                self._fail(name, error)

    def _unwanted(self, desired: am.Desired) -> list[tuple[str, str, str]]:
        managed: list[tuple[str, str, str]] = []  # (collection, name, id)
        if self.om.get_or_none(f"/v1/services/mcpServices/name/{am.MCP_SERVICE}") is not None:
            servers = {s["name"]: s["id"] for s in self.om.list_all("/v1/mcpServers", service=am.MCP_SERVICE)}
            managed += [("/v1/mcpServers", f"{am.MCP_SERVICE}.{n}", servers[n])
                        for n in am.to_delete(servers, {s.name for s in desired.servers})]
        for service_name in sorted(am.LLM_SERVICES_BY_SERVICE):
            if self.om.get_or_none(f"/v1/services/llmServices/name/{service_name}") is None:
                continue
            models = {m["name"]: m["id"] for m in self.om.list_all("/v1/llmModels", service=service_name)}
            managed += [("/v1/llmModels", f"{service_name}.{n}", models[n])
                        for n in am.to_delete(models, {m.name for m in desired.models if m.service == service_name})]
        apps = {a["name"]: a["id"] for a in self.om.list_all("/v1/aiApplications", fields="sourceCode")
                if a.get("sourceCode") == am.SOURCE_MARKER}
        managed += [("/v1/aiApplications", n, apps[n]) for n in am.to_delete(apps, {a.name for a in desired.agents})]
        return managed
