"""Build a product workflow's Airflow DAG and run its Spark tasks (BR-5 to BR-8; BR-A of workload-python).

Ported from the workload repository's ``dags/dag_factory.py``. Every task callable
is platform code: the scheduler, which holds the Docker socket and the broker
control token, imports no product repository module. Repository code runs only
inside the run's Spark container (the config check and the entry points).
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import ssl
import uuid
from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen

import docker
from airflow import DAG
from airflow.sdk import Param
from airflow.exceptions import AirflowException
from airflow.providers.standard.operators.python import PythonOperator
from airflow.task.trigger_rule import TriggerRule

from . import mv_deploy
from .identity import Identity
from .redact import redact_spark_output
from .spec import Workflow
from .task_args import PARAM as TASK_ARGS_PARAM, check_task_args, effective_args, task_values

CONTAINER_BUNDLE_ROOT = Path("/opt/lakehouse-bundle")
# Staged checkpoint keys (infra/rustfs/bootstrap-checkpoint-keys.py): the read-only folder
# mounted here, and the path where a run container receives its one key.
CHECKPOINT_KEYS_DIR = Path("/run/secrets/checkpoint-keys")
CHECKPOINT_KEY_TARGET = "/run/secrets/lakehouse-checkpoints"
# Spark lineage (intent 20261202-spark-openlineage-capture): staged keys in the scheduler, and where
# a run container gets its one write key (and its product's reader key, if any). Paths, not secrets.
LINEAGE_KEYS_DIR = Path("/run/secrets/lineage-keys")
LINEAGE_KEY_TARGET = "/run/secrets/lakehouse-lineage"
LINEAGE_READER_KEYS_DIR = Path("/run/secrets/lineage-reader-keys")
LINEAGE_READER_KEY_TARGET = "/run/secrets/lakehouse-lineage-readers"
LINEAGE_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,61}[a-z0-9]")
# StarRocks for workload code (lakehouse_starrocks.connect, AC-22): the CA path inside a run container.
STARROCKS_CA_TARGET = "/run/certs/starrocks-ca.crt"
# The shared workload Python environment in the Spark runtime image (infra/workload-python).
WORKLOAD_PYTHON = "/opt/lakehouse/venv/bin/python"
WORKLOAD_PYTHON_TOOL = "/opt/lakehouse/workload_python.py"
WORKLOAD_PYTHON_LOCK = "/opt/lakehouse/requirements.lock"
INSTALL_RETRIES = 2
INSTALL_RETRY_DELAY = timedelta(seconds=30)
LOGGER = logging.getLogger(__name__)
MV_DAG_NAME = "deploy_materialized_views"
MV_TASK_ID = "deploy_materialized_views"
# Runs inside the Spark container with the repository's own loader (BR-6).
VALIDATE_SNIPPET = (
    "import sys; sys.path.insert(0, '/opt/lakehouse-bundle/notebooks/common'); "
    "from config_loader import load_environment_config; "
    "load_environment_config(sys.argv[1], sys.argv[2], sys.argv[3])"
)


class LakehouseOperator(PythonOperator):
    """A PythonOperator that renders no templates.

    Workflow ``args`` are product-authored strings that end up in the Spark
    container's command line. With templating, ``{{ conn.<id>.password }}`` or
    ``{{ var.value.<key> }}`` would be rendered by the scheduler and handed to the
    product's code, so arguments are always passed exactly as written.
    """

    template_fields = ()
    template_ext = ()


class LakehouseSparkOperator(LakehouseOperator):
    """A submit task: when Airflow kills it, its ``spark-submit`` in the run container is killed too.

    Airflow only stops its own task process; the job it started with ``docker exec`` would keep
    running beside the retry (intent 20261202-spark-openlineage-capture, change after Build and Test).
    """

    def execute(self, context):
        container_name = _registered_container(context)
        self._lakehouse_kill_target = (self.op_kwargs.get("docker_url", ""), container_name, task_pid_file(f"{self.dag_id}.{self.task_id}"))
        return super().execute(context)

    def on_kill(self) -> None:
        target = getattr(self, "_lakehouse_kill_target", None)
        if target:
            _kill_task_group(*target)
        super().on_kill()


RUN_CONTAINER_ROLE = "airflow-spark-run"
# A run container older than this can't serve a live run: the broker's maximum run lifetime
# (AIRFLOW_BROKER_MAX_RUN_SECONDS, default 86400) caps every run's token renewals.
STALE_RUN_CONTAINER_AGE = timedelta(seconds=int(os.environ.get("AIRFLOW_BROKER_MAX_RUN_SECONDS", "86400")))


def stale_run_containers(containers: list[tuple[str, datetime | None]], now: datetime, max_age: timedelta = STALE_RUN_CONTAINER_AGE) -> list[str]:
    """Names of run containers created more than ``max_age`` before ``now`` (intent 20261130-airflow-run-hygiene, FR-2).

    Args:
        containers: ``(name, created)`` pairs; ``created`` is timezone-aware, or ``None`` when unknown.
        now: The current time, timezone-aware.
        max_age: The age past which a run container is a leftover.

    Returns:
        The leftover names, sorted. A container without a known creation time is kept.
    """
    return sorted(name for name, created in containers if created is not None and now - created > max_age)


def _created_at(container: object) -> datetime | None:
    """A Docker container's creation time (``attrs["Created"]``, RFC 3339 with nanoseconds), or ``None``."""
    text = str(getattr(container, "attrs", {}).get("Created") or "")
    match = re.fullmatch(r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(\.\d+)?(Z|[+-]\d{2}:\d{2})", text)
    if not match:
        return None
    zone = "+00:00" if match.group(3) == "Z" else match.group(3)
    return datetime.fromisoformat(match.group(1) + zone)


def _remove_stale_run_containers(client: object) -> None:
    """Remove leftover run containers of any DAG (FR-2): a run killed during ``stop_cluster`` leaves its container."""
    try:
        containers = client.containers.list(all=True, filters={"label": f"lakehouse-local.role={RUN_CONTAINER_ROLE}"})
        stale = set(stale_run_containers([(c.name, _created_at(c)) for c in containers], datetime.now(timezone.utc)))
    except Exception as error:  # noqa: BLE001 - cleanup must never fail the run (FR-2.2)
        LOGGER.warning("Leftover Spark run containers were not checked: %s", type(error).__name__)
        return
    for container in containers:
        if container.name not in stale:
            continue
        try:
            container.remove(force=True)
            LOGGER.info("Removed leftover Spark run container %s (older than %s).", container.name, STALE_RUN_CONTAINER_AGE)
        except Exception as error:  # noqa: BLE001 - another run may be removing it at the same time
            LOGGER.warning("Leftover Spark run container %s was not removed: %s", container.name, type(error).__name__)


def _container_name(dag_id: str, run_id: str) -> str:
    """A stable, Docker-safe container name for one DAG run."""
    safe_dag_id = re.sub(r"[^a-zA-Z0-9_.-]", "-", dag_id)
    run_suffix = hashlib.sha256(run_id.encode("utf-8")).hexdigest()[:12]
    return f"lakehouse-{safe_dag_id[:40]}-{run_suffix}"


def _docker_host_bundle_path(bundle_source: str) -> str:
    """Translate an Airflow-container bundle path to its Docker-host path."""
    host_root_value = os.environ.get("LAKEHOUSE_BUNDLE_HOST_ROOT")
    container_root_value = os.environ.get("LAKEHOUSE_BUNDLE_CONTAINER_ROOT")
    if not host_root_value or not container_root_value:
        raise AirflowException("LAKEHOUSE_BUNDLE_HOST_ROOT and LAKEHOUSE_BUNDLE_CONTAINER_ROOT must be configured.")
    host_root = Path(host_root_value)
    container_root = Path(container_root_value)
    if not host_root.is_absolute() or not container_root.is_absolute():
        raise AirflowException("Airflow bundle host and container roots must be absolute paths.")
    try:
        relative_bundle = Path(bundle_source).resolve().relative_to(container_root.resolve())
    except ValueError as error:
        raise AirflowException("The versioned DAG bundle path is outside LAKEHOUSE_BUNDLE_CONTAINER_ROOT.") from error
    return str(host_root / relative_bundle)


def _read_broker_control_token() -> str:
    """Read the scheduler-only broker control credential without logging it."""
    path = Path(os.environ.get("AIRFLOW_BROKER_CONTROL_TOKEN_FILE", "/run/secrets/airflow_broker_control_token"))
    try:
        token = path.read_text(encoding="utf-8").strip()
    except OSError as error:
        raise AirflowException("The broker control credential is unavailable.") from error
    if len(token) < 32:
        raise AirflowException("The broker control credential is invalid.")
    return token


def _broker_request(method: str, route: str, payload: Mapping[str, Any] | None, credential: str) -> dict[str, Any] | None:
    """Call the private broker over verified TLS; failures never echo response details."""
    base_url = os.environ.get("LAKEHOUSE_BROKER_URL", "https://airflow-token-broker:8443").rstrip("/")
    parsed = urlsplit(base_url)
    if (parsed.scheme, parsed.hostname, parsed.port) != ("https", "airflow-token-broker", 8443) or any(
        (parsed.path, parsed.query, parsed.fragment, parsed.username, parsed.password)
    ):
        raise AirflowException("The token broker endpoint is not the approved private HTTPS service.")
    ca_file = os.environ.get("LAKEHOUSE_BROKER_CA_FILE", "/run/certs/airflow-token-broker-ca.crt")
    try:
        context = ssl.create_default_context(cafile=ca_file)
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = Request(
            f"{base_url}{route}",
            data=body,
            headers={"Authorization": f"Bearer {credential}", "Accept": "application/json", "Content-Type": "application/json"},
            method=method,
        )
        with urlopen(request, context=context, timeout=5) as response:  # nosec B310 - scheme, host, and CA are pinned above.
            raw = response.read()
        return json.loads(raw) if raw else None
    except HTTPError as error:
        if error.code == 429:
            raise AirflowException(
                "The token broker refused the run: all its active-run slots are held (capacity_exhausted). "
                "Finished runs are released within AIRFLOW_BROKER_RECONCILE_SECONDS; list held slots with GET /v1/runs."
            ) from None
        raise AirflowException("The token broker request failed; sensitive response details were suppressed.") from None
    except (URLError, TimeoutError, OSError, ValueError):
        raise AirflowException("The token broker request failed; sensitive response details were suppressed.") from None


def _checkpoint_key_volume(product: str, environment: str, keys_dir: Path | None = None) -> dict[str, dict[str, str]]:
    """The run's one checkpoint key: the bucket of its product and environment, mounted read-only."""
    keys_dir = keys_dir or CHECKPOINT_KEYS_DIR
    host_value = os.environ.get("LAKEHOUSE_CHECKPOINT_KEYS_HOST_DIR", "")
    host_dir = Path(host_value)
    if not host_dir.is_absolute() or host_dir.name != "checkpoint-keys":
        raise AirflowException("LAKEHOUSE_CHECKPOINT_KEYS_HOST_DIR must be the absolute path of the staged checkpoint-keys folder.")
    try:
        index = json.loads((keys_dir / ".buckets.json").read_text(encoding="utf-8"))
        bucket = index[product][environment]
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise AirflowException(f"No staged checkpoint key bucket for {product} {environment}; run the product bootstrap.") from error
    if not isinstance(bucket, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]", bucket):
        raise AirflowException(f"The checkpoint key index holds an invalid bucket for {product} {environment}.")
    staged = keys_dir / bucket
    if staged.is_symlink() or not staged.is_file():
        raise AirflowException(f"The checkpoint key for {bucket} is missing or unsafe; run the product bootstrap.")
    return {str(host_dir / bucket): {"bind": f"{CHECKPOINT_KEY_TARGET}/{bucket}", "mode": "ro"}}


def _lineage_key_volumes(product: str, environment: str, keys_dir: Path | None = None, readers_dir: Path | None = None) -> dict[str, dict[str, str]]:
    """The run's lineage write key and its product's reader key, when staged (OL-1, OL-8).

    A missing key or host folder only means no lineage for this run: it never fails the run (OL-13).
    """
    volumes: dict[str, dict[str, str]] = {}
    if not (LINEAGE_NAME.fullmatch(product or "") and LINEAGE_NAME.fullmatch(environment or "")):
        return volumes
    for staged_dir, host_env, folder, name, target in (
        (keys_dir or LINEAGE_KEYS_DIR, "LAKEHOUSE_LINEAGE_KEYS_HOST_DIR", "lineage-keys", f"{product}-{environment}", LINEAGE_KEY_TARGET),
        (readers_dir or LINEAGE_READER_KEYS_DIR, "LAKEHOUSE_LINEAGE_READER_KEYS_HOST_DIR", "lineage-reader-keys", product, LINEAGE_READER_KEY_TARGET),
    ):
        host_dir = Path(os.environ.get(host_env, ""))
        staged = staged_dir / name
        if not host_dir.is_absolute() or host_dir.name != folder or staged.is_symlink() or not staged.is_file():
            if folder == "lineage-keys":
                LOGGER.warning("No staged lineage key for %s %s: this run records no lineage.", product, environment)
            continue
        volumes[str(host_dir / name)] = {"bind": f"{target}/{name}", "mode": "ro"}
    return volumes


def lineage_parent(dag_id: str, run_id: str, task_id: str, try_number: int, product: str, environment: str) -> dict[str, str]:
    """The OpenLineage parent of a task attempt's Spark run: namespace, job and a stable run UUID (OL-5)."""
    run_uuid = uuid.uuid5(uuid.NAMESPACE_URL, f"lakehouse:airflow:{dag_id}:{run_id}:{task_id}:{try_number}")
    return {
        "LAKEHOUSE_LINEAGE_RUN_ID": str(run_uuid),
        "LAKEHOUSE_LINEAGE_PARENT_NAMESPACE": f"lakehouse.{product}.{environment}",
        "LAKEHOUSE_LINEAGE_PARENT_NAME": f"{dag_id}.{task_id}",
        "LAKEHOUSE_LINEAGE_PARENT_RUN_ID": str(run_uuid),
    }


def _create_spark_container(
    image: str,
    network: str,
    data_network: str,
    docker_url: str,
    bundle_source: str,
    environment: str,
    product: str,
    aws_region: str,
    broker_ca_host_path: str,
    broker_ca_container_path: str,
    starrocks_ca_host_path: str = "",
    **context: object,
) -> dict[str, str]:
    """Check the run's ``task_args``, then register the run with the broker and start its Spark container with the bundle mounted read-only."""
    _check_run_task_args(**context)
    dag_id = context["dag"].dag_id
    container_name = _container_name(dag_id, str(context["run_id"]))
    docker_bundle_source = _docker_host_bundle_path(bundle_source)
    checkpoint_key = _checkpoint_key_volume(product, environment)
    lineage_keys = _lineage_key_volumes(product, environment)
    control_token = _read_broker_control_token()
    registration = _broker_request("POST", "/v1/runs", {"dag_id": dag_id, "run_id": str(context["run_id"])}, control_token)
    if not isinstance(registration, dict):
        raise AirflowException("The token broker returned an invalid registration response.")
    run_handle = registration.get("run_handle")
    capability = registration.get("renewal_capability")
    initial_token = registration.get("access_token")
    if not all(isinstance(value, str) and value for value in (run_handle, capability, initial_token)):
        raise AirflowException("The token broker returned an incomplete registration response.")

    volumes = {
        docker_bundle_source: {"bind": str(CONTAINER_BUNDLE_ROOT), "mode": "ro"},
        broker_ca_host_path: {"bind": broker_ca_container_path, "mode": "ro"},
        **checkpoint_key,
        **lineage_keys,
    }
    starrocks_environment = _starrocks_environment(product, starrocks_ca_host_path)
    if starrocks_environment:
        volumes[starrocks_ca_host_path] = {"bind": STARROCKS_CA_TARGET, "mode": "ro"}
    client = docker.DockerClient(base_url=docker_url)
    container = None
    try:
        _remove_stale_run_containers(client)
        try:
            client.containers.get(container_name).remove(force=True)
        except docker.errors.NotFound:
            pass
        container = client.containers.create(
            image=image,
            command=["sleep infinity"],
            nano_cpus=run_cpu_quota(),
            init=True,  # reaps the processes a killed task leaves behind
            name=container_name,
            network=network,
            entrypoint=["/bin/bash", "-lc"],
            labels={
                "lakehouse-local.role": RUN_CONTAINER_ROLE,
                "lakehouse-local.run-handle": run_handle,
                # What the container belongs to, for operators (FR-2); run ids are visible in Airflow.
                "lakehouse-local.dag-id": dag_id,
                "lakehouse-local.run-id": str(context["run_id"]),
            },
            environment={
                "AWS_REGION": aws_region,
                "AWS_DEFAULT_REGION": aws_region,
                "AWS_EC2_METADATA_DISABLED": "true",
                "LAKEHOUSE_TOKEN_PROVIDER": "airflow",  # nosec B105 - provider selector, not a credential.
                "LAKEHOUSE_INITIAL_ACCESS_TOKEN": initial_token,
                "LAKEHOUSE_TOKEN_BROKER_URL": os.environ.get("LAKEHOUSE_BROKER_URL", "https://airflow-token-broker:8443"),
                "LAKEHOUSE_TOKEN_BROKER_CA": broker_ca_container_path,
                "LAKEHOUSE_RUN_HANDLE": run_handle,
                "LAKEHOUSE_RUN_CAPABILITY": capability,
                "SPARK_CONTAINER_ROLE": "driver",
                "SPARK_MASTER_HOST": "spark",
                "LAKEHOUSE_ENVIRONMENT": environment,
                "LAKEHOUSE_PRODUCT": product,
                "PYTHONPATH": str(CONTAINER_BUNDLE_ROOT),
                **starrocks_environment,
            },
            volumes=volumes,
        )
        client.networks.get(data_network).connect(container)
        container.start()
        LOGGER.info("Started reusable Spark container %s for DAG run %s", container_name, context["run_id"])
        return {"container_name": container.name, "run_handle": run_handle}
    except Exception:
        if container is not None:
            try:
                container.remove(force=True)
            except docker.errors.DockerException:
                LOGGER.warning("Failed Spark container cleanup after startup error.")
        try:
            _broker_request("DELETE", f"/v1/runs/{quote(run_handle, safe='')}", None, control_token)
        except AirflowException:
            LOGGER.warning("Broker run revocation failed after Spark startup error; bounded expiry remains active.")
        raise
    finally:
        client.close()


def _registered_container(context: Mapping[str, Any]) -> str | None:
    """This DAG run's Spark container, as ``create_cluster`` registered it."""
    run_state = context["ti"].xcom_pull(task_ids="create_cluster")
    return run_state.get("container_name") if isinstance(run_state, dict) else None


def _run_in_container(command: list[str], label: str, docker_url: str, exec_environment: Mapping[str, str] | None = None, **context: object) -> None:
    """Run one command in this DAG run's Spark container; fail the task on a non-zero exit.

    ``exec_environment`` holds values for this command only (the lineage parent): never secrets.
    """
    container_name = _registered_container(context)
    if not container_name:
        raise AirflowException("The Spark container was not registered for this DAG run.")
    client = docker.DockerClient(base_url=docker_url)
    try:
        result = client.containers.get(container_name).exec_run(
            command, workdir=str(CONTAINER_BUNDLE_ROOT), demux=False, environment=dict(exec_environment) if exec_environment else None
        )
        output = redact_spark_output(result.output or b"")
        if result.exit_code != 0:
            LOGGER.error("%s failed; sanitized output follows:\n%s", label, output)
            raise AirflowException(f"{label} exited with status {result.exit_code}.")
        LOGGER.info("%s succeeded; sanitized output follows:\n%s", label, output)
    finally:
        client.close()


TASK_PID_DIR = "/tmp/lakehouse-tasks"  # nosec B108 - inside the DAG run's own Spark container
TASK_MARKER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,249}")
DEFAULT_RUN_CPUS = 2.0


def task_pid_file(marker: str) -> str:
    """Where a task's session id is kept in the run container (``<dag_id>.<task_id>``)."""
    if not TASK_MARKER.fullmatch(marker):
        raise AirflowException(f"Invalid task marker {marker!r}.")
    return f"{TASK_PID_DIR}/{marker}.pgid"


def task_group_command(command: list[str], pid_file: str) -> list[str]:
    """``command`` in its own session (``setsid``), the session id in ``pid_file`` while it runs (removed after)."""
    script = 'f="$1"; shift; mkdir -p "${f%/*}" && echo $$ > "$f" || exit 97; "$@"; status=$?; rm -f "$f"; exit $status'
    return ["setsid", "--wait", "/bin/bash", "-c", script, "lakehouse-task", pid_file, *command]


def kill_task_command(pid_file: str) -> list[str]:
    """Stop every process of the task's session in ``pid_file`` (TERM, then KILL after 5 s); nothing to do is not an error.

    The session, not the process group: PySpark's worker daemon moves to its own process group.
    """
    script = (
        'f="$1"; [ -f "$f" ] || exit 0; s="$(cat "$f")"; rm -f "$f"; case "$s" in ""|*[!0-9]*) exit 0;; esac; '
        'pkill -TERM -s "$s" 2>/dev/null || exit 0; for _ in 1 2 3 4 5; do sleep 1; pgrep -s "$s" >/dev/null || exit 0; done; '
        'pkill -KILL -s "$s" 2>/dev/null; exit 0'
    )
    return ["/bin/bash", "-c", script, "lakehouse-kill", pid_file]


def _kill_task_group(docker_url: str, container_name: str | None, pid_file: str) -> None:
    """Kill a task's ``spark-submit`` (and its Python processes) in the run container; never raises."""
    if not docker_url or not container_name:
        return
    try:
        client = docker.DockerClient(base_url=docker_url)
        try:
            result = client.containers.get(container_name).exec_run(kill_task_command(pid_file), demux=False)
            LOGGER.info("Stopped any running copy of this task in %s (status %s).", container_name, getattr(result, "exit_code", None))
        finally:
            client.close()
    except Exception as error:  # noqa: BLE001 - the kill is best effort; the container is removed at the end of the run
        LOGGER.warning("Could not stop this task's processes in %s: %s", container_name, type(error).__name__)


def run_cpu_quota(environ: Mapping[str, str] | None = None) -> int:
    """The run container's CPU limit in nano-CPUs: ``LAKEHOUSE_SPARK_RUN_CPUS`` (0.5 to 64, default 2).

    Spark's ``local[*]`` follows the container's CPU quota, so concurrent runs can't starve
    Airflow, Postgres and RustFS on the same machine.
    """
    text = (os.environ if environ is None else environ).get("LAKEHOUSE_SPARK_RUN_CPUS", "")
    try:
        cpus = float(text) if text else DEFAULT_RUN_CPUS
    except ValueError:
        cpus = DEFAULT_RUN_CPUS
    if not 0.5 <= cpus <= 64:
        cpus = DEFAULT_RUN_CPUS
    return int(cpus * 1_000_000_000)


def install_command() -> list[str]:
    """Install the product's optional root requirements.txt into the run container's venv, constrained by the lock."""
    return [
        WORKLOAD_PYTHON,
        WORKLOAD_PYTHON_TOOL,
        "install-extras",
        str(CONTAINER_BUNDLE_ROOT / "requirements.txt"),
        "--lock",
        WORKLOAD_PYTHON_LOCK,
    ]


def validate_command(environment: str, product: str) -> list[str]:
    return [WORKLOAD_PYTHON, "-c", VALIDATE_SNIPPET, environment, str(CONTAINER_BUNDLE_ROOT / "configs"), product]


def submit_command(entrypoint: str, environment: str, spark_master: str, args: tuple[str, ...] = (), lineage_key: str | None = None) -> list[str]:
    """``spark-submit`` for one task; ``args`` follow ``--`` and are never shell-interpreted (BR-7).

    With ``lineage_key`` (the mounted write key's path), the driver JVM gets it as
    ``aws.sharedCredentialsFile``, so only the OpenLineage transport in the driver uses it (OL-6).
    """
    lineage = ["--conf", f"spark.driver.extraJavaOptions=-Daws.sharedCredentialsFile={lineage_key}"] if lineage_key else []
    command = [
        "/opt/spark/bin/spark-submit",
        "--master",
        spark_master,
        *lineage,
        str(CONTAINER_BUNDLE_ROOT / "notebooks" / "workload" / entrypoint),
        "--environment",
        environment,
        "--config-dir",
        str(CONTAINER_BUNDLE_ROOT / "configs"),
    ]
    return command + ["--", *args] if args else command


def _install_requirements(docker_url: str, **context: object) -> None:
    _run_in_container(install_command(), "Product requirements install", docker_url, **context)


def _validate_environment(environment: str, product: str, docker_url: str, **context: object) -> None:
    _run_in_container(validate_command(environment, product), "Environment config check", docker_url, **context)


def _run_task_args(context: Mapping[str, Any]) -> Any:
    params = context.get("params")
    return params.get(TASK_ARGS_PARAM) if isinstance(params, Mapping) else None


def _check_run_task_args(**context: object) -> None:
    """Fail before anything starts when the run's ``task_args`` is invalid (Airflow doesn't check its content)."""
    task_names = [task_id.removeprefix("submit_") for task_id in getattr(context["dag"], "task_ids", ()) if task_id.startswith("submit_")]
    problems = check_task_args(_run_task_args(context), task_names)
    if problems:
        raise AirflowException("Invalid task_args for this run:\n" + "\n".join(problems))


def _submit_spark_job(entrypoint: str, environment: str, spark_master: str, args: list[str], docker_url: str, task_name: str = "", product: str = "", **context: object) -> None:
    values = task_values(_run_task_args(context), task_name)
    run_args = effective_args(args, values)
    LOGGER.info("Workflow arguments: %s", redact_spark_output(json.dumps(list(args))))
    if values:
        LOGGER.info("Effective arguments with this run's task_args: %s", redact_spark_output(json.dumps(run_args)))
    ti = context["ti"]
    task_id = getattr(ti, "task_id", None)
    # The task's full name for the job's own records (for example a bronze table's copy_task); not a secret.
    exec_environment = {"LAKEHOUSE_JOB_NAME": f"{context['dag'].dag_id}.{task_id}"} if task_id else {}
    lineage_key = None
    name = f"{product}-{environment}"
    staged = LINEAGE_KEYS_DIR / name
    if LINEAGE_NAME.fullmatch(product or "") and staged.is_file() and not staged.is_symlink():
        lineage_key = f"{LINEAGE_KEY_TARGET}/{name}"
        exec_environment.update(lineage_parent(context["dag"].dag_id, str(context["run_id"]), ti.task_id, int(getattr(ti, "try_number", 1) or 1), product, environment))
    command = submit_command(entrypoint, environment, spark_master, tuple(run_args), lineage_key)
    marker = exec_environment.get("LAKEHOUSE_JOB_NAME")
    if marker and TASK_MARKER.fullmatch(marker):
        pid_file = task_pid_file(marker)
        # A copy of this task left by a killed attempt would run beside this one (same checkpoint).
        _kill_task_group(docker_url, _registered_container(context), pid_file)
        command = task_group_command(command, pid_file)
    _run_in_container(command, f"Spark workload {entrypoint}", docker_url, exec_environment or None, **context)


def _stop_spark_container(docker_url: str, **context: object) -> None:
    """Remove this DAG run's Spark container and revoke its broker run, also after failures."""
    container_name = _container_name(context["dag"].dag_id, str(context["run_id"]))
    run_state = context["ti"].xcom_pull(task_ids="create_cluster") or {}
    run_handle = run_state.get("run_handle") if isinstance(run_state, dict) else None
    cleanup_errors = []
    client = docker.DockerClient(base_url=docker_url)
    try:
        try:
            container = client.containers.get(container_name)
        except docker.errors.NotFound:
            LOGGER.info("Spark container %s is already absent.", container_name)
        else:
            try:
                container.remove(force=True)
                LOGGER.info("Stopped and removed Spark container %s.", container_name)
            except docker.errors.DockerException:
                cleanup_errors.append("container")
    finally:
        client.close()
    if isinstance(run_handle, str) and run_handle:
        try:
            _broker_request("DELETE", f"/v1/runs/{quote(run_handle, safe='')}", None, _read_broker_control_token())
        except AirflowException:
            cleanup_errors.append("broker")
    if cleanup_errors:
        raise AirflowException("Airflow writer-run cleanup was incomplete; broker expiry remains the fallback.")


def _product_writer(product: str) -> str:
    """The product's writer username, from its product file (mounted in the scheduler)."""
    import data_products  # mounted next to lakehouse_dags in the scheduler

    return data_products.load_product(Path(os.environ.get("LAKEHOUSE_DATA_PRODUCTS_DIR", "/opt/airflow/data-products")) / f"{product}.yaml").writer_user.username


def _starrocks_environment(product: str, ca_host_path: str) -> dict[str, str]:
    """``LAKEHOUSE_STARROCKS_*`` for a run container (AC-22): empty when StarRocks is off or its CA isn't configured."""
    if os.environ.get("STARROCKS_ENABLED", "true").lower() == "false" or not Path(ca_host_path).is_absolute():
        return {}
    return {
        "LAKEHOUSE_STARROCKS_HOST": os.environ.get("LAKEHOUSE_STARROCKS_HOST", "starrocks-fe"),
        "LAKEHOUSE_STARROCKS_PORT": os.environ.get("LAKEHOUSE_STARROCKS_PORT", "9030"),
        "LAKEHOUSE_STARROCKS_CA": STARROCKS_CA_TARGET,
        "LAKEHOUSE_STARROCKS_USER": _product_writer(product),
    }


def _mv_placement(product: str, environment: str) -> tuple[mv_deploy.Placement, str]:
    """The environment's catalog, namespace and MV database, and the writer's username, from the product file."""
    import data_products  # mounted next to lakehouse_dags in the scheduler

    model = data_products.load_product(Path(os.environ.get("LAKEHOUSE_DATA_PRODUCTS_DIR", "/opt/airflow/data-products")) / f"{product}.yaml")
    env = next((e for e in model.environments if e.key == environment), None)
    if env is None:
        raise AirflowException(f"Product {product} has no {environment} environment.")
    return mv_deploy.Placement(env.catalog, env.namespace, env.mv_database), model.writer_user.username


def _deploy_materialized_views(views: Mapping[str, str], product: str, environment: str, revoke: bool = False, **context: object) -> None:
    """Make the environment's MV database match the bundle's ``materialized_views/`` as the product writer (mv-promotion).

    The writer's Keycloak token comes from the broker (registering this run is idempotent),
    is used only for the StarRocks login, and never reaches product code or the logs.
    """
    if os.environ.get("STARROCKS_ENABLED", "true").lower() == "false":
        LOGGER.warning("StarRocks is disabled; %d materialized view(s) not deployed.", len(views))
        return
    placement, writer = _mv_placement(product, environment)
    rendered = {name: mv_deploy.render(statement, placement) for name, statement in views.items()}
    control_token = _read_broker_control_token()
    registration = _broker_request("POST", "/v1/runs", {"dag_id": context["dag"].dag_id, "run_id": str(context["run_id"])}, control_token)
    token = registration.get("access_token") if isinstance(registration, dict) else None
    run_handle = registration.get("run_handle") if isinstance(registration, dict) else None
    try:
        if not isinstance(token, str) or not token:
            raise AirflowException("The token broker returned no writer token for the MV deploy.")
        try:
            connection = mv_deploy.connect(
                os.environ.get("LAKEHOUSE_STARROCKS_HOST", "starrocks-fe"),
                int(os.environ.get("LAKEHOUSE_STARROCKS_PORT", "9030")),
                writer,
                token,
                os.environ.get("LAKEHOUSE_STARROCKS_CA", "/run/certs/starrocks-ca.crt"),
            )
        except Exception as error:
            raise AirflowException(f"StarRocks login as {writer} failed: {redact_spark_output(str(error))}") from None
        try:
            report = mv_deploy.apply(connection.cursor(), placement.mv_database, rendered, LOGGER)
        finally:
            connection.close()
    finally:
        if revoke and isinstance(run_handle, str) and run_handle:
            try:
                _broker_request("DELETE", f"/v1/runs/{quote(run_handle, safe='')}", None, control_token)
            except AirflowException:
                LOGGER.warning("Broker run revocation failed after the MV deploy; bounded expiry remains active.")
    LOGGER.info(
        "Materialized views in %s: created %s, replaced %s, dropped %s, unchanged %s, skipped (source table missing) %s, made by hand %s, failed %s",
        placement.mv_database, report.created, report.replaced, report.dropped, report.unchanged, report.skipped, report.foreign, report.failed,
    )
    if report.failed:
        raise AirflowException(f"Materialized views failed to deploy: {', '.join(report.failed)}.")


# One active run per DAG: a workflow's silver streams share checkpoints, so two runs at once (for
# example catch-up runs after an outage) would write the same rows twice through one checkpoint;
# later runs wait in the queue. Airflow's default is 16.
MAX_ACTIVE_RUNS = 1


def build_mv_dag(views: Mapping[str, str], identity: Identity) -> DAG:
    """``<bundle>-deploy_materialized_views``: deploy the bundle's MVs on demand."""
    dag = DAG(
        dag_id=f"{identity.bundle}-{MV_DAG_NAME}",
        description=f"Deploy {len(views)} materialized view(s) of {identity.bundle} to StarRocks as the product writer.",
        start_date=datetime(2024, 1, 1, tzinfo=timezone.utc),
        schedule=None,
        catchup=False,
        max_active_runs=MAX_ACTIVE_RUNS,
        tags=[identity.bundle, "materialized-views"],
        rerun_with_latest_version=False,
    )
    LakehouseOperator(
        task_id=MV_TASK_ID,
        python_callable=_deploy_materialized_views,
        op_kwargs={"views": dict(views), "product": identity.product, "environment": identity.environment, "revoke": True},
        dag=dag,
    )
    return dag


def _verify_workloads_succeeded() -> None:
    """An all-success leaf after every workload and the cleanup task."""


def dag_kwargs(workflow: Workflow, identity: Identity) -> dict[str, Any]:
    names = ", ".join(task.name for task in workflow.tasks)
    return {
        "dag_id": f"{identity.bundle}-{workflow.name}",
        "description": workflow.description or f"Run {workflow.name} ({names}) in one Spark container for {identity.bundle}.",
        "start_date": datetime(2024, 1, 1, tzinfo=timezone.utc),
        "schedule": workflow.schedule,
        "catchup": False,
        "max_active_runs": MAX_ACTIVE_RUNS,
        "tags": [identity.bundle, "spark", *workflow.tags],
        "rerun_with_latest_version": False,
        "params": {
            TASK_ARGS_PARAM: Param(
                {},
                type="object",
                description=(
                    'Optional extra arguments per task for this run, for example {"' + workflow.tasks[0].name + '": {"argument": "value"}}. '
                    "Each value replaces the same option in the task's workflow args. Tasks: " + names + "."
                ),
            )
        },
    }


def _task_options(task) -> dict[str, Any]:
    options: dict[str, Any] = {}
    if task.retries is not None:
        options["retries"] = task.retries
    if task.retry_delay_seconds is not None:
        options["retry_delay"] = timedelta(seconds=task.retry_delay_seconds)
    if task.execution_timeout_seconds is not None:
        options["execution_timeout"] = timedelta(seconds=task.execution_timeout_seconds)
    return options


def build_dag(workflow: Workflow, bundle_root: Path, identity: Identity, views: Mapping[str, str] | None = None) -> DAG:
    """The DAG for one validated workflow of a product bundle checkout; ``views`` are the bundle's MVs (name to statement)."""
    docker_url = os.environ.get("LAKEHOUSE_DOCKER_URL", "unix://var/run/docker.sock")
    docker_network = os.environ.get("LAKEHOUSE_SPARK_DOCKER_NETWORK")
    broker_ca_host_path = os.environ.get("LAKEHOUSE_BROKER_CA_HOST_PATH", "")
    if not docker_network or not Path(broker_ca_host_path).is_absolute():
        raise AirflowException("The Spark networks and broker CA mount must be configured.")
    spark_master = os.environ.get("LAKEHOUSE_SPARK_MASTER", "local[*]")

    dag = DAG(**dag_kwargs(workflow, identity))
    create_cluster = LakehouseOperator(
        task_id="create_cluster",
        python_callable=_create_spark_container,
        op_kwargs={
            "image": os.environ.get("LAKEHOUSE_SPARK_IMAGE", "local/lakehouse-spark-runtime:3.5.9_1.10.2"),
            "network": docker_network,
            "data_network": os.environ.get("LAKEHOUSE_SPARK_DATA_NETWORK", "lakehouse-local_data-access"),
            "docker_url": docker_url,
            "bundle_source": str(bundle_root),
            "environment": identity.environment,
            "product": identity.product,
            "aws_region": os.environ.get("AWS_REGION", "us-east-1"),
            "broker_ca_host_path": broker_ca_host_path,
            "broker_ca_container_path": os.environ.get("LAKEHOUSE_BROKER_CA_CONTAINER_PATH", "/run/certs/airflow-token-broker-ca.crt"),
            "starrocks_ca_host_path": os.environ.get("LAKEHOUSE_STARROCKS_CA_HOST_PATH", ""),
        },
        dag=dag,
    )
    # Extras failures are mostly network or PyPI outages; a conflict fails each try alike.
    install_requirements = LakehouseOperator(
        task_id="install_requirements",
        python_callable=_install_requirements,
        op_kwargs={"docker_url": docker_url},
        retries=INSTALL_RETRIES,
        retry_delay=INSTALL_RETRY_DELAY,
        dag=dag,
    )
    validate_environment = LakehouseOperator(
        task_id="validate_environment",
        python_callable=_validate_environment,
        op_kwargs={"environment": identity.environment, "product": identity.product, "docker_url": docker_url},
        dag=dag,
    )
    submits = {
        task.name: LakehouseSparkOperator(
            task_id=f"submit_{task.name}",
            python_callable=_submit_spark_job,
            op_kwargs={
                "entrypoint": workflow.entrypoint_path(task),
                "environment": identity.environment,
                "spark_master": spark_master,
                "args": list(task.args),
                "docker_url": docker_url,
                "task_name": task.name,
                "product": identity.product,
            },
            dag=dag,
            **_task_options(task),
        )
        for task in workflow.tasks
    }
    deploy_views = (
        LakehouseOperator(
            task_id=MV_TASK_ID,
            python_callable=_deploy_materialized_views,
            op_kwargs={"views": dict(views), "product": identity.product, "environment": identity.environment},
            dag=dag,
        )
        if views
        else None
    )
    stop_cluster = LakehouseOperator(
        task_id="stop_cluster",
        python_callable=_stop_spark_container,
        op_kwargs={"docker_url": docker_url},
        trigger_rule=TriggerRule.ALL_DONE,
        dag=dag,
    )
    verify = LakehouseOperator(task_id="verify_workloads_succeeded", python_callable=_verify_workloads_succeeded, dag=dag)

    create_cluster >> install_requirements >> validate_environment
    first = validate_environment
    if deploy_views is not None:
        validate_environment >> deploy_views
        deploy_views >> stop_cluster
        first = deploy_views
    for task in workflow.tasks:
        submit = submits[task.name]
        for predecessor in task.runs_after or ():
            submits[predecessor] >> submit
        if not task.runs_after:
            first >> submit
        submit >> stop_cluster
        submit >> verify
    stop_cluster >> verify
    return dag
