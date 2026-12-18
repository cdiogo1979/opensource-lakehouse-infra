"""Contracts for the separate StarRocks Compose file and its configuration."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = (ROOT / "compose.starrocks.yml").read_text(encoding="utf-8")
FE_DIGEST = "starrocks/fe-ubuntu:4.1.7@sha256:f6dd1491f0dd9bdcaeb29fac53c49727b20603d708530f0e5156cfd501425462"
BE_DIGEST = "starrocks/be-ubuntu:4.1.7@sha256:39f7320127c9924abb1f1ce0ba0583ab11989cbe5bd1bb6274ada6f89ba5740d"


def test_images_are_upstream_4_1_7_pinned_by_digest_without_a_build():
    assert f"image: {FE_DIGEST}" in COMPOSE and f"image: {BE_DIGEST}" in COMPOSE
    assert "build:" not in COMPOSE


def test_only_the_fe_publishes_ports_and_only_on_loopback():
    ports = re.findall(r"^\s+- (\S+:\$\{[A-Z_]+:-\d+\}:\d+)$", COMPOSE, re.M)
    assert ports == ["127.0.0.1:${STARROCKS_QUERY_PORT:-9030}:9030", "127.0.0.1:${STARROCKS_HTTP_PORT:-8030}:8030"]


def test_networks_volumes_and_limits():
    assert "networks: [core, data-access, starrocks, polaris-audit, airflow-audit, starrocks-agent, starrocks-bi, openmetadata-ingest]" in COMPOSE
    assert "networks: [data-access, starrocks, polaris-audit, airflow-audit]" in COMPOSE
    assert "name: lakehouse-local_starrocks" in COMPOSE and "internal: true" in COMPOSE
    assert "starrocks-fe-meta:/opt/starrocks/fe/meta" in COMPOSE and "starrocks-be-storage:/opt/starrocks/be/storage" in COMPOSE
    assert "mem_limit: ${STARROCKS_FE_MEMORY_LIMIT:-3g}" in COMPOSE and "mem_limit: ${STARROCKS_BE_MEMORY_LIMIT:-4g}" in COMPOSE


def test_no_secrets_in_compose_or_config():
    body = "\n".join(line for line in COMPOSE.splitlines() if not line.lstrip().startswith("#"))
    assert "secrets:" not in body
    # The FE's only environment is the (non-secret) OAuth2 redirect URL of the agent logins.
    environment = re.findall(r"^    environment:\n((?:      .+\n)+)", body + "\n", re.M)
    assert environment == ["      STARROCKS_OAUTH2_REDIRECT_URL: http://127.0.0.1:${STARROCKS_HTTP_PORT:-8030}/api/oauth2\n"]
    # Only the TLS keystore, its password file, the LDAP CA, and the built AuditLoader package
    # (its plugin.conf holds the loader password) are mounted from the runtime, read-only.
    runtime_mounts = [line.strip() for line in body.splitlines() if ".runtime/" in line]
    assert runtime_mounts == [
        "- ./.runtime/container-mounts/starrocks-fe-keystore.p12:/run/secrets/starrocks_fe_keystore.p12:ro",
        "- ./.runtime/container-mounts/starrocks-keystore-password:/run/secrets/starrocks_keystore_password:ro",
        # The client secret of Keycloak client starrocks-oauth2 (agent logins), read by fe-entrypoint.sh.
        "- ./.runtime/container-mounts/starrocks-oauth2-client-secret:/run/secrets/starrocks_oauth2_client_secret:ro",
        "- ./.runtime/container-mounts/ldap-ca.crt:/run/certs/ldap-ca.crt:ro",
        "- ./.runtime/starrocks-audit:/opt/lakehouse/starrocks-audit:ro",
        # The audit catalogs verify polaris-db and airflow-postgres with their CAs, on the FE and the BE.
        "- ./.runtime/container-mounts/polaris-db-ca.crt:/run/certs/polaris-db-ca.crt:ro",
        "- ./.runtime/container-mounts/airflow-db-ca.crt:/run/certs/airflow-db-ca.crt:ro",
        "- ./.runtime/container-mounts/polaris-db-ca.crt:/run/certs/polaris-db-ca.crt:ro",
        "- ./.runtime/container-mounts/airflow-db-ca.crt:/run/certs/airflow-db-ca.crt:ro",
    ]
    for name in ("fe.conf", "be.conf"):
        text = (ROOT / "infra/starrocks/conf" / name).read_text()
        assert not re.search(r"(?i)(password|secret|credential)\s*=", text), name


def test_fe_heap_leaves_a_gib_outside_the_heap_in_its_container():
    # The FE needs about 1 GiB besides its heap; 1280m in 2 GiB was OOM-killed (2026-12-03).
    fe = (ROOT / "infra/starrocks/conf/fe.conf").read_text()
    assert "8192m" not in fe and "-XX:NativeMemoryTracking=summary" in fe
    heap_mib = int(re.search(r"-Xmx(\d+)m", fe).group(1))
    limit_gib = int(re.search(r"STARROCKS_FE_MEMORY_LIMIT:-(\d+)g", COMPOSE).group(1))
    assert heap_mib == 1280 and limit_gib * 1024 >= heap_mib + 1024


def test_env_example_and_deferred_inventory():
    env = (ROOT / ".env.example").read_text()
    for key in ("STARROCKS_ENABLED=true", "STARROCKS_QUERY_PORT=9030", "STARROCKS_HTTP_PORT=8030",
                "STARROCKS_FE_MEMORY_LIMIT=3g", "STARROCKS_BE_MEMORY_LIMIT=4g"):
        assert key in env


def test_fe_entrypoint_adds_tls_from_protected_files():
    assert "entrypoint: [/usr/bin/tini-static, --, /opt/lakehouse/fe-entrypoint.sh]" in COMPOSE
    entry = (ROOT / "infra/starrocks/fe-entrypoint.sh").read_text()
    assert "ssl_keystore_location = /run/secrets/starrocks_fe_keystore.p12" in entry
    assert "head -n 1 /run/secrets/starrocks_keystore_password" in entry and 'chmod 600 "$conf"' in entry
    assert "exec /opt/starrocks/fe/bin/start_fe.sh --host_type FQDN" in entry


def test_certificate_script_and_login_verify_the_server():
    script = (ROOT / "scripts/setup/prepare-starrocks-certificates.py").read_text()
    assert 'SAN = "DNS:starrocks-fe,DNS:localhost,IP:127.0.0.1"' in script and '"pkcs12", "-export"' in script
    login = (ROOT / "scripts/clients/starrocks-login.sh").read_text()
    assert "--ssl-mode=VERIFY_IDENTITY --ssl-ca=/run/starrocks-ca.crt" in login
    lakehouse = (ROOT / "scripts/lakehouse.sh").read_text()
    assert lakehouse.index("python3 scripts/setup/prepare-starrocks-certificates.py") < lakehouse.index('"${COMPOSE[@]}" up -d "${STARROCKS_SERVICES[@]}"')


def test_password_login_replaces_the_token_helper():
    assert not (ROOT / "scripts/clients/starrocks-token.sh").exists()
    login = (ROOT / "scripts/clients/starrocks-login.sh").read_text()
    assert "--enable-cleartext-plugin" in login and "--ssl-mode=VERIFY_IDENTITY" in login
    assert 'MYSQL_PWD="$password" docker run' in login and "-e MYSQL_PWD" in login and "read -r -s" in login
    assert "token" not in login.lower().replace("tty", "")
    # The documentation: the README and the docs/ pages (StarRocks details are in docs/reference/starrocks.md).
    docs = (ROOT / "README.md").read_text() + "".join(page.read_text() for page in sorted((ROOT / "docs").rglob("*.md")))
    assert "DBeaver and other JDBC clients" in (ROOT / "docs/reference/starrocks.md").read_text()
    assert "starrocks-token.sh" not in docs and "idTokenFile" not in docs

def test_audit_capture_mounts_and_login_events():
    """AC-8 to AC-10: the plugin folder survives a recreated FE; login events are logged."""
    assert "starrocks-fe-plugins:/opt/starrocks/fe/plugins" in COMPOSE
    assert re.search(r"^volumes:\n(  \S+:\n)*  starrocks-fe-plugins:\n", COMPOSE, re.M)
    fe_conf = (ROOT / "infra/starrocks/conf/fe.conf").read_text(encoding="utf-8")
    assert re.search(r"^audit_log_modules = slow_query,query,connection$", fe_conf, re.M)


def test_agent_network_and_fe_oauth2_settings():
    agent = COMPOSE[COMPOSE.index("  starrocks-agent:\n"):]
    assert "name: lakehouse-local_starrocks-agent" in agent and "internal: true" in agent
    assert "- subnet: ${STARROCKS_AGENT_SUBNET:-10.250.250.0/24}" in agent
    entry = (ROOT / "infra/starrocks/fe-entrypoint.sh").read_text()
    assert 'if [ -f "$oauth2_secret_file" ] && [ -s "$oauth2_secret_file" ]; then' in entry
    for key in ("oauth2_auth_server_url", "oauth2_token_server_url", "oauth2_jwks_url", "oauth2_redirect_url", "oauth2_client_id",
                "oauth2_client_secret", "oauth2_principal_field = preferred_username", "oauth2_required_issuer", "oauth2_required_audience"):
        assert f"echo \"{key}" in entry, key
    # The browser goes to the public issuer; the FE itself calls Keycloak on the core network.
    assert "http://keycloak.localhost:8080/realms/lakehouse" in entry and "http://keycloak:8080/realms/lakehouse" in entry
