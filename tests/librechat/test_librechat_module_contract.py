"""Contracts of the LibreChat data agent module (FR-1, FR-5, FR-6.3; C1, C6, C7)."""

import importlib.util
import re
import shutil
import stat
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
COMPOSE_TEXT = (ROOT / "compose.librechat.yml").read_text(encoding="utf-8")
COMPOSE = yaml.safe_load(COMPOSE_TEXT)
SERVICES = COMPOSE["services"]
CONFIG = yaml.safe_load((ROOT / "infra/librechat/librechat.yaml").read_text(encoding="utf-8"))
LAKEHOUSE = (ROOT / "scripts/lakehouse.sh").read_text(encoding="utf-8")


# Compose module


def test_five_services_all_in_the_librechat_profile():
    assert set(SERVICES) == {"librechat", "librechat-mongodb", "semantic-models-mcp", "starrocks-mcp", "glossary-mcp"}
    assert all(service["profiles"] == ["librechat"] for service in SERVICES.values())


def test_images_are_pinned_or_built_here():
    assert SERVICES["librechat-mongodb"]["image"] == "mongo:8.0.20@sha256:098862b1339f031900ca66cf8fef799e616d6324fa41b9a263f2ec899552c1ef"
    built = {name: service["image"] for name, service in SERVICES.items() if "build" in service}
    assert built == {"librechat": "local/lakehouse-librechat:v0.8.9", "semantic-models-mcp": "local/lakehouse-semantic-models-mcp:1.0.0",
                     "starrocks-mcp": "local/lakehouse-starrocks-mcp:058051b", "glossary-mcp": "local/lakehouse-glossary-mcp:1.0.0"}
    assert "librechat:v0.8.9@sha256:4a3967a47031c1fdba8302a6a341be7671101e40b617f7934ba25aac69fcea2b" in (ROOT / "infra/librechat/Dockerfile").read_text()
    assert "python:3.12-slim-bookworm@sha256:" in (ROOT / "infra/semantic-models-mcp/Dockerfile").read_text()
    assert "python:3.12-slim-bookworm@sha256:" in (ROOT / "infra/glossary-mcp/Dockerfile").read_text()
    starrocks = (ROOT / "infra/starrocks-mcp/Dockerfile").read_text()
    assert "python:3.12-slim-bookworm@sha256:" in starrocks and "UPSTREAM_COMMIT=058051be37b06dbe702cd34b86f18120318aa9a2" in starrocks


def test_memory_limits_add_up_to_about_one_and_three_quarter_gib():
    limits = {name: re.fullmatch(r"\$\{[A-Z_]+:-(\d+)m\}", service["mem_limit"]).group(1) for name, service in SERVICES.items()}
    assert limits == {"librechat": "640", "librechat-mongodb": "384", "semantic-models-mcp": "256", "starrocks-mcp": "256", "glossary-mcp": "256"}
    assert sum(map(int, limits.values())) <= 1792
    assert SERVICES["librechat-mongodb"]["command"][-2:] == ["--wiredTigerCacheSizeGB", "0.25"]


def test_only_librechat_is_published_and_only_on_loopback():
    published = {name: service.get("ports") for name, service in SERVICES.items() if service.get("ports")}
    assert published == {"librechat": ["127.0.0.1:${LIBRECHAT_HOST_PORT:-3080}:3080"]}


def test_networks_keep_each_service_to_what_it_needs():
    networks = {name: set(service["networks"]) for name, service in SERVICES.items()}
    assert networks == {
        "librechat": {"librechat", "librechat-egress", "librechat-identity", "openmetadata-web"},
        "librechat-mongodb": {"librechat"},
        "semantic-models-mcp": {"librechat", "librechat-egress"},
        "starrocks-mcp": {"librechat", "starrocks-agent"},
        "glossary-mcp": {"librechat", "openmetadata-web"},
    }
    assert COMPOSE["networks"]["librechat"] == {"name": "lakehouse-local_librechat", "driver": "bridge", "internal": True}
    assert COMPOSE["networks"]["librechat-egress"] == {"name": "lakehouse-local_librechat-egress", "driver": "bridge"}
    # librechat-identity (core) and starrocks-agent (StarRocks) belong to the modules that own Keycloak and the FE.
    assert "librechat-identity" not in COMPOSE["networks"] and "starrocks-agent" not in COMPOSE["networks"]


def test_starrocks_mcp_has_no_shared_account():
    environment = SERVICES["starrocks-mcp"]["environment"]
    assert environment["STARROCKS_AUTH_MODE"] == "oauth2" and environment["STARROCKS_HOST"] == "starrocks-fe"
    assert not {"STARROCKS_USER", "STARROCKS_PASSWORD", "STARROCKS_URL"} & set(environment)


def test_secrets_only_in_the_private_env_file():
    librechat = SERVICES["librechat"]
    assert librechat["env_file"] == [{"path": "./.runtime/container-mounts/librechat.env", "required": False}]
    environment = librechat["environment"]
    for name in ("ANTHROPIC_API_KEY", "OPENID_CLIENT_SECRET", "CREDS_KEY", "CREDS_IV", "JWT_SECRET", "JWT_REFRESH_SECRET", "OPENID_SESSION_SECRET"):
        assert name not in environment
    for service in SERVICES.values():
        for value in (service.get("environment") or {}).values():
            assert not re.search(r"(?i)sk-ant|secret=|password=", str(value))


def test_sign_in_settings():
    environment = SERVICES["librechat"]["environment"]
    assert environment["OPENID_ISSUER"] == "http://keycloak.localhost:8080/realms/lakehouse"
    assert environment["OPENID_CLIENT_ID"] == "librechat" and environment["OPENID_USERNAME_CLAIM"] == "preferred_username"
    assert environment["ALLOW_EMAIL_LOGIN"] == "false" and environment["ALLOW_REGISTRATION"] == "false"
    assert environment["OPENID_ALLOW_HTTP_ISSUER"] == "true" and environment["SESSION_COOKIE_SECURE"] == "false"
    assert environment["DOMAIN_SERVER"] == "http://127.0.0.1:${LIBRECHAT_HOST_PORT:-3080}"
    assert environment["ENDPOINTS"] == "anthropic" and environment["ANTHROPIC_MODELS"] == "claude-sonnet-5-5"


def test_the_openid_patch_is_guarded_and_opt_in():
    patch = (ROOT / "infra/librechat/patch-openid-http.cjs").read_text()
    assert "isEnabled(process.env.OPENID_ALLOW_HTTP_ISSUER)" in patch and "process.exit(1)" in patch
    dockerfile = (ROOT / "infra/librechat/Dockerfile").read_text()
    assert "node --check /app/api/strategies/openidStrategy.js" in dockerfile
    # Runs as node, the server directly (npm and cross-env cost about 180 MiB), stop signals through init.
    tail = dockerfile[dockerfile.rindex("USER "):]
    assert tail.startswith("USER node") and "ENV NODE_ENV=production" in tail
    assert tail.rstrip().endswith('CMD ["node", "api/server/index.js"]')
    assert SERVICES["librechat"]["init"] is True


def test_schedules_are_off_and_the_service_is_one_replica():
    environment = SERVICES["librechat"]["environment"]
    assert environment["SCHEDULES_DISABLED"] == "true" and environment["SCHEDULES_SINGLE_PROCESS"] == "true"


# librechat.yaml


def test_the_data_agent_spec_is_enforced_and_default():
    # The second spec, the Glossary Steward, is in tests/librechat/test_glossary_steward_agent.py.
    specs = CONFIG["modelSpecs"]
    assert specs["enforce"] is True and specs["prioritize"] is True and len(specs["list"]) == 2
    spec = specs["list"][0]
    assert spec["name"] == "lakehouse-data-agent" and spec["default"] is True
    assert spec["mcpServers"] == ["semantic-models", "starrocks"]
    assert spec["preset"]["endpoint"] == "anthropic" and spec["preset"]["model"] == "claude-sonnet-5-5"
    assert len(spec["conversation_starters"]) == 2


def test_instructions_follow_the_agent_rules():
    prompt = CONFIG["modelSpecs"]["list"][0]["preset"]["promptPrefix"]
    order = ["list_models", "uat", "relationships", "LIMIT", "read_query", "oauth2_login", "Access denied", "Never try to change data"]
    positions = [prompt.index(word) for word in order]
    assert positions == sorted(positions)


def test_mcp_servers():
    servers = CONFIG["mcpServers"]
    # LibreChat refuses MCP servers on private addresses unless allow-listed; exactly these,
    # plus the browser-side sign-in URL of OpenMetadata (test_glossary_steward_agent.py).
    origins = sorted(server["url"].removesuffix("/mcp") for server in servers.values())
    assert sorted(set(CONFIG["mcpSettings"]["allowedDomains"]) - {"http://localhost:8585"}) == origins
    assert servers["semantic-models"]["url"] == "http://semantic-models-mcp:8000/mcp"
    assert servers["starrocks"]["url"] == "http://starrocks-mcp:8000/mcp"
    assert all(server["type"] == "streamable-http" for server in servers.values())
    # The username placeholder gives each person their own connection, and names whom to sign in.
    assert servers["starrocks"]["headers"] == {"X-Lakehouse-User": "{{LIBRECHAT_USER_USERNAME}}"}


def test_interface_is_trimmed_to_the_agent():
    interface = CONFIG["interface"]
    for key in ("modelSelect", "parameters", "presets", "prompts", "agents", "runCode", "webSearch", "fileSearch"):
        assert interface[key] is False, key
    # USE is required: without it LibreChat drops the spec's MCP tools ("none are available").
    assert interface["mcpServers"] == {"use": True, "create": False, "share": False, "public": False}


def test_no_secrets_in_the_configuration():
    text = (ROOT / "infra/librechat/librechat.yaml").read_text()
    assert not re.search(r"(?i)(api_?key|secret|password|token)\s*:", text)


# Host commands


def test_lakehouse_commands():
    assert 'LIBRECHAT_COMPOSE=("${COMPOSE[@]}" -f compose.librechat.yml --profile librechat)' in LAKEHOUSE
    for command in ("  start-librechat) start_librechat ;;", "  librechat-status) require_tools; show_librechat_status ;;", "  stop-librechat)"):
        assert command in LAKEHOUSE
    assert "start-librechat|librechat-status|stop-librechat" in LAKEHOUSE
    start = LAKEHOUSE[LAKEHOUSE.index("start_librechat() {"):LAKEHOUSE.index("stop_librechat() {")]
    steps = ['"$STARROCKS_ENABLED" != true', "python3 scripts/setup/prepare-runtime.py", "python3 scripts/setup/prepare-librechat.py || return 2",
             '"${COMPOSE[@]}" up -d keycloak starrocks-fe', "--librechat-secret-file .runtime/credentials/keycloak-librechat-client-secret",
             "python3 infra/starrocks/reconcile-starrocks-users.py", '"${LIBRECHAT_COMPOSE[@]}" up --build -d "${LIBRECHAT_SERVICES[@]}"']
    positions = [start.index(step) for step in steps]
    assert positions == sorted(positions)


def test_stop_stops_the_module_before_starrocks_and_keycloak():
    stop = LAKEHOUSE[LAKEHOUSE.index("  stop)\n"):]
    assert stop.index("stop_librechat") < stop.index("stop starrocks-be starrocks-fe") < stop.index("keycloak polaris")


def test_start_never_starts_the_module():
    start = LAKEHOUSE[LAKEHOUSE.index("start_stack() {"):LAKEHOUSE.index("prepare_airflow_environment() {")]
    assert "librechat" not in start.lower()


# prepare-librechat.py


@pytest.fixture
def prepare(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("prepare_librechat", ROOT / "scripts/setup/prepare-librechat.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    runtime = tmp_path / ".runtime"
    monkeypatch.setattr(module, "ROOT", tmp_path)
    monkeypatch.setattr(module, "CREDENTIALS", runtime / "credentials")
    monkeypatch.setattr(module, "CONTAINER_MOUNTS", runtime / "container-mounts")
    monkeypatch.setattr(module, "ANTHROPIC_KEY_FILE", runtime / "credentials" / "anthropic-api-key")
    monkeypatch.setattr(module, "ENV_FILE", runtime / "container-mounts" / "librechat.env")
    monkeypatch.setattr(module, "OAUTH_CLIENT_FILE", runtime / "credentials" / "openmetadata-librechat-oauth-client.json")

    class Runtime:
        @staticmethod
        def read_or_create(name, value):
            path = runtime / "credentials" / name
            if not path.exists():
                path.write_text(value + "\n")
                path.chmod(0o600)
            return path.read_text().splitlines()[0]

    monkeypatch.setattr(module, "_prepare_runtime", lambda: Runtime)
    (runtime / "credentials").mkdir(parents=True)
    return module


def test_refuses_without_an_api_key(prepare, capsys):
    assert prepare.main() == 2
    err = capsys.readouterr().err
    assert "anthropic-api-key" in err and not prepare.ENV_FILE.exists()
    prepare.ANTHROPIC_KEY_FILE.write_text("not a key\n")
    assert prepare.main() == 2


def test_writes_a_private_env_file_and_never_prints_values(prepare, capsys):
    key = "sk-ant-api03-" + "A" * 40
    prepare.ANTHROPIC_KEY_FILE.write_text(key + "\n")
    prepare.ANTHROPIC_KEY_FILE.chmod(0o644)
    assert prepare.main() == 0
    out = capsys.readouterr()
    text = prepare.ENV_FILE.read_text()
    assert stat.S_IMODE(prepare.ENV_FILE.stat().st_mode) == 0o600 and stat.S_IMODE(prepare.ANTHROPIC_KEY_FILE.stat().st_mode) == 0o600
    assert f"ANTHROPIC_API_KEY='{key}'" in text
    values = dict(line.split("=", 1) for line in text.splitlines() if not line.startswith("#"))
    assert set(values) == {"ANTHROPIC_API_KEY", "CREDS_KEY", "CREDS_IV", "JWT_SECRET", "JWT_REFRESH_SECRET", "OPENID_SESSION_SECRET", "OPENID_CLIENT_SECRET",
                           "OPENMETADATA_MCP_CLIENT_ID", "GLOSSARY_MCP_CLIENT_ID"}
    assert values["OPENMETADATA_MCP_CLIENT_ID"] == values["GLOSSARY_MCP_CLIENT_ID"] == "'not-registered'"
    assert len(values["CREDS_KEY"].strip("'")) == 64 and len(values["CREDS_IV"].strip("'")) == 32
    for name, value in values.items():
        assert name in ("OPENMETADATA_MCP_CLIENT_ID", "GLOSSARY_MCP_CLIENT_ID") or value.strip("'") not in out.out + out.err
    # Unchanged on a second run; the generated values are kept.
    assert prepare.main() == 0 and prepare.ENV_FILE.read_text() == text and "unchanged" in capsys.readouterr().out


def test_env_values_cannot_break_out_of_quotes(prepare):
    with pytest.raises(ValueError):
        prepare.render_env({"A": "x'y"})
    with pytest.raises(ValueError):
        prepare.render_env({"A": ""})


def test_compose_module_parses_with_the_other_modules():
    if shutil.which("docker") is None:
        pytest.skip("docker is not available")
    result = subprocess.run(["docker", "compose", "-f", "compose.core.yml", "-f", "compose.starrocks.yml", "-f", "compose.librechat.yml",
                             "--profile", "librechat", "config", "--quiet"], cwd=ROOT, capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr[-500:]
