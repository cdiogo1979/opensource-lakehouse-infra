"""Airflow run hygiene (intent 20261130-airflow-run-hygiene, FR-1 to FR-4): heartbeat timeout, kept task logs and
their cleanup, leftover run container visibility, and the storage credential refusal count."""

import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
AIRFLOW = yaml.safe_load((ROOT / "compose.airflow.yml").read_text())
LAKEHOUSE = (ROOT / "scripts/lakehouse.sh").read_text()
CLEANUP = ROOT / "infra/airflow/airflow-log-cleanup.sh"
LOG_SERVICES = ("airflow-scheduler", "airflow-api-server", "airflow-dag-processor", "airflow-triggerer")


def test_the_heartbeat_timeout_is_thirty_minutes_for_every_airflow_component():
    for name in (*LOG_SERVICES, "airflow-init"):
        assert AIRFLOW["services"][name]["environment"]["AIRFLOW__SCHEDULER__TASK_INSTANCE_HEARTBEAT_TIMEOUT"] == "1800", name


def test_task_logs_live_on_a_named_volume_shared_by_the_airflow_components():
    assert AIRFLOW["volumes"]["airflow-logs"] == {"name": "lakehouse-local_airflow-logs"}
    for name in LOG_SERVICES:
        assert "airflow-logs:/opt/airflow/logs" in AIRFLOW["services"][name]["volumes"], name


def test_the_cleanup_service_has_only_the_logs_volume():
    service = AIRFLOW["services"]["airflow-log-cleanup"]
    assert service["image"] == "local/lakehouse-airflow:3.3.2" and service["profiles"] == ["airflow"]
    assert service["network_mode"] == "none" and "secrets" not in service and "ports" not in service
    assert service["volumes"] == ["airflow-logs:/opt/airflow/logs", "./infra/airflow/airflow-log-cleanup.sh:/opt/lakehouse/airflow-log-cleanup.sh:ro"]
    assert service["environment"] == {"LOG_RETENTION_DAYS": "30", "LOG_CLEANUP_INTERVAL_SECONDS": "86400"}


def test_the_cleanup_deletes_only_old_files_then_empty_directories(tmp_path):
    root = tmp_path / "logs"
    (root / "dag_id=a/run_id=old").mkdir(parents=True)
    (root / "dag_id=a/run_id=new").mkdir(parents=True)
    old, new = root / "dag_id=a/run_id=old/attempt=1.log", root / "dag_id=a/run_id=new/attempt=1.log"
    old.write_text("x")
    new.write_text("y")
    subprocess.run(["touch", "-t", "202601010000", str(old)], check=True)
    script = CLEANUP.read_text().replace("root=/opt/airflow/logs", f"root={root}").replace('sleep "$interval"', "exit 0")
    result = subprocess.run(["bash", "-c", script], capture_output=True, text=True, env={"PATH": "/usr/bin:/bin", "LOG_RETENTION_DAYS": "30"}, check=True)
    assert "1 file(s) older than 30 days deleted" in result.stdout
    assert not old.exists() and not old.parent.exists() and new.exists()


def test_the_cleanup_refuses_non_numeric_settings():
    result = subprocess.run(["bash", str(CLEANUP)], capture_output=True, text=True, env={"PATH": "/usr/bin:/bin", "LOG_RETENTION_DAYS": "30; rm -rf /"})
    assert result.returncode == 2 and "whole numbers" in result.stderr


def test_start_and_stop_airflow_include_the_cleanup_service():
    assert "airflow-log-cleanup)" in LAKEHOUSE.split("AIRFLOW_SERVICES=(", 1)[1].split("\n", 1)[0]
    assert "airflow-triggerer airflow-token-broker airflow-log-cleanup\n" in LAKEHOUSE


def test_airflow_status_counts_run_containers_and_old_ones():
    section = LAKEHOUSE[LAKEHOUSE.index("show_airflow_run_containers() {"):LAKEHOUSE.index("show_airflow_audit_export_status() {")]
    assert "--filter label=lakehouse-local.role=airflow-spark-run" in section and "docker inspect --format '{{.Created}}'" in section
    assert "d.timedelta(hours=24)" in section and '"spark-run-containers"' in section
    assert "show_airflow_run_containers" in LAKEHOUSE[LAKEHOUSE.index("  airflow-status)"):LAKEHOUSE.index("  stop-airflow)")]


def test_status_counts_storage_credential_refusals_only_once_each():
    line = next(line for line in LAKEHOUSE.splitlines() if "refusals=" in line)
    assert "docker logs --since 1h lakehouse-local-rustfs-1" in line and "grep -cE" in line
    pattern = line.split("grep -cE '", 1)[1].split("'", 1)[0]
    sample = (
        '{"level":"ERROR","error":"S3Error { code: ExpiredToken, message: \\"The provided token has expired.\\", .. }"}\n'
        '{"level":"ERROR","message":"failed to prepare","err":"S3Error(Inner { code: ExpiredToken, message: Some(\\"x\\") })"}\n'
        '{"level":"ERROR","error":"S3Error { code: InvalidAccessKeyId, message: \\"The Access Key Id you provided does not exist\\" }"}\n'
        '{"level":"ERROR","error":"S3Error { code: NoSuchKey, message: \\"x\\" }"}\n'
    )
    count = subprocess.run(["grep", "-cE", pattern], input=sample, capture_output=True, text=True).stdout.strip()
    assert count == "2"
