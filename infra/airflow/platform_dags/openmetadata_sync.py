"""Platform DAG ``platform-openmetadata_sync`` (intent 20261217-openmetadata; C6, BR-8).

Each task runs one ``python -m lakehouse_openmetadata <task>`` in a one-off container of the
pinned OpenMetadata ingestion image, started through the scheduler's Docker socket. A container
gets only the secret files its task needs (BR-10.1), the product files and the runner package
read-only, and the networks it needs; it is limited to 1536 MiB, and the DAG runs one task at a
time (trial T-9). Exit 0: success; 3: skip (Metabase or LibreChat not running); other: failure. Logs are
redacted before they reach Airflow (BR-10.2).

The DAG is created paused; ``start-openmetadata`` unpauses it and ``stop-openmetadata`` pauses
it (BR-8.6). ``openmetadata-status --sync-now`` triggers a run.
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
import signal
from datetime import datetime, timedelta, timezone
from pathlib import Path

from airflow import DAG
from airflow.exceptions import AirflowException, AirflowSkipException
from airflow.providers.standard.operators.python import PythonOperator
from airflow.task.trigger_rule import TriggerRule

DAG_ID = "platform-openmetadata_sync"
IMAGE = os.environ.get(
    "LAKEHOUSE_OPENMETADATA_INGESTION_IMAGE",
    "docker.getcollate.io/openmetadata/ingestion:2.1.1@sha256:2aaf4e034268d3ba35fdc6996ee96b85c1ffc02c1ce9a1e6c94077148571212e",
)
DOCKER_URL = "unix:///var/run/docker.sock"
INGEST_NETWORK = "lakehouse-local_openmetadata-ingest"
IDENTITY_NETWORK = "lakehouse-local_openmetadata-identity"
# The LibreChat MCP servers, for task agents only (BR-A8); absent until LibreChat first starts.
LIBRECHAT_NETWORK = "lakehouse-local_librechat"
OPTIONAL_NETWORKS = frozenset({LIBRECHAT_NETWORK})
MEMORY_LIMIT = os.environ.get("LAKEHOUSE_OPENMETADATA_TASK_MEMORY", "1536m")
EXIT_SKIP = 3
ROLE_LABEL = "openmetadata-ingestion"
# Staged secret file (in .runtime/container-mounts/openmetadata) each task mounts.
TASK_SECRETS = {
    "starrocks_metadata": ("ingestion-bot-token", "starrocks-password"),
    "starrocks_lineage": ("ingestion-bot-token", "starrocks-password"),
    "starrocks_profiler": ("ingestion-bot-token", "starrocks-password"),
    "starrocks_samples": ("ingestion-bot-token", "starrocks-password"),
    "metabase": ("ingestion-bot-token", "metabase-api-key"),
    "airflow": ("ingestion-bot-token", "airflow-password"),
    "access": ("sync-bot-token", "keycloak-sync-secret"),
    "lineage": ("sync-bot-token", "starrocks-lineage-password"),
    "grants": ("sync-bot-token", "starrocks-grants-password"),
    "agents": ("sync-bot-token",),
}
LOGGER = logging.getLogger(__name__)


def container_name(task: str, environment: str | None, run_id: str) -> str:
    """``lakehouse-om-<task>[-<env>]-<sha256(run_id)[:12]>`` (BR-8.5)."""
    suffix = hashlib.sha256(run_id.encode("utf-8")).hexdigest()[:12]
    label = task.replace("_", "-") + (f"-{environment}" if environment else "")
    return f"lakehouse-om-{label}-{suffix}"


def command(task: str, environment: str | None) -> list[str]:
    return ["python", "-m", "lakehouse_openmetadata", task, *(["--environment", environment] if environment else [])]


def mounts(task: str, host_root: Path) -> dict[str, dict[str, str]]:
    """Host path -> container bind for one task: code and product files read-only, its secrets only."""
    staging = host_root / ".runtime" / "container-mounts"
    volumes = {
        str(host_root / "infra/openmetadata/lakehouse_openmetadata"): {"bind": "/opt/lakehouse/openmetadata/lakehouse_openmetadata", "mode": "ro"},
        str(host_root / "infra/products/data_products.py"): {"bind": "/opt/lakehouse/openmetadata/data_products.py", "mode": "ro"},
        str(host_root / "data-products"): {"bind": "/opt/lakehouse/data-products", "mode": "ro"},
    }
    if task.startswith("starrocks_") or task in ("lineage", "grants"):
        volumes[str(staging / "starrocks-ca.crt")] = {"bind": "/run/lakehouse/openmetadata/starrocks-ca.crt", "mode": "ro"}
    if task == "grants":  # the product files' grants come from the StarRocks bootstrap's model (BR-G5.1)
        volumes[str(host_root / "infra/starrocks")] = {"bind": "/opt/lakehouse/infra/starrocks", "mode": "ro"}
        # The directory, not the file: volumes are keyed by host path, and data_products.py is already
        # bound next to the package (a second bind of the same file replaced the first; 2026-12-18).
        volumes[str(host_root / "infra/products")] = {"bind": "/opt/lakehouse/infra/products", "mode": "ro"}
    if task == "agents":  # the agent, its MCP servers and models come from LibreChat's own file (BR-A1)
        volumes[str(host_root / "infra/librechat/librechat.yaml")] = {"bind": "/opt/lakehouse/librechat/librechat.yaml", "mode": "ro"}
    for name in TASK_SECRETS[task]:
        volumes[str(staging / "openmetadata" / name)] = {"bind": f"/run/secrets/openmetadata/{name}", "mode": "ro"}
    return volumes


def networks(task: str) -> list[str]:
    extra = {"access": [IDENTITY_NETWORK], "agents": [LIBRECHAT_NETWORK]}.get(task, [])
    return [INGEST_NETWORK, *extra]


def redact(output: bytes | str) -> str:
    try:
        from lakehouse_dags.redact import redact_spark_output
    except ImportError:  # the factory is always mounted in the scheduler; keep a strict fallback
        text = output.decode("utf-8", "replace") if isinstance(output, bytes) else output
        return re.sub(r"\beyJ[A-Za-z0-9_.-]+", "<redacted-jwt>", text)[-20000:]
    return redact_spark_output(output)


def run_task(task: str, environment: str | None = None, **context: object) -> None:
    import docker

    host_root_value = os.environ.get("LAKEHOUSE_HOST_ROOT", "")
    if not host_root_value or not Path(host_root_value).is_absolute():
        raise AirflowException("LAKEHOUSE_HOST_ROOT must be the repository's absolute host path.")
    run_id = str(context["run_id"])
    name = container_name(task, environment, run_id)
    client = docker.DockerClient(base_url=DOCKER_URL)
    container = None
    try:
        # One sync container at a time (BR-8.7): a task Airflow killed (heartbeat lost, timeout) leaves
        # its container running, and it then ran beside the next task in Build and Test. Every other
        # sync container is an orphan here, so remove it, with an earlier attempt of this task (BR-8.5).
        for orphan in client.containers.list(all=True, filters={"label": [f"lakehouse-local.role={ROLE_LABEL}", f"lakehouse-local.dag-id={DAG_ID}"]}):
            LOGGER.warning("Removing leftover sync container %s.", orphan.name)
            orphan.remove(force=True)
        try:
            client.containers.get(name).remove(force=True)
        except docker.errors.NotFound:
            pass
        wanted = networks(task)
        container = client.containers.create(
            image=IMAGE, entrypoint=command(task, environment), name=name, mem_limit=MEMORY_LIMIT,
            network=wanted[0], volumes=mounts(task, Path(host_root_value)), working_dir="/opt/lakehouse/openmetadata",
            environment={"PYTHONPATH": "/opt/lakehouse/openmetadata", "PYTHONDONTWRITEBYTECODE": "1"},
            labels={"lakehouse-local.role": ROLE_LABEL, "lakehouse-local.dag-id": DAG_ID, "lakehouse-local.run-id": run_id},
        )
        for network in wanted[1:]:
            try:
                client.networks.get(network).connect(container)
            except docker.errors.NotFound:
                if network not in OPTIONAL_NETWORKS:
                    raise
                # LibreChat never started: its servers can't answer, and the task skips (BR-A7).
                LOGGER.info("Network %s doesn't exist yet; %s runs without it.", network, task)
        previous = signal.getsignal(signal.SIGTERM)

        def stop_container(signum, frame):  # Airflow terminates the task: don't leave the container running
            try:
                container.remove(force=True)
            finally:
                signal.signal(signal.SIGTERM, previous)
                if callable(previous):
                    previous(signum, frame)
                else:
                    raise SystemExit(128 + signum)

        signal.signal(signal.SIGTERM, stop_container)
        container.start()
        status = container.wait(timeout=int(timedelta(hours=2).total_seconds()))
        code = int(status.get("StatusCode", 1))
        output = redact(container.logs(stdout=True, stderr=True) or b"")
        if code == EXIT_SKIP:
            reason = (output.strip().splitlines() or ["skipped"])[-1]
            LOGGER.info("%s skipped; sanitized output follows:\n%s", name, output)
            raise AirflowSkipException(reason[-300:])
        if code != 0:
            LOGGER.error("%s failed; sanitized output follows:\n%s", name, output)
            raise AirflowException(f"OpenMetadata task {task} exited with status {code}.")
        LOGGER.info("%s succeeded; sanitized output follows:\n%s", name, output)
    finally:
        if container is not None:
            try:
                container.remove(force=True)
            except docker.errors.DockerException:
                LOGGER.warning("Could not remove %s; the next attempt removes it.", name)
        client.close()


def _task(dag: DAG, task: str, environment: str | None = None, trigger_rule: str = TriggerRule.ALL_SUCCESS) -> PythonOperator:
    task_id = task + (f"_{environment}" if environment else "")
    return PythonOperator(task_id=task_id, python_callable=run_task, op_kwargs={"task": task, "environment": environment},
                          trigger_rule=trigger_rule, dag=dag)


with DAG(
    dag_id=DAG_ID,
    description="OpenMetadata: StarRocks, Metabase and Airflow metadata, access, data values, latest lineage, StarRocks access grants and the LibreChat data agent.",
    schedule="0 3 * * *",
    start_date=datetime(2026, 12, 1, tzinfo=timezone.utc),
    catchup=False,
    max_active_runs=1,
    max_active_tasks=1,  # one ingestion container at a time (trial T-9)
    is_paused_upon_creation=True,
    default_args={"retries": 1, "retry_delay": timedelta(minutes=5), "execution_timeout": timedelta(hours=2)},
    tags=["platform", "openmetadata"],
) as dag:
    metadata = [_task(dag, "starrocks_metadata", env) for env in ("prod", "uat")]
    airflow_task = _task(dag, "airflow")
    metabase = _task(dag, "metabase", trigger_rule=TriggerRule.ALL_DONE)
    access = _task(dag, "access", trigger_rule=TriggerRule.NONE_FAILED)
    view_lineage = [_task(dag, "starrocks_lineage", env) for env in ("prod", "uat")]
    lineage = _task(dag, "lineage")
    access_grants = _task(dag, "grants", trigger_rule=TriggerRule.NONE_FAILED)

    metadata >> metabase
    [*metadata, airflow_task, metabase] >> access
    for env_metadata, env_view_lineage in zip(metadata, view_lineage):
        env_metadata >> env_view_lineage
    for env in ("prod", "uat"):
        # Samples first: both read the tables changed since their latest profile (BR-2.6), which the
        # profiler then moves on. Data values only after the access sync succeeded (BR-5); the
        # profiler runs when sampling succeeded or had nothing to read.
        samples = _task(dag, "starrocks_samples", env)
        access >> samples >> _task(dag, "starrocks_profiler", env, trigger_rule=TriggerRule.NONE_FAILED)
    [*metadata, airflow_task] >> lineage
    # Live StarRocks grants on the product schemas and tables, once the catalog holds them (BR-G6.5).
    access >> access_grants
    # The LibreChat data agent, its MCP servers and models, linked to the data products (BR-A1).
    access >> _task(dag, "agents", trigger_rule=TriggerRule.NONE_FAILED)
