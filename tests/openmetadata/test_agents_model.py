"""Agents model (BR-A1 to BR-A7; PBT-02, -03, -07, -08): the LibreChat data agent as OpenMetadata entities."""

from __future__ import annotations

import copy
import json
import random
import re

import yaml
from hypothesis import given, settings, strategies as st

from om_strategies import ROOT

from lakehouse_openmetadata import agents_model as am

LIBRECHAT = yaml.safe_load((ROOT / "infra/librechat/librechat.yaml").read_text())
PRODUCTS = ["audit", "default"]


def _connector_sanitize(name: str) -> str:
    """The MCP connector's own rule (metadata.ingestion.source.mcp.metadata._sanitize_name, 2.1.1)."""
    sanitized = re.sub(r"[^a-zA-Z0-9_-]", "_", name)
    sanitized = re.sub(r"_+", "_", sanitized).strip("_")
    return sanitized[:256] if len(sanitized) > 256 else sanitized


# --- generators (PBT-07) ---
keys = st.from_regex(r"[a-z][a-z0-9 ._-]{0,20}", fullmatch=True).filter(lambda k: _connector_sanitize(k))
texts = st.text(st.characters(codec="utf-8", exclude_categories=("Cs",)), max_size=60)
models = st.sampled_from(["claude-sonnet-5-5", "claude-haiku-5-5", "claude-opus-5-5", "claude-fable-5-2"])


@st.composite
def librechat_configs(draw):
    server_keys = draw(st.lists(keys, min_size=1, max_size=4, unique_by=_connector_sanitize))
    servers = {k: {"title": draw(texts), "type": draw(st.sampled_from(["streamable-http", "sse"])),
                   "url": f"http://{_connector_sanitize(k)}:8000/mcp"} for k in server_keys}
    specs = []
    for name in draw(st.lists(st.from_regex(r"[a-z][a-z0-9-]{0,15}", fullmatch=True), min_size=1, max_size=3, unique=True)):
        specs.append({"name": name, "label": draw(texts), "description": draw(texts),
                      "mcpServers": draw(st.lists(st.sampled_from(server_keys), max_size=len(server_keys), unique=True)),
                      "conversation_starters": draw(st.lists(texts, max_size=2)),
                      "preset": {"endpoint": "anthropic", "model": draw(models),
                                 "promptPrefix": "INSTRUCTIONS-" + draw(st.text(min_size=8, max_size=80))}})
    endpoints = {"anthropic": {"titleConvo": draw(st.booleans()), "titleModel": draw(models)}}
    return {"mcpServers": servers, "modelSpecs": {"list": specs}, "endpoints": endpoints}


products = st.lists(st.from_regex(r"[a-z][a-z0-9_]{0,10}", fullmatch=True), max_size=4, unique=True)
admins = st.lists(st.from_regex(r"[a-z][a-z0-9.-]{0,10}", fullmatch=True), max_size=3, unique=True)


def _shuffled(config: dict, rnd: random.Random) -> dict:
    items = list(config["mcpServers"].items())
    rnd.shuffle(items)
    specs = list(config["modelSpecs"]["list"])
    rnd.shuffle(specs)
    return {**config, "mcpServers": dict(items), "modelSpecs": {"list": specs}}


def _apply(entity: dict, ops: list[dict]) -> dict:
    result = copy.deepcopy(entity)
    for op in ops:
        assert op["op"] == "add" and op["path"].count("/") == 1
        result[op["path"][1:]] = copy.deepcopy(op["value"])
    return result


def _ids(desired: am.Desired) -> dict:
    ids = {("llmModel", f"{m.service}.{m.name}"): f"id-model-{m.name}" for m in desired.models}
    ids |= {("mcpServer", f"{am.MCP_SERVICE}.{s.name}"): f"id-server-{s.name}" for s in desired.servers}
    for agent in desired.agents:
        ids |= {("dataProduct", p): f"id-dp-{p}" for p in agent.data_products}
    return ids


# --- the real configuration ---
def test_real_librechat_yaml():
    d = am.desired(LIBRECHAT, PRODUCTS, ["platform-admin"])
    assert d.problems == ()
    assert [(s.key, s.name, s.transport) for s in d.servers] == [("semantic-models", "semantic-models", "StreamableHTTP"),
                                                                  ("starrocks", "starrocks", "StreamableHTTP")]
    assert [(m.service, m.name, m.role) for m in d.models] == [("anthropic", "claude-haiku-5-5", am.TITLES),
                                                               ("anthropic", "claude-sonnet-5-5", am.ANSWERS)]
    (agent,) = d.agents
    assert (agent.name, agent.display_name, agent.primary_model, agent.title_model) == (
        "lakehouse-data-agent", "Lakehouse Data Agent", "claude-sonnet-5-5", "claude-haiku-5-5")
    assert agent.servers == ("semantic-models", "starrocks") and agent.data_products == ("audit", "default")
    connection = am.mcp_connection(d.servers)
    assert connection["discoveryMethod"] == "DirectConnection" and "apiKey" not in json.dumps(connection)
    assert [s["url"] for s in connection["servers"]] == ["http://semantic-models-mcp:8000/mcp", "http://starrocks-mcp:8000/mcp"]


def test_nothing_secret_or_private_is_used():
    """BR-A2: instructions, starters and header templates never reach a body."""
    d = am.desired(LIBRECHAT, PRODUCTS, ["platform-admin"])
    wanted, _ = am.application_wanted(d.agents[0], _ids(d), ["u1"])
    bodies = json.dumps([wanted, am.mcp_connection(d.servers), [am.server_description(s) for s in d.servers],
                         [am.model_description(m, d.agents) for m in d.models], am.application_description(d.agents[0])])
    spec = LIBRECHAT["modelSpecs"]["list"][0]
    assert spec["preset"]["promptPrefix"].splitlines()[0] not in bodies
    assert all(starter not in bodies for starter in spec["conversation_starters"])
    assert "LIBRECHAT_USER_USERNAME" not in bodies and "X-Lakehouse-User" not in bodies


# --- config problems (BR-A7) ---
def test_problems_are_reported_not_raised():
    bad = {"mcpServers": {"local": {"type": "stdio", "command": "x"}, "nourl": {"type": "sse"}, "a b": {"type": "sse", "url": "http://x/mcp"},
                          "a_b": {"type": "sse", "url": "http://y/mcp"}},
           "modelSpecs": {"list": [{"name": "x", "preset": {"endpoint": "anthropic", "model": "m"}, "mcpServers": ["missing"]},
                                   {"name": "y", "preset": {"endpoint": "openAI", "model": "m"}},
                                   {"name": "z", "preset": {"endpoint": "anthropic"}}, {"label": "no name"}]}}
    problems = am.desired(bad, [], []).problems
    assert any("'local'" in p and "stdio" in p for p in problems)
    assert any("'nourl'" in p and "url" in p for p in problems)
    assert any("same catalog name 'a_b'" in p for p in problems)
    assert any("'x'" in p and "unknown MCP server(s) missing" in p for p in problems)
    assert any("'y'" in p and "openAI" in p for p in problems)
    assert any("'z'" in p and "no model" in p for p in problems)
    assert any("no name" in p for p in problems)


def test_titles_only_when_on_and_once():
    config = copy.deepcopy(LIBRECHAT)
    config["endpoints"]["anthropic"]["titleConvo"] = False
    assert [m.name for m in am.desired(config, [], []).models] == ["claude-sonnet-5-5"]
    config["endpoints"]["anthropic"] |= {"titleConvo": True, "titleModel": "claude-sonnet-5-5"}
    d = am.desired(config, [], [])
    assert [(m.name, m.role) for m in d.models] == [("claude-sonnet-5-5", am.ANSWERS)]
    wanted, _ = am.application_wanted(d.agents[0], _ids(d), [])
    assert [c["purpose"] for c in wanted["modelConfigurations"]] == ["Primary"]


# --- names (PBT-03) ---
@given(st.text(max_size=300))
def test_server_name_is_the_connectors_and_idempotent(key):
    assert am.server_name(key) == _connector_sanitize(key)
    assert am.server_name(am.server_name(key)) == am.server_name(key)


# --- desired (PBT-03) ---
@settings(max_examples=150)
@given(librechat_configs(), products, admins, st.randoms(use_true_random=False))
def test_desired_is_order_independent(config, product_list, admin_list, rnd):
    first = am.desired(config, product_list, admin_list)
    second = am.desired(_shuffled(config, rnd), list(reversed(product_list)), list(reversed(admin_list)))
    assert first == second
    assert first.problems == ()


@settings(max_examples=150)
@given(librechat_configs(), products)
def test_no_instructions_in_any_body(config, product_list):
    d = am.desired(config, product_list, ["a"])
    out = json.dumps([[am.application_wanted(a, _ids(d), ["u"])[0] for a in d.agents], am.mcp_connection(d.servers),
                      [am.application_description(a) for a in d.agents], [am.model_description(m, d.agents) for m in d.models]])
    for spec in config["modelSpecs"]["list"]:
        assert spec["preset"]["promptPrefix"] not in out


# --- application patch (PBT-02, PBT-03) ---
current_states = st.fixed_dictionaries({}, optional={
    "displayName": texts, "applicationType": st.sampled_from(["Chatbot", "DataAnalyst"]),
    "developmentStage": st.sampled_from(["Development", "Production"]),
    "primaryModel": st.builds(lambda i: {"id": i, "type": "llmModel", "name": "x"}, st.sampled_from(["id-model-claude-sonnet-5-5", "other"])),
    "modelConfigurations": st.lists(st.builds(lambda i, p: {"model": {"id": i, "type": "llmModel"}, "purpose": p},
                                              st.sampled_from(["id-model-claude-haiku-5-5", "other"]), st.sampled_from(["Primary", "Fallback"])), max_size=2),
    "mcpServers": st.lists(st.builds(lambda i: {"id": i, "type": "mcpServer"}, st.sampled_from(["id-server-a", "x"])), max_size=2),
    "dataSources": st.lists(st.builds(lambda i: {"id": i, "type": "dataProduct"}, st.sampled_from(["id-dp-audit", "y"])), max_size=2),
    "framework": st.sampled_from([{"name": "Custom"}, {"name": "Custom", "language": "JavaScript"}]),
    "sourceCode": st.sampled_from([am.SOURCE_MARKER, "elsewhere"]), "description": texts, "tags": st.just([{"tagFQN": "T.x"}]),
    "owners": st.lists(st.builds(lambda i: {"id": i, "type": "user", "name": i}, st.sampled_from(["u1", "u2"])), max_size=2, unique_by=lambda o: o["id"])})


@settings(max_examples=200)
@given(librechat_configs(), products, current_states, st.lists(st.sampled_from(["u1", "u2", "u3"]), unique=True))
def test_patch_round_trip_and_idempotence(config, product_list, current, owner_ids):
    d = am.desired(config, product_list, [])
    for agent in d.agents:
        wanted, notes = am.application_wanted(agent, _ids(d), owner_ids)
        assert notes == []
        patched = _apply(current, am.application_patch(current, wanted))
        assert am.application_patch(patched, wanted) == []
        # people's fields untouched
        assert patched.get("description") == current.get("description") and patched.get("tags") == current.get("tags")
        # owners read back resolved (names added by the server) still compare equal
        resolved = {**patched, "owners": [{**o, "name": "x"} for o in patched.get("owners") or []]}
        assert am.application_patch(resolved, wanted) == []
        # a reference stored without its name is written again, complete (Build and Test)
        if wanted["mcpServers"]:
            stripped = {**patched, "mcpServers": [{"id": r["id"], "type": r["type"]} for r in patched["mcpServers"]]}
            assert [op["path"] for op in am.application_patch(stripped, wanted)] == ["/mcpServers"]
            assert all("fullyQualifiedName" in r and "name" in r for r in wanted["mcpServers"] + wanted["dataSources"])


def test_missing_references_are_notes_not_failures():
    d = am.desired(LIBRECHAT, PRODUCTS, [])
    ids = {k: v for k, v in _ids(d).items() if k != ("dataProduct", "default")}
    wanted, notes = am.application_wanted(d.agents[0], ids, [])
    assert notes == ["lakehouse-data-agent: dataProduct default not in the catalog yet"]
    assert [r["id"] for r in wanted["dataSources"]] == ["id-dp-audit"]


# --- owners, descriptions, deletes (PBT-03) ---
@given(st.lists(st.sampled_from(["u1", "u2", "u3"]), unique=True), st.lists(st.sampled_from(["u1", "u2", "u3"]), unique=True))
def test_owners_patch(current, wanted):
    ops = am.owners_patch([{"id": i, "type": "user"} for i in current], wanted)
    if not wanted or sorted(current) == sorted(wanted):
        assert ops == []
    else:
        assert [o["id"] for o in ops[0]["value"]] == sorted(wanted)


@given(texts, texts)
def test_people_descriptions_are_never_replaced(current, wanted):
    defaults = am.server_defaults("starrocks", {"serverName": "mcp-server-starrocks", "serverVersion": "4.2.7"})
    ops = am.description_patch(current, wanted, defaults)
    if not am.is_default(current, defaults | {""}):
        assert ops == []
    elif current.strip() != wanted:
        assert ops == [{"op": "add", "path": "/description", "value": wanted}]


def test_connector_defaults_are_replaced():
    defaults = am.server_defaults("starrocks", {"serverName": "mcp-server-starrocks", "serverVersion": "4.2.7"})
    for text in ("", None, "MCP server: starrocks", "MCP server: starrocks (Connection error: refused)", "mcp-server-starrocks 4.2.7"):
        assert am.description_patch(text, "ours", defaults) == [{"op": "add", "path": "/description", "value": "ours"}]
    assert am.description_patch("ours", "ours", defaults) == []
    assert am.description_patch("Written by a person.", "ours", defaults) == []


@given(st.sets(st.text(max_size=5)), st.sets(st.text(max_size=5)))
def test_to_delete(existing, wanted):
    deletes = am.to_delete(existing, wanted)
    assert set(deletes) == existing - wanted and not set(deletes) & wanted and deletes == sorted(deletes)
