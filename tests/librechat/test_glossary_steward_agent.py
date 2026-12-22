"""The Glossary Steward agent (unit 3): skill assembly, its LibreChat configuration and sign-in clients (C1, C2, C7;
change request 2026-12-22: table onboarding, active focus, working glossary, one sign-in client per server)."""

from __future__ import annotations

import importlib.util
import json
import re
import stat
import urllib.error
from pathlib import Path

import pytest
import yaml
from hypothesis import assume, given, settings, strategies as st

ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = ROOT / "infra/librechat/librechat.yaml"
CONFIG = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
SKILLS = ROOT / "infra/librechat/skills/glossary-steward"
SKILL_FILES = ["00-contract.md", "01-table-onboarding.md", "column-mapping.md", "glossary-health.md", "glossary-management.md",
               "glossary-terms.md", "lineage-propagation.md"]


def load(name: str, path: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


assembler = load("assemble_agent_instructions", "scripts/setup/assemble-agent-instructions.py")
registration = load("register_openmetadata_mcp_client", "scripts/setup/register-openmetadata-mcp-client.py")


def steward():
    return next(spec for spec in CONFIG["modelSpecs"]["list"] if spec["name"] == "glossary-steward")


# Assembly (C2)

line = st.text(alphabet=st.characters(blacklist_categories=("Cs", "Cc"), blacklist_characters="\t  \x85"), max_size=40)
skill_text = st.lists(line, min_size=1, max_size=8).map("\n".join).filter(lambda text: text.strip())
skill_files = st.dictionaries(st.from_regex(r"[0-9]{2}-[a-z]{1,8}\.md|[a-z]{1,8}(-[a-z]{1,6})?\.md", fullmatch=True), skill_text,
                              min_size=1, max_size=5)
CONFIG_SHAPE = "a: 1\nlist:\n  - name: x\n    preset:\n      {begin}\n      {end}\nafter: 2\n"


@settings(max_examples=150, deadline=None)
@given(skill_files)
def test_assembly_is_deterministic_and_round_trips(files):
    """PBT-02/03: write then extract gives the assembly back; writing again changes nothing."""
    instructions = assembler.assemble(files)
    assert instructions == assembler.assemble(dict(reversed(list(files.items()))))
    config = CONFIG_SHAPE.format(begin=assembler.BEGIN, end=assembler.END)
    written = assembler.replace_block(config, instructions)
    assert assembler.extract(written) == instructions
    assert assembler.replace_block(written, instructions) == written
    assert written.startswith("a: 1\n") and written.endswith("after: 2\n")
    assert yaml.safe_load(written)["list"][0]["preset"]["promptPrefix"] == instructions


@settings(max_examples=150, deadline=None)
@given(skill_files)
def test_every_skill_appears_once_in_name_order(files):
    """PBT-07 invariant: one heading per file, in name order, each with its body."""
    names = [assembler.skill_name(name) for name in sorted(files)]
    assume(len(set(names)) == len(names))
    instructions = assembler.assemble(files)
    cursor = 0
    for file_name, name in zip(sorted(files), names):
        heading = f"## Skill: {name}\n\n"
        body = "\n".join(text.rstrip() for text in files[file_name].strip("\n").splitlines())
        assert instructions.startswith(heading + body, cursor)
        cursor += len(heading + body) + 2
    assert cursor == len(instructions) + 1


def test_tabs_and_missing_markers_are_refused():
    with pytest.raises(assembler.AssemblyError):
        assembler.assemble({"a.md": "x\ty"})
    with pytest.raises(assembler.AssemblyError):
        assembler.assemble({})
    with pytest.raises(assembler.AssemblyError):
        assembler.replace_block("a: 1\n", "x\n")


def test_committed_instructions_match_the_skill_files():
    """Drift: run scripts/setup/assemble-agent-instructions.py after editing a skill."""
    assert sorted(path.name for path in SKILLS.glob("*.md")) == SKILL_FILES
    expected = assembler.assemble(assembler.read_skills(SKILLS))
    assert steward()["preset"]["promptPrefix"] == expected
    assert assembler.main(["--check"]) == 0


def test_check_fails_on_drift_and_write_keeps_the_inode(tmp_path, monkeypatch, capsys):
    config = tmp_path / "librechat.yaml"
    config.write_text(CONFIG_SHAPE.format(begin=assembler.BEGIN, end=assembler.END))
    skills = tmp_path / "skills"
    skills.mkdir()
    (skills / "00-contract.md").write_text("Be careful.\n")
    monkeypatch.setattr(assembler, "ROOT", tmp_path)
    monkeypatch.setattr(assembler, "CONFIG", config)
    monkeypatch.setattr(assembler, "SKILLS", skills)
    inode = config.stat().st_ino
    assert assembler.main(["--check"]) == 1
    assert assembler.main([]) == 0 and config.stat().st_ino == inode
    assert assembler.main(["--check"]) == 0
    assert "Be careful." in yaml.safe_load(config.read_text())["list"][0]["preset"]["promptPrefix"]


# The skills name only tools that exist

SERVER_SOURCE = (ROOT / "infra/glossary-mcp/glossary_mcp/server.py").read_text(encoding="utf-8")
GLOSSARY_TOOLS = set(re.findall(r"@server\.tool\(.*?\)\n\s+async def (\w+)\(", SERVER_SOURCE, flags=re.S))
OPENMETADATA_TOOLS = {tool["name"] for tool in json.loads((ROOT / "tests/glossary_mcp/fixtures/openmetadata-mcp-tools.json").read_text())["tools"]}
CHANGE_KINDS = {"create_term", "update_term", "relate_terms", "deprecate_term", "map_column", "unmap_column", "set_column_status",
                "set_table_entity", "set_table_layer", "set_table_lifecycle", "set_table_description",
                "move_term", "replace_term", "split_term", "delete_term", "unrelate_terms"}
RESULT_FIELDS = {"core_of", "replaced_by", "analysis_plan", "layer_proposal", "retired_targets", "can_delete", "why_not",
                 "one_live_term", "other_owner", "in_use", "dangling_relation"}  # fields, not tools


def test_the_tool_lists_are_known():
    assert len(GLOSSARY_TOOLS) == 14 and {"plan_changes", "term_impact", "delete_unused_term"} <= GLOSSARY_TOOLS
    assert {"get_user_context", "search_metadata", "get_entity_details", "get_entity_lineage", "create_entity", "patch_entity"} <= OPENMETADATA_TOOLS
    assert all(f"{kind} (" in SERVER_SOURCE for kind in CHANGE_KINDS)


def test_skills_name_only_existing_tools_and_change_kinds():
    prompt = steward()["preset"]["promptPrefix"]
    named = set(re.findall(r"`([a-z]+(?:_[a-z]+)+)`", prompt))
    unknown = named - GLOSSARY_TOOLS - OPENMETADATA_TOOLS - CHANGE_KINDS - RESULT_FIELDS
    assert not unknown, unknown
    # Every glossary tool is used by some skill.
    assert all(f"`{tool}`" in prompt for tool in GLOSSARY_TOOLS)


def test_contract_holds_the_approval_and_answer_rules():
    contract = (SKILLS / "00-contract.md").read_text()
    for text in ("Approval code: <the first 8 characters of digest>", "`apply <that code>`", "`verify_changes`",
                 "**Result**", "**Analysis plan**", "**Unknowns**", "**Recommendations**",
                 "`result`, `analysis_plan`, `unknowns` and `recommendations`", "`get_user_context`", "`work_queue`",
                 "glossary-certify", "Never ask for a password or a token"):
        assert text in contract, text
    order = ["### Your two servers", "### Rules", "### Writing", "### Answer format", "### When the first message names nothing"]
    positions = [contract.index(heading) for heading in order]
    assert positions == sorted(positions)


def test_onboarding_is_the_first_step_and_its_steps_live_in_its_file():
    """FR-17, FR-19, AR-15 to AR-19: the onboarding skill follows the contract and holds its own steps."""
    prompt = steward()["preset"]["promptPrefix"]
    headings = re.findall(r"^## Skill: (\S+)$", prompt, flags=re.M)
    assert headings[:2] == ["contract", "table-onboarding"]
    onboarding = (SKILLS / "01-table-onboarding.md").read_text()
    order = ["**Layer**", "**Lifecycle**", "**Description**", "`set_table_layer`", "`set_table_lifecycle`",
             "`set_table_description`", "`verify_changes`"]
    positions = [onboarding.index(text) for text in order]
    assert positions == sorted(positions)
    for text in ("one question at a time", "Never guess", "batch", "Enhance a description later", "`plan_copy_to_uat`"):
        assert text in onboarding, text
    for name in ("column-mapping.md", "lineage-propagation.md"):
        assert "table-onboarding skill" in (SKILLS / name).read_text(), name
    assert "set_table_layer" not in (SKILLS / "column-mapping.md").read_text()  # the layer moved to onboarding


def test_active_focus_and_working_glossary_rules():
    """GR-10, AR-18; FR-21, AR-21."""
    contract = " ".join((SKILLS / "00-contract.md").read_text().split())
    for text in ("Pass `include_retired: true` only when the person asks", "`EOL` or `Obsolete`", "Working glossary:",
                 "`get_user_context` (their teams)", "`search_metadata` (entityType `glossary`)", "propose the one of the product's domain",
                 "Every new term goes in the confirmed glossary"):
        assert text in contract, text
    assert "Confirm the working glossary first" in (SKILLS / "glossary-terms.md").read_text()
    assert "confirm the working glossary first" in (SKILLS / "column-mapping.md").read_text()
    health = (SKILLS / "glossary-health.md").read_text()
    assert "`onboard` items first" in health and "--include-retired" in health


# librechat.yaml (C1, C7)


def test_two_specs_and_the_data_agent_stays_default():
    specs = CONFIG["modelSpecs"]["list"]
    assert [spec["name"] for spec in specs] == ["lakehouse-data-agent", "glossary-steward"]
    assert specs[0]["default"] is True and "default" not in specs[1]
    spec = steward()
    assert spec["label"] == "Glossary Steward" and spec["mcpServers"] == ["openmetadata", "glossary"]
    assert spec["preset"]["endpoint"] == "anthropic" and spec["preset"]["model"] == "claude-sonnet-5-5"
    assert spec["conversation_starters"] == ["Show my work queue", "Onboard a table: layer, lifecycle and description",
                                             "Map the columns of a table to glossary terms",
                                             "Change the glossary: improve, move, combine, split or remove terms"]


def test_steward_servers_sign_in_with_openmetadata():
    servers = CONFIG["mcpServers"]
    assert servers["openmetadata"]["url"] == "http://openmetadata:8585/mcp"
    assert servers["glossary"]["url"] == "http://glossary-mcp:8000/mcp"
    client_ids = {"openmetadata": "${OPENMETADATA_MCP_CLIENT_ID}", "glossary": "${GLOSSARY_MCP_CLIENT_ID}"}
    for name in ("openmetadata", "glossary"):
        server = servers[name]
        assert server["requiresOAuth"] is True and server["type"] == "streamable-http" and "startup" not in server
        oauth = server["oauth"]
        assert oauth["authorization_url"] == "http://localhost:8585/mcp/authorize"
        assert oauth["token_url"] == "http://openmetadata:8585/mcp/token"
        assert oauth["client_id"] == client_ids[name] and "client_secret" not in oauth  # one client per server (FR-20)
        assert "offline_access" in oauth["scope"].split() and oauth["code_challenge_methods_supported"] == ["S256"]
        # LibreChat's default callback, which the registration uses.
        assert "redirect_uri" not in oauth


def test_allowed_domains_cover_every_server_and_oauth_url():
    allowed = set(CONFIG["mcpSettings"]["allowedDomains"])
    assert allowed == {"http://semantic-models-mcp:8000", "http://starrocks-mcp:8000", "http://glossary-mcp:8000",
                       "http://openmetadata:8585", "http://localhost:8585"}
    urls = [server["url"] for server in CONFIG["mcpServers"].values()]
    urls += [server["oauth"][key] for server in CONFIG["mcpServers"].values() if "oauth" in server
             for key in ("authorization_url", "token_url", "revocation_endpoint")]
    for url in urls:
        assert re.match(r"https?://[^/]+", url).group(0) in allowed, url


# The sign-in clients (C7, FR-20: one per server)

OMD, GLS = "http://127.0.0.1:3080/api/mcp/openmetadata/oauth/callback", "http://127.0.0.1:3080/api/mcp/glossary/oauth/callback"


@pytest.fixture
def record(tmp_path, monkeypatch):
    monkeypatch.delenv("LIBRECHAT_HOST_PORT", raising=False)
    monkeypatch.delenv("OPENMETADATA_HOST_PORT", raising=False)
    return tmp_path / "credentials" / "openmetadata-librechat-oauth-client.json"


def numbered_post(calls):
    def post(url, body):
        calls.append((url, body))
        return {"client_id": f"client-{len(calls)}"}
    return post


def test_registers_one_client_per_server_once(record):
    calls = []
    outcomes = registration.ensure(numbered_post(calls), record)
    assert outcomes == {"openmetadata": ("registered", {"client_id": "client-1", "redirect_uris": [OMD]}),
                        "glossary": ("registered", {"client_id": "client-2", "redirect_uris": [GLS]})}
    assert [url for url, _ in calls] == ["http://127.0.0.1:8585/mcp/register"] * 2
    assert [body["redirect_uris"] for _, body in calls] == [[OMD], [GLS]]
    assert all(body["token_endpoint_auth_method"] == "none" and "refresh_token" in body["grant_types"] for _, body in calls)
    assert stat.S_IMODE(record.stat().st_mode) == 0o600
    assert json.loads(record.read_text())["clients"]["glossary"]["client_id"] == "client-2"
    assert {s: o for s, (o, _) in registration.ensure(numbered_post(calls), record).items()} == {"openmetadata": "kept", "glossary": "kept"}
    assert len(calls) == 2
    assert registration.status_lines(record) == ["(openmetadata) client client-1… registered", "(glossary) client client-2… registered"]


def test_the_earlier_one_client_record_becomes_the_openmetadata_client(record):
    record.parent.mkdir(parents=True)
    record.write_text(json.dumps({"client_id": "81f08c98-old", "redirect_uris": [OMD, GLS]}))
    calls = []
    outcomes = registration.ensure(numbered_post(calls), record)
    assert outcomes["openmetadata"] == ("kept", {"client_id": "81f08c98-old", "redirect_uris": [OMD, GLS]})
    assert outcomes["glossary"] == ("registered", {"client_id": "client-1", "redirect_uris": [GLS]})
    assert set(json.loads(record.read_text())["clients"]) == {"openmetadata", "glossary"}


def test_registers_again_when_the_port_changes(record, monkeypatch):
    registration.ensure(numbered_post([]), record)
    monkeypatch.setenv("LIBRECHAT_HOST_PORT", "3090")
    assert all("callback port changed" in line for line in registration.status_lines(record))
    calls = []
    outcomes = registration.ensure(numbered_post(calls), record)
    assert {s: o for s, (o, _) in outcomes.items()} == {"openmetadata": "registered", "glossary": "registered"}
    assert outcomes["glossary"][1]["redirect_uris"] == ["http://127.0.0.1:3090/api/mcp/glossary/oauth/callback"]


def test_openmetadata_down_keeps_what_there_is(record):
    def down(url, body):
        raise urllib.error.URLError("connection refused")

    assert registration.ensure(down, record) == {"openmetadata": ("unreachable", None), "glossary": ("unreachable", None)}
    assert not record.exists()
    assert all("not registered" in line for line in registration.status_lines(record))
    registration.write_record({"openmetadata": {"client_id": "old", "redirect_uris": ["elsewhere"]}}, record)
    assert registration.ensure(down, record)["openmetadata"] == ("unreachable", {"client_id": "old", "redirect_uris": ["elsewhere"]})

    def refused(url, body):
        raise urllib.error.HTTPError(url, 403, "Forbidden", {}, None)

    assert registration.ensure(refused, record)["glossary"][0] == "refused (HTTP 403)"
    assert registration.ensure(lambda url, body: {"error": "x"}, record)["glossary"][0] == "refused (no client_id)"


uris = st.lists(st.sampled_from((OMD, GLS, "http://127.0.0.1:3090/api/mcp/glossary/oauth/callback", "elsewhere")), max_size=3)
clients = st.fixed_dictionaries({"client_id": st.from_regex(r"[a-z0-9]{1,8}", fullmatch=True), "redirect_uris": uris})
starting_records = st.one_of(
    st.none(),
    clients,  # the earlier one-client format
    st.dictionaries(st.sampled_from(("openmetadata", "glossary")), clients).map(lambda c: {"clients": c}),
    st.just("not json"),
)


@settings(max_examples=100, deadline=None)
@given(starting_records)
def test_any_record_ends_with_one_client_per_server_and_a_second_run_registers_nothing(tmp_path_factory, start):
    """AR-14 property: after ensure with OpenMetadata answering, each server has its own client whose
    callbacks contain its own; a second ensure registers nothing."""
    path = tmp_path_factory.mktemp("rec") / "client.json"
    if start is not None:
        path.write_text(start if isinstance(start, str) else json.dumps(start))
    calls = []
    registration.ensure(numbered_post(calls), path)
    final = registration.read_record(path)
    assert set(final) == {"openmetadata", "glossary"}
    for server, client in final.items():
        assert registration.redirect_uri(server) in client["redirect_uris"]
    assert all(body["redirect_uris"] == [registration.redirect_uri(body["client_name"].split("(")[1][:-1])] for _, body in calls)
    before = len(calls)
    second = registration.ensure(numbered_post(calls), path)
    assert len(calls) == before and {o for o, _ in second.values()} == {"kept"}


def test_main_never_fails(monkeypatch, record, capsys):
    monkeypatch.setattr(registration, "RECORD", record)
    monkeypatch.setattr(registration, "register_url", lambda: "http://127.0.0.1:9/mcp/register")
    monkeypatch.setattr(registration, "ensure", lambda: {"openmetadata": ("unreachable", None), "glossary": ("unreachable", None)})
    assert registration.main([]) == 0 and "cannot sign in" in capsys.readouterr().out
    assert registration.main(["--status"]) == 0
    assert capsys.readouterr().out.count("glossary-steward sign-in") == 2


@pytest.fixture
def prepare(tmp_path, monkeypatch):
    module = load("prepare_librechat_steward", "scripts/setup/prepare-librechat.py")
    monkeypatch.setattr(module, "OAUTH_CLIENT_FILE", tmp_path / "client.json")
    return module


def test_prepare_passes_each_client_id_or_not_registered(prepare):
    assert prepare.mcp_client_id("openmetadata") == prepare.mcp_client_id("glossary") == "not-registered"
    prepare.OAUTH_CLIENT_FILE.write_text(json.dumps({"client_id": "abc-123", "redirect_uris": []}))  # earlier format
    assert (prepare.mcp_client_id("openmetadata"), prepare.mcp_client_id("glossary")) == ("abc-123", "not-registered")
    prepare.OAUTH_CLIENT_FILE.write_text(json.dumps({"clients": {"openmetadata": {"client_id": "o-1"}, "glossary": {"client_id": "g-2"}}}))
    assert (prepare.openmetadata_client_id(), prepare.mcp_client_id("glossary")) == ("o-1", "g-2")
    prepare.OAUTH_CLIENT_FILE.write_text(json.dumps({"clients": {"glossary": {"client_id": "x'; rm"}}}))
    assert prepare.mcp_client_id("glossary") == "not-registered"
    prepare.OAUTH_CLIENT_FILE.write_text("not json")
    assert prepare.mcp_client_id("glossary") == "not-registered"


def test_start_registers_before_preparing_and_status_shows_it():
    lakehouse = (ROOT / "scripts/lakehouse.sh").read_text()
    start = lakehouse[lakehouse.index("start_librechat() {"):lakehouse.index("stop_librechat() {")]
    assert start.index("register-openmetadata-mcp-client.py") < start.index("prepare-librechat.py")
    status = lakehouse[lakehouse.index("show_librechat_status() {"):lakehouse.index("wait_for_librechat_services() {")]
    assert "register-openmetadata-mcp-client.py --status" in status


# Glossary management (GR-11, change request 2026-12-22)

def test_glossary_management_is_assembled_between_health_and_terms():
    headings = re.findall(r"^## Skill: (\S+)", steward()["preset"]["promptPrefix"], flags=re.M)
    assert headings == ["contract", "table-onboarding", "column-mapping", "glossary-health", "glossary-management",
                        "glossary-terms", "lineage-propagation"]


def test_glossary_management_keeps_its_whole_process():
    text = (SKILLS / "glossary-management.md").read_text()
    for needed in ("`term_impact`", "one question at a time", "`move_term`", "`replace_term`", "`split_term`", "`delete_term`",
                   "`unrelate_terms`", "`delete_unused_term`", "`one_live_term`", "`other_owner`", "`plan_copy_to_uat`",
                   "message the person can send", "Never ask the person to delete a term in\n   OpenMetadata's own screens"):
        assert needed in text, needed
    assert "glossary-management skill" in (SKILLS / "glossary-terms.md").read_text()
    contract = (SKILLS / "00-contract.md").read_text()
    assert "`delete_unused_term`" in contract and "Never delete a term any other way." in contract
