"""Polaris audit capture and export (intent 20261126-polaris-audit-capture, F1–F9, BR-1 to BR-17, BR-22, BR-23)."""

import importlib.util
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from hypothesis import given, settings, strategies as st

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "infra/polaris"))
import polaris_audit_events as events  # noqa: E402


def load(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


runtime = load("prepare_runtime_audit", "scripts/setup/prepare-runtime.py")
certificates = load("prepare_polaris_db_certificates", "scripts/setup/prepare-polaris-db-certificates.py")
CORE = yaml.safe_load((ROOT / "compose.core.yml").read_text())["services"]
STARROCKS = yaml.safe_load((ROOT / "compose.starrocks.yml").read_text())["services"]
EXPORT_SQL = (ROOT / "infra/polaris/audit-export.sql").read_text()
PURGE_SQL = (ROOT / "infra/polaris/audit-purge.sql").read_text()
LAKEHOUSE = (ROOT / "scripts/lakehouse.sh").read_text()


# --- Capture properties (F1, BR-1 to BR-3) --------------------------------------------------


def test_every_event_type_is_recorded_except_the_existence_checks():
    assert len(events.POLARIS_EVENT_TYPES) == len(set(events.POLARIS_EVENT_TYPES)) == 149
    assert set(events.POLARIS_EVENT_TYPES) - set(events.RECORDED_EVENT_TYPES) == {"BEFORE_CHECK_EXISTS_TABLE", "AFTER_CHECK_EXISTS_TABLE"}
    assert all(re.fullmatch(r"(BEFORE|AFTER)_[A-Z_]+", name) for name in events.POLARIS_EVENT_TYPES)
    assert {"AFTER_CREATE_TABLE", "AFTER_DROP_TABLE", "AFTER_RENAME_TABLE", "AFTER_UPDATE_TABLE", "BEFORE_LOAD_TABLE"} <= set(events.RECORDED_EVENT_TYPES)


def test_capture_properties():
    lines = dict(line.split("=", 1) for line in events.capture_properties().splitlines())
    assert lines["polaris.event-listener.types"] == "persistence-in-memory-buffer"
    assert lines["polaris.event-listener.persistence-in-memory-buffer.buffer-time"] == "5000ms"
    assert lines["polaris.event-listener.persistence-in-memory-buffer.enabled-event-types"].split(",") == list(events.RECORDED_EVENT_TYPES)
    assert not any("listener-config" in key for key in lines)
    assert lines["polaris.event-listener.denylisted-attributes"] == "config_response"
    assert lines["polaris.iceberg-metrics.reporting.type"] == "persisting"
    assert "polaris.event-listener.type" not in lines


def test_prepare_runtime_merges_the_capture_keys_and_removes_the_deprecated_one(tmp_path):
    path = tmp_path / "polaris-application.properties"
    path.write_text("polaris.persistence.type=relational-jdbc\npolaris.event-listener.type=persistence-in-memory-buffer\nother=1\n")
    for _ in range(2):  # idempotent
        runtime.merge_managed_properties(path, events.capture_properties(), removals=set(events.DEPRECATED_KEYS))
    text = path.read_text()
    assert text.startswith("polaris.persistence.type=relational-jdbc\nother=1\n")
    assert "polaris.event-listener.type=" not in text and text.count("polaris.event-listener.types=") == 1
    assert "polaris.iceberg-metrics.reporting.type=persisting" in text and oct(path.stat().st_mode & 0o777) == "0o600"


property_lines = st.lists(st.from_regex(r"[a-z][a-z.-]{0,20}=[A-Za-z0-9]{0,8}", fullmatch=True).filter(lambda line: not line.startswith("polaris.")), max_size=8, unique_by=lambda line: line.split("=")[0])


@settings(max_examples=60, deadline=None)
@given(property_lines)
def test_merge_keeps_unrelated_lines_in_order_and_is_idempotent(tmp_path_factory, lines):
    path = tmp_path_factory.mktemp("props") / "p.properties"
    path.write_text("\n".join(lines) + "\n")
    runtime.merge_managed_properties(path, events.capture_properties(), removals=set(events.DEPRECATED_KEYS))
    once = path.read_text()
    runtime.merge_managed_properties(path, events.capture_properties(), removals=set(events.DEPRECATED_KEYS))
    assert path.read_text() == once
    assert [line for line in once.splitlines() if line and not line.startswith("polaris.")] == lines


def test_prepare_runtime_creates_the_logins_and_the_certificates():
    text = (ROOT / "scripts/setup/prepare-runtime.py").read_text()
    assert 'read_or_create("polaris-audit-reader-password"' in text and 'read_or_create("polaris-audit-purge-password"' in text
    assert '("polaris-audit-purge-pgpass", purge_pgpass)' in text
    assert '"prepare-polaris-db-certificates.py"' in text


def test_the_workload_spark_session_reports_to_polaris():
    text = (ROOT / "infra/workload-python/python/lakehouse_spark.py").read_text()
    assert '"rest-metrics-reporting-enabled"' not in text.replace("# ", "")


# --- polaris-db TLS (F4, F5, BR-6 to BR-8) --------------------------------------------------


@pytest.fixture
def material(tmp_path, monkeypatch):
    if shutil.which("openssl") is None:
        pytest.skip("openssl not available")
    credentials, mounts = tmp_path / "credentials", tmp_path / "mounts"
    paths = {
        "CREDENTIALS": credentials, "MOUNTS": mounts,
        "CA_KEY": credentials / "polaris-db-ca-key.pem", "CA_CERT": mounts / "polaris-db-ca.crt",
        "SERVER_CERT": credentials / "polaris-db-server.crt", "SERVER_KEY": credentials / "polaris-db-server-key.pem",
    }
    for name, value in paths.items():
        monkeypatch.setattr(certificates, name, value)
    monkeypatch.setattr(certificates, "MATERIALS", (paths["CA_KEY"], paths["CA_CERT"], paths["SERVER_CERT"], paths["SERVER_KEY"]))
    monkeypatch.setattr(certificates, "PRIVATE", (paths["CA_KEY"], paths["SERVER_KEY"]))
    return paths


def test_certificates_are_created_once_then_validated(material):
    assert certificates.prepare() == "created"
    for name in ("CA_KEY", "SERVER_KEY"):
        assert stat.S_IMODE(material[name].stat().st_mode) == 0o600
    assert stat.S_IMODE(material["CA_CERT"].stat().st_mode) == 0o644
    san = subprocess.run(["openssl", "x509", "-in", str(material["SERVER_CERT"]), "-noout", "-ext", "subjectAltName"], capture_output=True, text=True).stdout
    assert "DNS:polaris-db" in san
    before = material["SERVER_CERT"].read_bytes()
    assert certificates.prepare() == "valid" and material["SERVER_CERT"].read_bytes() == before


def test_partial_or_unsafe_material_is_refused(material):
    certificates.prepare()
    material["SERVER_KEY"].chmod(0o644)
    with pytest.raises(RuntimeError, match="0600"):
        certificates.prepare()
    material["SERVER_KEY"].unlink()
    with pytest.raises(RuntimeError, match="incomplete"):
        certificates.prepare()


def test_a_certificate_close_to_expiry_is_renewed_from_the_same_ca(material, monkeypatch):
    certificates.prepare()
    ca = material["CA_CERT"].read_bytes()
    monkeypatch.setattr(certificates, "RENEW_SECONDS", 400 * 86400)
    assert certificates.prepare() == "renewed"
    assert material["CA_CERT"].read_bytes() == ca


def test_pg_hba_admits_the_audit_logins_only_over_tls_and_keeps_the_rest():
    rules = [line.split() for line in (ROOT / "infra/polaris/pg_hba.conf").read_text().splitlines() if line.strip() and not line.startswith("#")]
    assert rules[-1] == ["host", "all", "all", "all", "scram-sha-256"]
    reject = rules.index(["host", "all", "polaris_audit_reader,polaris_audit_purge", "all", "reject"])
    for login in ("polaris_audit_reader", "polaris_audit_purge"):
        assert rules.index(["hostssl", "polaris", login, "all", "scram-sha-256"]) < reject
    assert reject == len(rules) - 2
    assert not any(rule[0] == "hostssl" and rule[2] not in ("polaris_audit_reader", "polaris_audit_purge") for rule in rules)


def test_polaris_db_starts_with_tls_and_the_repository_pg_hba():
    service = CORE["polaris-db"]
    assert service["entrypoint"] == ["/bin/sh", "/opt/lakehouse/polaris-db-entrypoint.sh"]
    assert all(volume.endswith(":ro") for volume in service["volumes"] if not volume.startswith("polaris-db-data"))
    entrypoint = (ROOT / "infra/polaris/polaris-db-entrypoint.sh").read_text()
    for setting in ("-c ssl=on", "-c ssl_min_protocol_version=TLSv1.2", "-c hba_file=/opt/lakehouse/pg_hba.conf"):
        assert setting in entrypoint
    assert 'chmod 600 "$tls_dir/server.key"' in entrypoint and "exec docker-entrypoint.sh postgres" in entrypoint
    # Defined in core only, so core-only Compose commands (the reconciler's) never recreate it differently.
    assert service["networks"] == ["core", "polaris-audit"] and "polaris-db" not in STARROCKS
    assert "polaris-audit" in STARROCKS["starrocks-fe"]["networks"] and "polaris-audit" in STARROCKS["starrocks-be"]["networks"]
    network = yaml.safe_load((ROOT / "compose.core.yml").read_text())["networks"]["polaris-audit"]
    assert network == {"name": "lakehouse-local_polaris-audit", "driver": "bridge", "internal": True}


# --- Export (F6, BR-9 to BR-13, BR-17) ------------------------------------------------------


def statements(sql):
    return re.sub(r"--[^\n]*", "", sql)


def test_the_export_runs_in_one_transaction_and_never_logs_or_embeds_passwords():
    body = statements(EXPORT_SQL)
    assert body.index("BEGIN;") < body.index("CREATE VIEW") < body.index("COMMIT;")
    assert "SET log_statement = 'none';" in body and "SET log_min_error_statement = 'panic';" in body
    assert "\\set reader_password `cat /run/secrets/polaris_audit_reader_password`" in body
    assert "PASSWORD :'reader_password'" in body and "PASSWORD :'purge_password'" in body
    assert not re.search(r"PASSWORD\s+'", body)


def test_the_views_follow_the_contract():
    body = statements(EXPORT_SQL)
    views = dict(re.findall(r"CREATE VIEW audit_export\.(\w+) AS(.*?);\n", body, re.S))
    assert set(views) == {"polaris_events", "polaris_scan_reports", "polaris_commit_reports"}
    for name, definition in views.items():
        main = definition.rindex("SELECT")
        select = definition[main:definition.index("FROM polaris_schema.", main)]
        assert "realm_id" not in select, name
        assert definition.rstrip().endswith("realm_id = :'realm'"), name
        assert "::text AS" in select, name
    for name in ("polaris_scan_reports", "polaris_commit_reports"):
        for column in ("c.name AS catalog_name", "ns.path AS namespace_name", "t.name AS table_name", "r.report_id", "r.timestamp_ms", "r.principal_name"):
            assert column in views[name], (name, column)
    assert "e.catalog_id AS catalog_name" in views["polaris_events"]
    assert "r.filter_expression" in views["polaris_scan_reports"] and "r.operation" in views["polaris_commit_reports"]


def test_the_logins_get_only_their_grants():
    body = statements(EXPORT_SQL)
    for login in ("polaris_audit_reader", "polaris_audit_purge"):
        assert f"ALTER ROLE {login} WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS CONNECTION LIMIT 5" in body
    grants = re.findall(r"^GRANT .*?;$", body, re.M)
    assert grants == [
        "GRANT CONNECT ON DATABASE polaris TO polaris_audit_reader, polaris_audit_purge;",
        "GRANT USAGE ON SCHEMA audit_export TO polaris_audit_reader;",
        "GRANT SELECT ON audit_export.polaris_events, audit_export.polaris_scan_reports, audit_export.polaris_commit_reports TO polaris_audit_reader;",
        "GRANT USAGE ON SCHEMA polaris_schema TO polaris_audit_purge;",
        "GRANT SELECT, DELETE ON polaris_schema.events, polaris_schema.scan_metrics_report, polaris_schema.commit_metrics_report TO polaris_audit_purge;",
    ]
    assert "ALTER ROLE polaris_audit_reader SET default_transaction_read_only = on;" in body


def test_the_export_service_is_a_one_shot_profile_with_read_only_mounts():
    service = CORE["polaris-audit-export-init"]
    assert service["profiles"] == ["audit-export-init"] and service["restart"] == "no"
    assert all(volume.endswith(":ro") for volume in service["volumes"])
    assert service["image"] == CORE["polaris-db"]["image"]
    script = (ROOT / "infra/polaris/audit-export-init.sh").read_text()
    assert "exit 3" in script and "--set realm=lakehouse" in script and "-f /opt/lakehouse/audit-export.sql" in script


# --- Purge (F7, BR-14 to BR-16) -------------------------------------------------------------


def test_the_purge_deletes_only_old_rows_in_bounded_batches():
    body = statements(PURGE_SQL)
    assert "now() - make_interval(days => :retention_days)" in body
    assert "WHERE timestamp_ms < $1 LIMIT $2" in body
    assert "batches >= current_setting('purge.max_batches')::integer" in body
    assert re.findall(r"ARRAY\['events', 'scan_metrics_report', 'commit_metrics_report'\]", body)
    assert "'purge: events=' ||" in body


def test_the_purge_service_uses_tls_with_verification_and_reports_health():
    service = CORE["polaris-audit-purge"]
    assert service["environment"]["PURGE_RETENTION_DAYS"] == "30"
    assert service["environment"]["PURGE_INTERVAL_SECONDS"] == "${POLARIS_AUDIT_PURGE_INTERVAL_SECONDS:-3600}"
    assert all(volume.endswith(":ro") for volume in service["volumes"])
    assert "purge-last-success" in service["healthcheck"]["test"][-1] and service["restart"] == "unless-stopped"
    script = (ROOT / "infra/polaris/audit-purge.sh").read_text()
    assert "PGSSLMODE=verify-full PGSSLROOTCERT=/run/certs/polaris-db-ca.crt" in script
    assert "--set batch_size=10000 --set max_batches=100" in script
    assert "trap 'echo \"Polaris audit purge stopping\"; exit 0' TERM INT" in script and 'sleep "$interval" &\n  wait $!' in script


# --- Start, stop, status (F2, F9, BR-4, BR-22) ----------------------------------------------


def test_start_recreates_polaris_on_a_changed_configuration_and_warns_on_export_failure():
    start = LAKEHOUSE[LAKEHOUSE.index("start_stack() {"):LAKEHOUSE.index("prepare_airflow_environment() {")]
    assert start.index("wait_for_services keycloak polaris") < start.index("restart_polaris_if_changed") < start.index("setup_polaris_audit_export")
    assert start.index("setup_polaris_audit_export") < start.index('up -d "${STARROCKS_SERVICES[@]}"')
    helper = LAKEHOUSE[LAKEHOUSE.index("setup_polaris_audit_export() {"):LAKEHOUSE.index("start_stack() {")]
    assert "WARNING: Polaris audit export failed" in helper and "up -d polaris-audit-purge" in helper
    restart = LAKEHOUSE[LAKEHOUSE.index("restart_polaris_if_changed() {"):LAKEHOUSE.index("setup_polaris_audit_export() {")]
    assert "--force-recreate polaris" in restart and "polaris-properties.sha256" in restart
    airflow = LAKEHOUSE[LAKEHOUSE.index("start_airflow() {"):]
    assert "restart_polaris_if_changed" in airflow
    assert 'printf \'%-16s %s\\n\' "audit-purge"' in LAKEHOUSE and "polaris_audit_catalog.py --status" in LAKEHOUSE
