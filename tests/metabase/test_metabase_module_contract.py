"""Contracts of the Metabase module: image, Compose services and secrets (C1, C4, NFR-1, NFR-2, NFR-4)."""

import hashlib
import importlib.util
import re
import stat
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
COMPOSE_TEXT = (ROOT / "compose.metabase.yml").read_text(encoding="utf-8")
COMPOSE = yaml.safe_load(COMPOSE_TEXT)
SERVICES = COMPOSE["services"]
DOCKERFILE = (ROOT / "infra/metabase/Dockerfile").read_text(encoding="utf-8")
ENTRYPOINT = (ROOT / "infra/metabase/lakehouse-entrypoint.sh").read_text(encoding="utf-8")
PLUGINS = ROOT / "infra/metabase/plugins"
DRIVER = "starrocks.metabase-driver-v1.2.0.jar"


# Image


def test_image_is_the_pinned_release_with_the_vendored_driver():
    assert "FROM metabase/metabase:v0.65.6@sha256:21a0c25c12a9d6334c9efb3d74db9973707baaf543ae6abb43bd6d42818e01af" in DOCKERFILE
    assert "RUN apk upgrade --no-cache" in DOCKERFILE
    assert f"COPY plugins/{DRIVER} plugins/SHA256SUMS /plugins/" in DOCKERFILE and "sha256sum -c SHA256SUMS" in DOCKERFILE
    assert 'ENTRYPOINT ["/app/lakehouse-entrypoint.sh"]' in DOCKERFILE


def test_vendored_driver_matches_its_checksum():
    expected = (PLUGINS / "SHA256SUMS").read_text().split()
    assert expected == ["e8215f937abc235320a4d391e30b064c4d4778dae28de5953f3caf13c7862759", DRIVER]
    assert hashlib.sha256((PLUGINS / DRIVER).read_bytes()).hexdigest() == expected[0]


def test_entrypoint_trusts_both_cas_and_runs_the_image_entrypoint():
    assert ENTRYPOINT.startswith("#!/bin/sh") and "set -eu" in ENTRYPOINT
    assert stat.S_IMODE((ROOT / "infra/metabase/lakehouse-entrypoint.sh").stat().st_mode) & 0o111
    for ca in ("/run/certs/starrocks-ca.crt", "/run/certs/ldap-ca.crt"):
        assert f"-file {ca}" in ENTRYPOINT
    assert 'cp "$JAVA_HOME/lib/security/cacerts" "$store"' in ENTRYPOINT
    assert "-Djavax.net.ssl.trustStore=$store" in ENTRYPOINT
    assert ENTRYPOINT.rstrip().endswith('exec /app/run_metabase.sh "$@"')


# Compose


def test_three_services_all_in_the_metabase_profile():
    assert set(SERVICES) == {"metabase", "metabase-db", "metabase-sync"}
    assert all(service["profiles"] == ["metabase"] for service in SERVICES.values())


def test_images_are_pinned_or_built_here():
    assert SERVICES["metabase-db"]["image"] == "postgres:17.11-alpine3.24@sha256:1bcc18d81671b02906296aad470ec9778a6b71016ce953092024b680bad007b0"
    built = {name: service["image"] for name, service in SERVICES.items() if "build" in service}
    assert built == {"metabase": "local/lakehouse-metabase:v0.65.6", "metabase-sync": "local/lakehouse-metabase-sync:1.0.0"}
    assert SERVICES["metabase-sync"]["build"] == {"context": ".", "dockerfile": "infra/metabase/sync/Dockerfile"}


def test_memory_limits_and_heap():
    limits = {name: re.fullmatch(r"\$\{[A-Z_]+:-(\d+)m\}", service["mem_limit"]).group(1) for name, service in SERVICES.items()}
    assert limits == {"metabase": "1800", "metabase-db": "256", "metabase-sync": "192"}
    assert SERVICES["metabase"]["environment"]["JAVA_OPTS"] == "-Xmx${METABASE_JAVA_HEAP:-768m}"


def test_only_metabase_is_published_and_only_on_loopback():
    published = {name: service.get("ports") for name, service in SERVICES.items() if service.get("ports")}
    assert published == {"metabase": ["127.0.0.1:${METABASE_HOST_PORT:-3000}:3000"]}


def test_networks_keep_each_service_to_what_it_needs():
    networks = {name: set(service["networks"]) for name, service in SERVICES.items()}
    assert networks == {
        # openmetadata-ingest (core): OpenMetadata's connector reads the product collections.
        "metabase": {"metabase", "starrocks-bi", "metabase-identity", "metabase-web", "openmetadata-ingest"},
        "metabase-db": {"metabase"},
        "metabase-sync": {"metabase", "metabase-identity", "metabase-egress"},
    }
    assert COMPOSE["networks"]["metabase"] == {"name": "lakehouse-local_metabase", "driver": "bridge", "internal": True}
    assert COMPOSE["networks"]["metabase-egress"] == {"name": "lakehouse-local_metabase-egress", "driver": "bridge"}
    # Docker publishes no port of a container on internal networks only: metabase-web carries the
    # published port, with outbound NAT off so Metabase still has no way out.
    assert COMPOSE["networks"]["metabase-web"] == {
        "name": "lakehouse-local_metabase-web", "driver": "bridge",
        "driver_opts": {"com.docker.network.bridge.enable_ip_masquerade": "false"}}
    # starrocks-bi (StarRocks) and metabase-identity (core) belong to the modules that own the FE, LDAP and Keycloak.
    assert "starrocks-bi" not in COMPOSE["networks"] and "metabase-identity" not in COMPOSE["networks"]


def test_secrets_come_from_files_and_never_from_compose():
    metabase = SERVICES["metabase"]
    assert metabase["environment"]["MB_DB_PASS_FILE"] == "/run/secrets/metabase_db_password"
    assert metabase["env_file"] == [{"path": "./.runtime/container-mounts/metabase.env", "required": False}]
    assert SERVICES["metabase-db"]["environment"]["POSTGRES_PASSWORD_FILE"] == "/run/secrets/metabase_db_password"
    for name, service in SERVICES.items():
        for value in (service.get("environment") or {}).values():
            assert not re.search(r"(?i)(password|secret|key)=", str(value)), name
        for volume in service.get("volumes", []):
            if volume.startswith("./.runtime/"):
                assert volume.endswith(":ro") and "/credentials/" not in volume, volume
    assert {"./.runtime/container-mounts/metabase-api-key:/run/secrets/metabase_api_key:ro",
            "./.runtime/container-mounts/metabase-sync-client-secret:/run/secrets/metabase_sync_client_secret:ro"} <= set(SERVICES["metabase-sync"]["volumes"])


def test_privacy_and_update_settings():
    env = SERVICES["metabase"]["environment"]
    assert env["MB_CHECK_FOR_UPDATES"] == "false" and env["MB_ANON_TRACKING_ENABLED"] == "false"
    assert env["MB_LOAD_SAMPLE_CONTENT"] == "false"  # no sample SQLite database open to native SQL
    assert env["MB_PLUGINS_DIR"] == "/plugins" and env["MB_DB_TYPE"] == "postgres"


def test_volumes_and_env_example():
    assert COMPOSE["volumes"] == {"metabase-db-data": {"name": "lakehouse-local_metabase-db-data"},
                                  "metabase-models-cache": {"name": "lakehouse-local_metabase-models-cache"}}
    assert "METABASE_HOST_PORT=3000" in (ROOT / ".env.example").read_text()


# prepare-metabase.py


def _prepare(monkeypatch, tmp_path):
    spec = importlib.util.spec_from_file_location("prepare_metabase", ROOT / "scripts/setup/prepare-metabase.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    runtime_spec = importlib.util.spec_from_file_location("prepare_runtime_mb", ROOT / "scripts/setup/prepare-runtime.py")
    runtime = importlib.util.module_from_spec(runtime_spec)
    runtime_spec.loader.exec_module(runtime)
    credentials, mounts = tmp_path / "credentials", tmp_path / "container-mounts"
    for target in (module, runtime):
        monkeypatch.setattr(target, "CREDENTIALS", credentials)
        monkeypatch.setattr(target, "CONTAINER_MOUNTS", mounts)
    monkeypatch.setattr(module, "ENV_FILE", mounts / "metabase.env")
    monkeypatch.setattr(module, "ROOT", tmp_path)
    monkeypatch.setattr(module, "_load", lambda *_: runtime)
    monkeypatch.setattr(module, "bi_password_files", lambda: ["starrocks-default-bi-password", "starrocks-default-bi-uat-password"])
    return module, credentials, mounts


def test_prepare_creates_private_secrets_once_and_never_prints_them(monkeypatch, tmp_path, capsys):
    module, credentials, mounts = _prepare(monkeypatch, tmp_path)
    credentials.mkdir(parents=True)
    for name in module.REQUIRED:
        (credentials / name).write_text("ab12\n")
    assert module.main() == 0
    first = {path.name: path.read_text() for path in credentials.iterdir()}
    assert {"metabase-encryption-key", "metabase-db-password", "metabase-admin-password", "metabase-sync-client-secret",
            "starrocks-default-bi-password", "starrocks-default-bi-uat-password"} <= set(first)
    assert all(stat.S_IMODE((credentials / name).stat().st_mode) == 0o600 for name in first if name not in module.REQUIRED)
    env = (mounts / "metabase.env").read_text()
    assert f"MB_ENCRYPTION_SECRET_KEY='{first['metabase-encryption-key'].strip()}'" in env
    assert stat.S_IMODE((mounts / "metabase.env").stat().st_mode) == 0o600
    assert (mounts / "metabase-db-password").read_text() == first["metabase-db-password"]
    out = capsys.readouterr().out
    assert "written" in out and not any(value.strip() in out for value in first.values())
    assert module.main() == 0 and "unchanged" in capsys.readouterr().out
    assert {path.name: path.read_text() for path in credentials.iterdir()} == first


def test_prepare_refuses_without_the_core_secrets(monkeypatch, tmp_path, capsys):
    module, _, _ = _prepare(monkeypatch, tmp_path)
    assert module.main() == 1
    assert "ldap-metabase-password" in capsys.readouterr().err


# scripts/lakehouse.sh

LAKEHOUSE = (ROOT / "scripts/lakehouse.sh").read_text(encoding="utf-8")


def test_lakehouse_commands():
    assert 'METABASE_COMPOSE=("${COMPOSE[@]}" -f compose.metabase.yml --profile metabase)' in LAKEHOUSE
    for command in ("  start-metabase) start_metabase ;;", "  metabase-status)", "  stop-metabase)"):
        assert command in LAKEHOUSE
    assert "start-metabase|metabase-status [--sync-now]|stop-metabase" in LAKEHOUSE
    assert '"${METABASE_COMPOSE[@]}" exec -T metabase-sync python -m metabase_sync --once' in LAKEHOUSE


def test_start_metabase_follows_the_designed_order():
    """C4: checks, secrets, identities, StarRocks roles and users, Metabase, bootstrap, first sync, the sync service."""
    start = LAKEHOUSE[LAKEHOUSE.index("start_metabase() {"):LAKEHOUSE.index("stop_metabase() {")]
    steps = ['"$STARROCKS_ENABLED" != true', "for service in ldap keycloak starrocks-fe; do",
             "python3 scripts/setup/prepare-runtime.py", "python3 scripts/setup/prepare-metabase.py || return 2",
             '"${COMPOSE[@]}" up -d ldap keycloak starrocks-fe',
             "--metabase-sync-secret-file .runtime/credentials/metabase-sync-client-secret",
             "python3 infra/starrocks/bootstrap-starrocks.py --skip-smoke",
             "python3 infra/starrocks/reconcile-starrocks-users.py --create-bi",
             '"${METABASE_COMPOSE[@]}" up --build -d metabase-db metabase',
             "wait_for_metabase_services metabase-db metabase",
             "python3 infra/metabase/bootstrap-metabase.py",
             '"${METABASE_COMPOSE[@]}" run --rm --no-deps metabase-sync python -m metabase_sync --once',
             '"${METABASE_COMPOSE[@]}" up -d --no-deps metabase-sync']
    positions = [start.index(step) for step in steps]
    assert positions == sorted(positions)


def test_stop_stops_the_module_before_starrocks_keycloak_and_ldap():
    stop = LAKEHOUSE[LAKEHOUSE.index("  stop)\n"):]
    assert stop.index("stop_metabase") < stop.index("stop starrocks-be starrocks-fe") < stop.index("keycloak polaris rustfs ldap")
    assert 'stop metabase-sync metabase metabase-db' in LAKEHOUSE


def test_start_never_starts_the_module():
    start = LAKEHOUSE[LAKEHOUSE.index("start_stack() {"):LAKEHOUSE.index("prepare_airflow_environment() {")]
    assert "metabase" not in start.lower()


def test_status_reads_the_sync_state_without_starting_anything():
    status = LAKEHOUSE[LAKEHOUSE.index("show_metabase_status() {"):LAKEHOUSE.index("wait_for_metabase_services() {")]
    assert "--network none -v lakehouse-local_metabase-models-cache:/state:ro" in status
    assert "python3 scripts/operations/metabase-sync-status.py" in status


def test_status_formatter(tmp_path):
    spec = importlib.util.spec_from_file_location("metabase_sync_status", ROOT / "scripts/operations/metabase-sync-status.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.render({}) == "Metabase sync: no cycle has run yet."
    text = module.render({"last_cycle": {"result": "partial", "started": "s", "finished": "f",
                                         "connections": {"audit (prod)": {"created": 1, "updated": 2, "archived": 0, "skipped": 3}},
                                         "skips": [{"scope": "audit (prod)", "key": f"k{i}", "reason": "r"} for i in range(15)],
                                         "skipped_total": 15, "errors": ["e1"]}})
    assert "last cycle partial" in text and "created 1, updated 2, archived 0, skipped 3" in text
    assert "Skipped (15; first 10)" in text and "k9" in text and "k10" not in text and "e1" in text


def test_compose_module_parses_with_the_other_modules():
    import shutil
    import subprocess

    if shutil.which("docker") is None:
        import pytest
        pytest.skip("docker is not available")
    result = subprocess.run(["docker", "compose", "-f", "compose.core.yml", "-f", "compose.starrocks.yml", "-f", "compose.metabase.yml",
                             "--profile", "metabase", "config", "--quiet"], cwd=ROOT, capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr[-500:]
