"""The LibreChat data agent and its MCP servers as OpenMetadata entities (pure; intent 20261221-openmetadata-ai-agents).

``librechat.yaml`` decides which MCP servers, agents (model specs) and models exist; the servers
list their own tools (OpenMetadata's MCP connector); the product files with a ``repo`` are the
agent's data products; the platform admins own everything (BR-A1, BR-A4). Nothing about runs,
conversations or the agent's instructions is ever copied (BR-A2): only the keys read here are used.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, Mapping, Sequence

MCP_SERVICE = "librechat_mcp"
SOURCE_MARKER = "infra/librechat/librechat.yaml"  # ``sourceCode`` of the applications this sync manages (BR-A6)
APPLICATION_TYPE = "DataAnalyst"
DEVELOPMENT_STAGE = "Production"
FRAMEWORK = {"name": "Custom", "language": "JavaScript"}  # framework.name is an enum without LibreChat (trial F-1)
# LibreChat endpoint -> (OpenMetadata LLM service, service type and model provider).
LLM_SERVICES = {"anthropic": ("anthropic", "Anthropic")}
LLM_SERVICES_BY_SERVICE = {service: provider for service, provider in LLM_SERVICES.values()}
TRANSPORTS = {"streamable-http": "StreamableHTTP", "sse": "SSE"}  # the connector has no stdio (BR-A7)
ANSWERS, TITLES = "answers", "titles"
PURPOSES = {ANSWERS: "Primary", TITLES: "CostOptimization"}  # no "titles" purpose in 2.1.1 (decision D-2)
# Fields of an application the sync keeps equal to the wanted state (BR-A5); description and tags are people's.
APPLICATION_FIELDS = ("displayName", "applicationType", "developmentStage", "primaryModel", "modelConfigurations",
                      "mcpServers", "dataSources", "framework", "sourceCode", "owners")
_REFERENCE_LISTS = ("mcpServers", "dataSources")


@dataclass(frozen=True)
class McpServerSpec:
    key: str
    name: str
    title: str
    transport: str
    url: str


@dataclass(frozen=True)
class ModelSpec:
    name: str
    service: str
    provider: str
    role: str


@dataclass(frozen=True)
class AgentSpec:
    name: str
    display_name: str
    description: str
    service: str
    primary_model: str
    title_model: str | None
    servers: tuple[str, ...]
    data_products: tuple[str, ...]


@dataclass(frozen=True)
class Desired:
    servers: tuple[McpServerSpec, ...]
    models: tuple[ModelSpec, ...]
    agents: tuple[AgentSpec, ...]
    owners: tuple[str, ...]
    problems: tuple[str, ...]


def server_name(key: str) -> str:
    """The MCP connector's entity name for a server key (its ``_sanitize_name``, without the random fallback)."""
    name = re.sub(r"_+", "_", re.sub(r"[^a-zA-Z0-9_-]", "_", key)).strip("_")
    return name[:256]


def _text(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def desired(config: Mapping, data_products: Iterable[str], admins: Iterable[str]) -> Desired:
    """The wanted catalog state from ``librechat.yaml``; problems are collected, never raised (BR-A7)."""
    problems: list[str] = []
    raw_servers = config.get("mcpServers") or {}
    if not isinstance(raw_servers, Mapping):
        problems.append("mcpServers is not a mapping")
        raw_servers = {}
    servers: dict[str, McpServerSpec] = {}
    names: dict[str, str] = {}
    for key in sorted(raw_servers, key=str):
        entry = raw_servers[key] if isinstance(raw_servers[key], Mapping) else {}
        name, transport, url = server_name(str(key)), TRANSPORTS.get(_text(entry.get("type"))), _text(entry.get("url"))
        if not name:
            problems.append(f"MCP server {key!r}: no usable name")
        elif name in names:
            problems.append(f"MCP servers {names[name]!r} and {key!r} have the same catalog name {name!r}")
        elif transport is None:
            problems.append(f"MCP server {key!r}: type {_text(entry.get('type')) or '(none)'!r} is not streamable-http or sse")
        elif not url.startswith(("http://", "https://")):
            problems.append(f"MCP server {key!r}: no http(s) url")
        else:
            names[name] = str(key)
            servers[str(key)] = McpServerSpec(str(key), name, _text(entry.get("title")) or str(key), transport, url)

    endpoints = config.get("endpoints") if isinstance(config.get("endpoints"), Mapping) else {}
    specs = ((config.get("modelSpecs") or {}).get("list") if isinstance(config.get("modelSpecs"), Mapping) else None) or []
    products = tuple(sorted(set(data_products)))
    agents: list[AgentSpec] = []
    roles: dict[tuple[str, str], str] = {}
    for spec in specs if isinstance(specs, list) else []:
        spec = spec if isinstance(spec, Mapping) else {}
        name, preset = _text(spec.get("name")), spec.get("preset") if isinstance(spec.get("preset"), Mapping) else {}
        endpoint, model = _text(preset.get("endpoint")), _text(preset.get("model"))
        if not name:
            problems.append("a model spec has no name")
            continue
        if endpoint not in LLM_SERVICES:
            problems.append(f"model spec {name!r}: endpoint {endpoint or '(none)'!r} has no LLM service in the catalog")
            continue
        if not model:
            problems.append(f"model spec {name!r}: no model")
            continue
        wanted = spec.get("mcpServers") if isinstance(spec.get("mcpServers"), list) else []
        unknown = sorted(str(s) for s in wanted if str(s) not in servers)
        if unknown:
            problems.append(f"model spec {name!r}: unknown MCP server(s) {', '.join(unknown)}")
            continue
        service = LLM_SERVICES[endpoint][0]
        settings = endpoints.get(endpoint) if isinstance(endpoints.get(endpoint), Mapping) else {}
        title = _text(settings.get("titleModel")) if settings.get("titleConvo") is True else ""
        roles[(service, model)] = ANSWERS
        if title:
            roles.setdefault((service, title), TITLES)
        agents.append(AgentSpec(name, _text(spec.get("label")) or name, _text(spec.get("description")), service, model,
                                title or None, tuple(sorted({servers[str(s)].name for s in wanted})), products))
    if len({a.name for a in agents}) != len(agents):
        problems.append("two model specs have the same name")
    models = tuple(sorted((ModelSpec(m, s, LLM_SERVICES_BY_SERVICE[s], r) for (s, m), r in roles.items()),
                          key=lambda m: (m.service, m.name)))
    return Desired(tuple(sorted(servers.values(), key=lambda s: s.name)), models,
                   tuple(sorted(agents, key=lambda a: a.name)), tuple(sorted(set(admins))), tuple(problems))



def mcp_connection(servers: Sequence[McpServerSpec]) -> dict:
    """The MCP service's connection, also the connector's: direct, no API key, everything fetched (BR-A2)."""
    return {"type": "Mcp", "discoveryMethod": "DirectConnection",
            "servers": [{"name": s.key, "transport": s.transport, "url": s.url} for s in servers],
            "fetchTools": True, "fetchResources": True, "fetchPrompts": True}


def server_description(server: McpServerSpec) -> str:
    return (f"{server.title}. MCP server of the LibreChat data agent; its tools, resources and prompts are listed by the "
            f"server itself. Defined in `{SOURCE_MARKER}`; calls to it are not cataloged.")


def model_description(model: ModelSpec, agents: Sequence[AgentSpec]) -> str:
    users = ", ".join(a.display_name for a in agents if model.name in (a.primary_model, a.title_model)) or "no agent"
    what = "Answers the questions" if model.role == ANSWERS else "Writes the conversation titles"
    return f"{what} of the LibreChat data agent ({users}). Used through LibreChat's {model.provider} endpoint; prompts and answers are not cataloged."


def application_description(agent: AgentSpec) -> str:
    lead = agent.description.rstrip(".") + ". " if agent.description else ""
    return (f"{lead}A LibreChat model spec defined in `{SOURCE_MARKER}`. People's questions, the SQL it runs and the "
            "results are not cataloged.")


def server_defaults(key: str, server_info: Mapping | None) -> frozenset[str]:
    """Descriptions the connector writes, which the sync may replace (BR-A5)."""
    info = server_info or {}
    texts = {"", f"MCP server: {key}", f"{info.get('serverName') or ''} {info.get('serverVersion') or ''}".strip()}
    return frozenset(texts)


def is_default(description: str | None, defaults: Iterable[str]) -> bool:
    text = (description or "").strip()
    return text in defaults or text.startswith(tuple(f"{d} (Connection error:" for d in defaults if d.startswith("MCP server: ")))


def description_patch(current: str | None, wanted: str, defaults: Iterable[str] = ("",)) -> list[dict]:
    """Write the sync's description only over an empty or default one; people's text stays (BR-A5)."""
    defaults = frozenset(defaults) | {""}
    if (current or "").strip() == wanted or not is_default(current, defaults):
        return []
    return [{"op": "add", "path": "/description", "value": wanted}]


def reference(entity: Mapping, kind: str) -> dict:
    return {"id": entity["id"], "type": kind}


def application_wanted(agent: AgentSpec, ids: Mapping[tuple[str, str], str], owner_ids: Sequence[str]) -> tuple[dict, list[str]]:
    """The managed fields of an application, as entity references; returns notes for missing references.

    ``ids`` maps (kind, FQN or name) to entity ids: ``("llmModel", "anthropic.<model>")``,
    ``("mcpServer", "librechat_mcp.<name>")``, ``("dataProduct", "<product>")``.
    """
    notes: list[str] = []

    def ref(kind: str, name: str) -> dict | None:
        entity_id = ids.get((kind, name))
        if entity_id is None:
            notes.append(f"{agent.name}: {kind} {name} not in the catalog yet")
            return None
        # Complete references: 2.1.1 stores a PATCHed reference as sent, so id-only ones show no name.
        return {"id": entity_id, "type": kind, "name": name.rsplit(".", 1)[-1], "fullyQualifiedName": name}

    primary = ref("llmModel", f"{agent.service}.{agent.primary_model}")
    configurations = [{"model": primary, "purpose": PURPOSES[ANSWERS]}] if primary else []
    if agent.title_model and agent.title_model != agent.primary_model:
        title = ref("llmModel", f"{agent.service}.{agent.title_model}")
        if title:
            configurations.append({"model": title, "purpose": PURPOSES[TITLES]})
    servers = [r for r in (ref("mcpServer", f"{MCP_SERVICE}.{s}") for s in agent.servers) if r]
    products = [r for r in (ref("dataProduct", p) for p in agent.data_products) if r]
    wanted = {"displayName": agent.display_name, "applicationType": APPLICATION_TYPE, "developmentStage": DEVELOPMENT_STAGE,
              "primaryModel": primary, "modelConfigurations": configurations, "mcpServers": servers, "dataSources": products,
              "framework": dict(FRAMEWORK), "sourceCode": SOURCE_MARKER,
              "owners": [{"id": i, "type": "user"} for i in sorted(owner_ids)]}
    return wanted, notes


def _ref(value: object) -> tuple[str, str]:
    value = value if isinstance(value, Mapping) else {}
    return str(value.get("id")), str(value.get("fullyQualifiedName"))


def _normal(field: str, value: object) -> object:
    """A comparable form. References by id and FQN: 2.1.1 keeps them as PATCHed, so a reference
    stored without its name (Build and Test) is written again, complete. Owners by id only: the
    server resolves them."""
    if field == "owners":
        return tuple(sorted(str(r.get("id")) for r in value or [] if isinstance(r, Mapping)))
    if field in _REFERENCE_LISTS:
        return tuple(sorted(_ref(r) for r in value or [] if isinstance(r, Mapping)))
    if field == "primaryModel":
        return _ref(value) if isinstance(value, Mapping) else None
    if field == "modelConfigurations":
        return tuple(sorted((*_ref(c.get("model")), str(c.get("purpose"))) for c in value or [] if isinstance(c, Mapping)))
    if field == "framework":
        return tuple(sorted((k, str(v)) for k, v in (value or {}).items() if k in ("name", "language")))
    return value if value not in ("", []) else None


def application_patch(current: Mapping, wanted: Mapping) -> list[dict]:
    """JSON-patch operations making the managed fields equal to ``wanted``; empty when they already are."""
    return [{"op": "add", "path": f"/{field}", "value": wanted[field]} for field in APPLICATION_FIELDS
            if field in wanted and wanted[field] is not None and _normal(field, current.get(field)) != _normal(field, wanted[field])]


def owners_patch(current: Sequence[Mapping] | None, owner_ids: Sequence[str]) -> list[dict]:
    """The platform admins as owners (BR-A4); none known leaves the owners as they are."""
    if not owner_ids or _normal("owners", current) == tuple(sorted(owner_ids)):
        return []
    return [{"op": "add", "path": "/owners", "value": [{"id": i, "type": "user"} for i in sorted(owner_ids)]}]


def to_delete(existing: Iterable[str], wanted: Iterable[str]) -> list[str]:
    """Managed names no longer wanted, to soft-delete (BR-A6)."""
    return sorted(set(existing) - set(wanted))
