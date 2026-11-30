"""Airflow audit exposure (intent 20261130-airflow-audit-exposure, F2 to F9, AR-1 to AR-16): the export SQL,
pg_hba, TLS start, Compose wiring, secrets, start-airflow order and product sources."""

import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
AIRFLOW_DIR = ROOT / "infra/airflow"
SQL = (AIRFLOW_DIR / "audit-export.sql").read_text()
DROP_SQL = (AIRFLOW_DIR / "audit-export-drop.sql").read_text()
INIT = (AIRFLOW_DIR / "audit-export-init.sh").read_text()
ENTRYPOINT = (AIRFLOW_DIR / "airflow-postgres-entrypoint.sh").read_text()
LAKEHOUSE = (ROOT / "scripts/lakehouse.sh").read_text()
CORE = yaml.safe_load((ROOT / "compose.core.yml").read_text())
AIRFLOW = yaml.safe_load((ROOT / "compose.airflow.yml").read_text())
STARROCKS = yaml.safe_load((ROOT / "compose.starrocks.yml").read_text())
UTC = "AT TIME ZONE 'UTC'"

# The contract AD-1 of the audit product's intent 20261130-airflow-job-audit: view → (source, columns).
TASK_COLUMNS = [
    "dag_id", "run_id", "task_id", "map_index", "try_number", "max_tries", "state", "start_date", "end_date", "duration",
    "operator", "custom_operator_name", "task_display_name", "pool", "queue", "priority_weight", "hostname", "executor",
    "queued_dttm", "scheduled_dttm", "retry_reason", "updated_at", "updated_at_ms",
]
CONTRACT = {
    "airflow_dag_runs": ("public.dag_run", [
        "id", "dag_id", "run_id", "run_type", "triggered_by", "triggering_user_name", "state", "queued_at", "start_date", "end_date",
        "logical_date", "run_after", "data_interval_start", "data_interval_end", "conf", "bundle_version", "clear_number",
        "backfill_id", "created_at", "updated_at", "updated_at_ms",
    ]),
    "airflow_task_instances": ("public.task_instance", ["id", *TASK_COLUMNS]),
    "airflow_task_instance_history": ("public.task_instance_history", ["task_instance_id", *TASK_COLUMNS]),
    "airflow_log": ("public.log", [
        "id", "dttm", "dttm_ms", "dag_id", "task_id", "map_index", "run_id", "try_number", "logical_date", "event", "owner",
        "owner_display_name", "extra",
    ]),
}
TIMESTAMPS = {
    "queued_at", "start_date", "end_date", "logical_date", "run_after", "data_interval_start", "data_interval_end", "created_at",
    "updated_at", "queued_dttm", "scheduled_dttm", "dttm",
}
# jsonb and uuid columns, exposed as text.
TEXT_CASTS = {("airflow_dag_runs", "conf"), ("airflow_task_instances", "id"), ("airflow_task_instance_history", "task_instance_id")}
EXCLUDED = ("executor_config", "context_carrier", "span_status", "next_kwargs", "next_method", "trigger_id", "trigger_timeout", "pid",
            "unixname", "queued_by_job_id", "external_executor_id", "dag_version_id", "creating_job_id", "scheduled_by_job_id")


def view_body(name):
    match = re.search(rf"CREATE VIEW audit_export\.{name} AS\nSELECT\n(.*?)\nFROM (\S+) AS \w+;", SQL, re.S)
    assert match, name
    return [line.strip().rstrip(",") for line in match.group(1).splitlines()], match.group(2)


def output_name(expression):
    alias = re.search(r"\bAS (\w+)$", expression)
    return alias.group(1) if alias else expression.split(".", 1)[1]


# --- Views (F3, AR-1 to AR-3) ---------------------------------------------------------------


@pytest.mark.parametrize("name", sorted(CONTRACT))
def test_each_view_exposes_exactly_the_contract_columns_in_order(name):
    expressions, source = view_body(name)
    assert source == CONTRACT[name][0]
    assert [output_name(e) for e in expressions] == CONTRACT[name][1]


@pytest.mark.parametrize("name", sorted(CONTRACT))
def test_types_are_mapped_for_the_product(name):
    for expression in view_body(name)[0]:
        column = output_name(expression)
        if column in TIMESTAMPS:
            assert expression.endswith(f"{UTC} AS {column}"), expression
        elif column.endswith("_ms"):
            source = column[: -len("_ms")]
            assert re.fullmatch(rf"\(extract\(epoch FROM \w\.{source}\) \* 1000\)::bigint AS {column}", expression), expression
        elif (name, column) in TEXT_CASTS:
            assert re.fullmatch(rf"\w\.{column}::text AS {column}", expression), expression
        else:
            assert re.fullmatch(rf"\w\.{column}", expression), expression


def test_no_internal_or_binary_column_and_no_row_filter():
    body = SQL[SQL.index("CREATE VIEW"):SQL.index("-- Reader: the four views.")]
    for column in EXCLUDED:
        assert not re.search(rf"\.{column}\b", body), column
    assert "WHERE" not in body  # every row, every product (FD Q1:A)


def test_apply_is_one_transaction_and_recreates_the_views():
    assert SQL.index("BEGIN;") < SQL.index("CREATE SCHEMA IF NOT EXISTS audit_export AUTHORIZATION airflow;") < SQL.index("COMMIT;")
    for name in CONTRACT:
        assert SQL.index(f"DROP VIEW IF EXISTS audit_export.{name};") < SQL.index(f"CREATE VIEW audit_export.{name} AS")
    assert "\\set ON_ERROR_STOP on" in SQL and "REVOKE ALL ON SCHEMA audit_export FROM PUBLIC;" in SQL


def test_the_reader_gets_the_four_views_and_nothing_else():
    """AR-5."""
    assert "ALTER ROLE airflow_audit_reader WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS CONNECTION LIMIT 5 PASSWORD :'reader_password';" in SQL
    assert "ALTER ROLE airflow_audit_reader SET default_transaction_read_only = on;" in SQL
    for revoke in ("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM airflow_audit_reader;", "REVOKE ALL ON SCHEMA public FROM airflow_audit_reader;",
                   "REVOKE CREATE ON SCHEMA public FROM airflow_audit_reader;"):
        assert revoke in SQL
    grants = re.findall(r"^GRANT .*;$", SQL, re.M)
    assert grants == [
        "GRANT CONNECT ON DATABASE airflow TO airflow_audit_reader;",
        "GRANT USAGE ON SCHEMA audit_export TO airflow_audit_reader;",
        "GRANT SELECT ON " + ", ".join(f"audit_export.{name}" for name in CONTRACT) + " TO airflow_audit_reader;",
    ]


def test_the_password_comes_from_a_secret_file_and_is_never_logged():
    """AR-10."""
    assert "\\set reader_password `cat /run/secrets/airflow_audit_reader_password`" in SQL
    assert SQL.index("SET log_statement = 'none';") < SQL.index("BEGIN;")
    # The script never reads a secret itself: psql reads the pgpass and the SQL file reads the password.
    assert "/run/secrets" not in INIT and "PGPASSWORD" not in INIT and "PGPASSFILE=/run/airflow/pgpass" in INIT


def test_drop_removes_only_the_export_schema():
    """AR-4."""
    statements = [line for line in DROP_SQL.splitlines() if line and not line.startswith(("--", "\\", "SET ", "SELECT "))]
    assert statements == ["DROP SCHEMA IF EXISTS audit_export CASCADE;"]
    assert "ROLE" not in DROP_SQL.replace("airflow_audit_reader", "") and "public." not in DROP_SQL


def test_the_one_shot_takes_a_mode_and_waits_for_the_tables_only_when_applying():
    assert re.search(r"drop\) sql=/opt/lakehouse/audit-export-drop\.sql", INIT) and re.search(r"apply\) sql=/opt/lakehouse/audit-export\.sql", INIT)
    assert "exit 2" in INIT and "exit 3" in INIT and 'if [ "$mode" = apply ]' in INIT
    for table in ("dag_run", "task_instance", "task_instance_history", "log"):
        assert f"to_regclass('public.{table}')" in INIT


# --- TLS and pg_hba (F2, AR-6, AR-7) -------------------------------------------------------


def test_pg_hba_admits_the_reader_only_over_tls_and_keeps_the_rest():
    rules = [line.split() for line in (AIRFLOW_DIR / "pg_hba.conf").read_text().splitlines() if line.strip() and not line.startswith("#")]
    assert rules[-3:] == [
        ["hostssl", "airflow", "airflow_audit_reader", "all", "scram-sha-256"],
        ["host", "all", "airflow_audit_reader", "all", "reject"],
        ["host", "all", "all", "all", "scram-sha-256"],
    ]
    assert all(rule[-1] == "trust" and (rule[0] == "local" or rule[-2] in ("127.0.0.1/32", "::1/128")) for rule in rules[:-3])


def test_airflow_postgres_starts_with_tls_and_the_repository_pg_hba():
    service = AIRFLOW["services"]["airflow-postgres"]
    assert service["entrypoint"] == ["/bin/sh", "/opt/lakehouse/airflow-postgres-entrypoint.sh"]
    assert set(service["volumes"]) >= {
        "./infra/airflow/airflow-postgres-entrypoint.sh:/opt/lakehouse/airflow-postgres-entrypoint.sh:ro",
        "./infra/airflow/pg_hba.conf:/opt/lakehouse/pg_hba.conf:ro",
        "./.runtime/credentials/airflow-db-server.crt:/run/secrets/airflow_db_server_crt:ro",
        "./.runtime/credentials/airflow-db-server-key.pem:/run/secrets/airflow_db_server_key:ro",
    }
    for setting in ("-c ssl=on", "-c ssl_min_protocol_version=TLSv1.2", "-c hba_file=/opt/lakehouse/pg_hba.conf"):
        assert setting in ENTRYPOINT
    assert 'chmod 600 "$tls_dir/server.key"' in ENTRYPOINT and "exec docker-entrypoint.sh postgres" in ENTRYPOINT
    assert "ports" not in service  # never published to the host (NFR-3)


# --- Network and Compose (F5, AR-11) -------------------------------------------------------


def test_the_network_is_internal_core_defined_and_has_exactly_three_members():
    assert CORE["networks"]["airflow-audit"] == {"name": "lakehouse-local_airflow-audit", "driver": "bridge", "internal": True}
    members = {
        name
        for compose in (CORE, AIRFLOW, STARROCKS)
        for name, service in compose["services"].items()
        if "airflow-audit" in (service.get("networks") or [])
    }
    assert members == {"airflow-postgres", "starrocks-fe", "starrocks-be"}
    assert "airflow-audit" not in AIRFLOW.get("networks", {})


def test_starrocks_mounts_the_airflow_ca_on_fe_and_be():
    for name in ("starrocks-fe", "starrocks-be"):
        assert "./.runtime/container-mounts/airflow-db-ca.crt:/run/certs/airflow-db-ca.crt:ro" in STARROCKS["services"][name]["volumes"]


def test_the_export_one_shot_mounts_current_files_and_secrets_only():
    service = AIRFLOW["services"]["airflow-audit-export-init"]
    assert service["image"] == AIRFLOW["services"]["airflow-postgres"]["image"]
    assert service["profiles"] == ["airflow-audit-export"] and service["restart"] == "no" and service["networks"] == ["airflow-internal"]
    assert set(service["volumes"]) == {
        "./infra/airflow/audit-export-init.sh:/opt/lakehouse/audit-export-init.sh:ro",
        "./infra/airflow/audit-export.sql:/opt/lakehouse/audit-export.sql:ro",
        "./infra/airflow/audit-export-drop.sql:/opt/lakehouse/audit-export-drop.sql:ro",
        "./.runtime/credentials/airflow-audit-pgpass:/run/airflow/pgpass:ro",
        "./.runtime/credentials/airflow-audit-reader-password:/run/secrets/airflow_audit_reader_password:ro",
    }
    assert "environment" not in service


# --- Secrets (F6) ---------------------------------------------------------------------------


def test_secrets_are_made_where_they_are_first_needed():
    runtime = (ROOT / "scripts/setup/prepare-runtime.py").read_text()
    assert 'read_or_create("airflow-audit-reader-password", secrets.token_hex(32))' in runtime
    assert '"prepare-airflow-db-certificates.py"' in runtime and '"prepare-polaris-db-certificates.py"' in runtime
    provision = (ROOT / "scripts/setup/provision-airflow-secrets.sh").read_text()
    helper = provision[provision.index("write_audit_export_pgpass() {"):]
    assert "airflow-postgres:5432:airflow:airflow:%s" in helper and 'chmod 600 "${temporary}"' in helper
    assert helper.index('chmod 600 "${temporary}"') < helper.index('mv -f "${temporary}" "${path}"')


# --- start-airflow and status (F9, AR-14) ---------------------------------------------------


def test_start_airflow_drops_before_the_migration_and_applies_after():
    start = LAKEHOUSE[LAKEHOUSE.index("start_airflow() {"):LAKEHOUSE.index('case "${1:-}" in')]
    order = [
        'python3 scripts/setup/prepare-runtime.py',
        'bash scripts/setup/provision-airflow-secrets.sh',
        '"${AIRFLOW_COMPOSE[@]}" up -d airflow-postgres',
        'wait_for_airflow_services airflow-postgres\n',
        'airflow_audit_export drop',
        '"${AIRFLOW_COMPOSE[@]}" up --build -d airflow-api-server',
        'wait_for_airflow_services airflow-postgres airflow-api-server',
        'airflow_audit_export apply',
        'bash scripts/verify/airflow-dags.sh',
    ]
    positions = [start.index(step) for step in order]
    assert positions == sorted(positions)


def test_export_failures_warn_and_continue():
    helper = LAKEHOUSE[LAKEHOUSE.index("airflow_audit_export() {"):LAKEHOUSE.index("show_airflow_audit_export_status() {")]
    assert '--profile airflow-audit-export run --rm airflow-audit-export-init "$mode"' in helper
    assert "WARNING: Airflow audit export" in helper and "exit" not in helper and "return 1" not in helper


def test_status_shows_the_catalogs_and_the_views():
    assert "python3 infra/starrocks/audit_catalogs.py --status" in LAKEHOUSE
    airflow_status = LAKEHOUSE[LAKEHOUSE.index("  airflow-status)"):LAKEHOUSE.index("  stop-airflow)")]
    assert "show_airflow_audit_export_status" in airflow_status
    assert "information_schema.views WHERE table_schema = 'audit_export'" in LAKEHOUSE


# --- Product sources (AR-13) ----------------------------------------------------------------


def test_the_audit_product_reads_the_source_and_analysts_dont():
    audit = yaml.safe_load((ROOT / "data-products/audit.yaml").read_text())
    assert audit["platform_sources"]["airflow_audit"] == {"owner": "read", "developer": "read", "analyst": "none", "writer": "read"}
    assert "#   airflow_audit: {owner: none, developer: none, analyst: none, writer: none}" in (ROOT / "infra/products/template.yaml").read_text()
