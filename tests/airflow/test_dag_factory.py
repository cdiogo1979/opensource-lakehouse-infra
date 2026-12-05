"""The platform DAG factory inside Airflow (BR-5 to BR-9; P2).

Airflow and the Docker SDK live only in the Airflow image, so these tests skip on
the host; run them with scripts/verify/dag-factory-tests.sh. Docker and the broker
are faked; nothing here starts a container.
"""

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

pytest.importorskip("airflow.exceptions")  # not just "airflow": tests/airflow is a namespace package on the host
pytest.importorskip("docker")

from hypothesis import HealthCheck, given, settings  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import workflow_strategies as ws  # noqa: E402

import lakehouse_dags  # noqa: E402
from airflow.exceptions import AirflowException  # noqa: E402
from lakehouse_dags import factory, spec  # noqa: E402
from lakehouse_dags.identity import Identity  # noqa: E402

IDENTITY = Identity("default-uat", "default", "uat")
GOLDEN = {
    "apiVersion": spec.API_VERSION,
    "name": "test_environment",
    "schedule": None,
    "tasks": [
        {"name": "test_environment_first", "entrypoint": "test_environment.py"},
        {"name": "test_environment_second", "entrypoint": "test_environment.py", "runs_after": ["test_environment_first"]},
        {"name": "count_sample_rows", "entrypoint": "count_sample_rows.py", "runs_after": ["test_environment_first"]},
    ],
}


@pytest.fixture(autouse=True)
def airflow_settings(monkeypatch, tmp_path):
    ca = tmp_path / "ca.crt"
    ca.write_text("ca")
    monkeypatch.setenv("LAKEHOUSE_SPARK_DOCKER_NETWORK", "lakehouse-local_airflow-spark")
    monkeypatch.setenv("LAKEHOUSE_BROKER_CA_HOST_PATH", str(ca))
    monkeypatch.setenv("LAKEHOUSE_BUNDLE_HOST_ROOT", "/host/bundles")
    monkeypatch.setenv("LAKEHOUSE_BUNDLE_CONTAINER_ROOT", "/opt/airflow/dag_bundles")
    keys = tmp_path / "staged" / "checkpoint-keys"
    keys.mkdir(parents=True)
    (keys / ".buckets.json").write_text(json.dumps({"default": {"prod": "bucket-default", "uat": "bucket-default-uat", "dev": "bucket-default-dev"}}))
    for bucket in ("bucket-default", "bucket-default-uat", "bucket-default-dev"):
        (keys / bucket).write_text("{}")
    monkeypatch.setattr(factory, "CHECKPOINT_KEYS_DIR", keys)
    monkeypatch.setenv("LAKEHOUSE_CHECKPOINT_KEYS_HOST_DIR", "/host/runtime/checkpoint-keys")


def bundle(tmp_path, name="default-uat", documents=(GOLDEN,)):
    """A product bundle checkout at <storage>/<bundle>/tracking_repo with the stub."""
    root = tmp_path / name / "tracking_repo"
    (root / "dags").mkdir(parents=True)
    (root / "dags/lakehouse.py").write_text(spec.STUB_TEXT)
    (root / "notebooks/workload").mkdir(parents=True)
    for entrypoint in ("test_environment.py", "count_sample_rows.py"):
        (root / "notebooks/workload" / entrypoint).write_text("print('ok')\n")
    if documents:
        (root / "workflows").mkdir()
        for document in documents:
            (root / "workflows" / f"{document['name']}.json").write_text(json.dumps(document))
    return root


def load(root):
    namespace = {}
    lakehouse_dags.load_workflows(namespace, str(root / "dags/lakehouse.py"))
    return namespace


def edges(dag):
    return {(task.task_id, downstream) for task in dag.tasks for downstream in sorted(task.downstream_task_ids)}


def test_the_golden_workflow_builds_todays_dag_with_validation_in_the_container(tmp_path):
    namespace = load(bundle(tmp_path))
    dag = namespace["dag_default_uat_test_environment"]
    assert dag.dag_id == "default-uat-test_environment" and set(dag.tags) == {"default-uat", "spark"}  # Airflow 3 keeps tags as a set
    assert dag.schedule is None
    assert dag.catchup is False
    assert dag.max_active_runs == 1  # streams share checkpoints: never two runs at once
    assert sorted(task.task_id for task in dag.tasks) == sorted([
        "create_cluster", "install_requirements", "validate_environment", "submit_test_environment_first", "submit_test_environment_second",
        "submit_count_sample_rows", "stop_cluster", "verify_workloads_succeeded"])
    assert edges(dag) == {
        ("create_cluster", "install_requirements"),
        ("install_requirements", "validate_environment"),
        ("validate_environment", "submit_test_environment_first"),
        ("submit_test_environment_first", "submit_test_environment_second"),
        ("submit_test_environment_first", "submit_count_sample_rows"),
        *{(f"submit_{name}", leaf) for name in ("test_environment_first", "test_environment_second", "count_sample_rows")
          for leaf in ("stop_cluster", "verify_workloads_succeeded")},
        ("stop_cluster", "verify_workloads_succeeded"),
    }
    assert dag.get_task("stop_cluster").trigger_rule == "all_done"
    create = dag.get_task("create_cluster").op_kwargs
    assert (create["environment"], create["product"]) == ("uat", "default")
    assert create["bundle_source"] == str(tmp_path / "default-uat/tracking_repo")


def test_every_callable_is_platform_code():
    """No task callable comes from a product repository module (NFR-1)."""
    workflow, _ = spec.parse_workflow(json.dumps(GOLDEN), "workflows/test_environment.json")
    dag = factory.build_dag(workflow, Path("/opt/airflow/dag_bundles/default-uat/tracking_repo"), IDENTITY)
    assert {task.python_callable.__module__ for task in dag.tasks} == {"lakehouse_dags.factory"}


def test_task_options_and_args_reach_only_their_submit_task(tmp_path):
    document = json.loads(json.dumps(GOLDEN))
    document["tasks"][2].update(args=["--date", "2026-11-10"], retries=3, retry_delay_seconds=30, execution_timeout_seconds=600)
    dag = load(bundle(tmp_path, documents=(document,)))["dag_default_uat_test_environment"]
    task = dag.get_task("submit_count_sample_rows")
    assert (task.retries, task.retry_delay, task.execution_timeout) == (3, timedelta(seconds=30), timedelta(seconds=600))
    assert task.op_kwargs["args"] == ["--date", "2026-11-10"]
    assert dag.get_task("submit_test_environment_first").op_kwargs["args"] == []


def test_no_task_renders_templates_so_args_cannot_read_connections_or_variables(tmp_path):
    document = json.loads(json.dumps(GOLDEN))
    document["tasks"][0]["args"] = ["{{ conn.lakehouse_git.password }}", "{{ var.value.secret }}"]
    dag = load(bundle(tmp_path, documents=(document,)))["dag_default_uat_test_environment"]
    for task in dag.tasks:
        assert isinstance(task, factory.LakehouseOperator) and task.template_fields == () and task.template_ext == ()
    submit = dag.get_task("submit_test_environment_first")
    submit.render_template_fields({"conn": None, "var": None})
    assert submit.op_kwargs["args"] == ["{{ conn.lakehouse_git.password }}", "{{ var.value.secret }}"]


def test_commands_pass_args_after_double_dash_as_a_list():
    base = ["/opt/spark/bin/spark-submit", "--master", "local[*]", "/opt/lakehouse-bundle/notebooks/workload/job.py",
            "--environment", "uat", "--config-dir", "/opt/lakehouse-bundle/configs"]
    assert factory.submit_command("job.py", "uat", "local[*]") == base
    assert factory.submit_command("job.py", "uat", "local[*]", ("--x", "a b; rm -rf /")) == base + ["--", "--x", "a b; rm -rf /"]
    assert factory.validate_command("uat", "default") == ["/opt/lakehouse/venv/bin/python", "-c", factory.VALIDATE_SNIPPET, "uat", "/opt/lakehouse-bundle/configs", "default"]
    assert "config_loader" in factory.VALIDATE_SNIPPET and "/opt/lakehouse-bundle/notebooks/common" in factory.VALIDATE_SNIPPET


def test_install_requirements_runs_the_platform_tool_with_retries_and_no_workflow_options(tmp_path):
    """BR-A1 to BR-A4: the product's root requirements.txt, constrained by the image's lock; 2 retries, 30 s."""
    document = json.loads(json.dumps(GOLDEN))
    document["tasks"][0].update(retries=7, retry_delay_seconds=5)
    dag = load(bundle(tmp_path, documents=(document,)))["dag_default_uat_test_environment"]
    install = dag.get_task("install_requirements")
    assert (install.retries, install.retry_delay) == (2, timedelta(seconds=30))
    assert install.downstream_task_ids == {"validate_environment"}
    assert factory.install_command() == [
        "/opt/lakehouse/venv/bin/python", "/opt/lakehouse/workload_python.py", "install-extras",
        "/opt/lakehouse-bundle/requirements.txt", "--lock", "/opt/lakehouse/requirements.lock"]


def test_install_requirements_runs_in_the_registered_container_and_failures_are_redacted(monkeypatch, caplog):
    container = FakeContainer(exit_code=1, output=b"ERROR: ResolutionImpossible token=abc")
    monkeypatch.setattr(factory.docker, "DockerClient", lambda base_url: FakeDocker(container))
    with pytest.raises(AirflowException, match="Product requirements install exited with status 1"):
        factory._install_requirements("unix://x", **context({"container_name": "existing"}))
    assert container.commands[0] == (factory.install_command(), "/opt/lakehouse-bundle")
    assert "token=abc" not in caplog.text


def test_load_workflows_reports_every_problem_and_builds_nothing(tmp_path):
    bad = dict(GOLDEN, name="broken", tasks=[{"name": "a", "entrypoint": "nope.py"}])
    root = bundle(tmp_path, documents=(GOLDEN, bad))
    namespace = {}
    with pytest.raises(spec.WorkflowError) as error:
        lakehouse_dags.load_workflows(namespace, str(root / "dags/lakehouse.py"))
    assert "workflows/broken.json: tasks[0].entrypoint" in str(error.value) and namespace == {}


def test_no_workflows_means_no_dags_and_non_product_bundles_are_refused(tmp_path):
    assert load(bundle(tmp_path, documents=())) == {}
    with pytest.raises(ValueError, match="not a data product bundle"):
        load(bundle(tmp_path, name="lakehouse-dev"))


# --- Ported container, broker, and cleanup behavior (BR-8) ----------------------------


class FakeContainer:
    def __init__(self, exit_code=0, output=b"ok"):
        self.name = "c"
        self.exit_code, self.output = exit_code, output
        self.commands, self.removed, self.started = [], False, False

    def exec_run(self, command, workdir=None, demux=False, environment=None):
        self.commands.append((command, workdir))
        return type("Result", (), {"exit_code": self.exit_code, "output": self.output})()

    def remove(self, force):
        self.removed = True

    def start(self):
        self.started = True


class FakeDocker:
    def __init__(self, container):
        self.container, self.created, self.connected, self.others, self.listed = container, None, [], [], None
        outer = self

        class Containers:
            def get(self, name):
                if outer.created is None and name != "existing":
                    import docker
                    raise docker.errors.NotFound("absent")
                return outer.container

            def create(self, **kwargs):
                outer.created = kwargs
                return outer.container

            def list(self, all, filters):
                outer.listed = filters
                return list(outer.others)

        class Networks:
            def get(self, name):
                return type("Network", (), {"connect": lambda _, c: outer.connected.append(name)})()

        self.containers, self.networks = Containers(), Networks()

    def close(self):
        pass


class Ti:
    def __init__(self, state):
        self.state = state

    def xcom_pull(self, task_ids):
        return self.state


def context(state=None, task_args=None):
    dag = type("Dag", (), {"dag_id": "default-uat-test_environment", "task_ids": ["create_cluster", "submit_test_environment_first", "submit_count_sample_rows"]})()
    return {"dag": dag, "run_id": "manual__1", "ti": Ti(state), "params": {"task_args": task_args}}


def test_container_names_are_stable_and_docker_safe():
    name = factory._container_name("default-uat-test environment/x", "run-1")
    assert name == factory._container_name("default-uat-test environment/x", "run-1")
    assert name.startswith("lakehouse-default-uat-test-environment-x-") and len(name.rsplit("-", 1)[1]) == 12


def test_bundle_paths_translate_to_the_host_and_refuse_outsiders():
    assert factory._docker_host_bundle_path("/opt/airflow/dag_bundles/default-uat/versions/abc") == "/host/bundles/default-uat/versions/abc"
    with pytest.raises(AirflowException):
        factory._docker_host_bundle_path("/etc")


def test_the_broker_endpoint_is_pinned(monkeypatch):
    monkeypatch.setenv("LAKEHOUSE_BROKER_URL", "https://evil.example:8443")
    with pytest.raises(AirflowException, match="not the approved private HTTPS service"):
        factory._broker_request("POST", "/v1/runs", {}, "x" * 40)


@pytest.mark.parametrize("status, message", [
    (429, "all its active-run slots are held"),
    (503, "sensitive response details were suppressed"),
    (403, "sensitive response details were suppressed"),
])
def test_a_full_broker_is_named_and_other_refusals_stay_suppressed(monkeypatch, status, message):
    from urllib.error import HTTPError

    monkeypatch.delenv("LAKEHOUSE_BROKER_URL", raising=False)
    monkeypatch.setattr(factory.ssl, "create_default_context", lambda **kwargs: None)

    def refuse(request, context, timeout):
        raise HTTPError(request.full_url, status, "secret upstream text", {}, None)

    monkeypatch.setattr(factory, "urlopen", refuse)
    with pytest.raises(AirflowException, match=message) as raised:
        factory._broker_request("POST", "/v1/runs", {"dag_id": "d", "run_id": "r"}, "x" * 40)
    assert "secret upstream text" not in str(raised.value)


def test_create_cluster_mounts_the_bundle_read_only_and_passes_only_run_scoped_values(monkeypatch):
    container = FakeContainer()
    fake = FakeDocker(container)
    monkeypatch.setattr(factory.docker, "DockerClient", lambda base_url: fake)
    monkeypatch.setattr(factory, "_read_broker_control_token", lambda: "t" * 40)
    monkeypatch.setattr(factory, "_broker_request", lambda *a: {"run_handle": "h", "renewal_capability": "cap", "access_token": "tok"})
    state = factory._create_spark_container(
        image="img", network="net", data_network="data", docker_url="unix://x", bundle_source="/opt/airflow/dag_bundles/default-uat/versions/abc",
        environment="uat", product="default", aws_region="us-east-1", broker_ca_host_path="/ca", broker_ca_container_path="/run/ca", **context())
    assert state == {"container_name": "c", "run_handle": "h"} and container.started and fake.connected == ["data"]
    assert fake.created["volumes"]["/host/bundles/default-uat/versions/abc"] == {"bind": "/opt/lakehouse-bundle", "mode": "ro"}
    environment = fake.created["environment"]
    assert (environment["LAKEHOUSE_ENVIRONMENT"], environment["LAKEHOUSE_PRODUCT"], environment["PYTHONPATH"]) == ("uat", "default", "/opt/lakehouse-bundle")
    assert "t" * 40 not in json.dumps(environment)  # the control token never reaches the container
    keys = {source: target for source, target in fake.created["volumes"].items() if target["bind"].startswith("/run/secrets/lakehouse-checkpoints")}
    assert keys == {"/host/runtime/checkpoint-keys/bucket-default-uat": {"bind": "/run/secrets/lakehouse-checkpoints/bucket-default-uat", "mode": "ro"}}


def test_run_containers_get_the_starrocks_ca_and_settings_for_lakehouse_starrocks(monkeypatch):
    container = FakeContainer()
    fake = FakeDocker(container)
    monkeypatch.setattr(factory.docker, "DockerClient", lambda base_url: fake)
    monkeypatch.setattr(factory, "_read_broker_control_token", lambda: "t" * 40)
    monkeypatch.setattr(factory, "_broker_request", lambda *a: {"run_handle": "h", "renewal_capability": "cap", "access_token": "tok"})
    monkeypatch.setattr(factory, "_product_writer", lambda product: f"srv-{product}-writer")
    factory._create_spark_container(
        image="img", network="net", data_network="data", docker_url="unix://x", bundle_source="/opt/airflow/dag_bundles/default-uat/versions/abc",
        environment="uat", product="default", aws_region="us-east-1", broker_ca_host_path="/ca", broker_ca_container_path="/run/ca",
        starrocks_ca_host_path="/host/.runtime/container-mounts/starrocks-ca.crt", **context())
    assert fake.created["volumes"]["/host/.runtime/container-mounts/starrocks-ca.crt"] == {"bind": "/run/certs/starrocks-ca.crt", "mode": "ro"}
    environment = fake.created["environment"]
    assert {k: v for k, v in environment.items() if k.startswith("LAKEHOUSE_STARROCKS_")} == {
        "LAKEHOUSE_STARROCKS_HOST": "starrocks-fe", "LAKEHOUSE_STARROCKS_PORT": "9030",
        "LAKEHOUSE_STARROCKS_CA": "/run/certs/starrocks-ca.crt", "LAKEHOUSE_STARROCKS_USER": "srv-default-writer"}
    monkeypatch.setenv("STARROCKS_ENABLED", "false")
    assert factory._starrocks_environment("default", "/host/.runtime/container-mounts/starrocks-ca.crt") == {}
    assert factory._starrocks_environment("default", "") == {}


def test_each_run_mounts_exactly_its_own_environment_key():
    for environment, bucket in (("prod", "bucket-default"), ("uat", "bucket-default-uat")):
        assert factory._checkpoint_key_volume("default", environment) == {
            f"/host/runtime/checkpoint-keys/{bucket}": {"bind": f"/run/secrets/lakehouse-checkpoints/{bucket}", "mode": "ro"}}


@pytest.mark.parametrize("problem", ["missing", "symlink", "no-index", "unknown-product", "bad-host-dir", "bad-bucket"])
def test_a_missing_or_unsafe_key_fails_before_the_run_is_registered(monkeypatch, problem):
    keys = factory.CHECKPOINT_KEYS_DIR
    if problem == "missing":
        (keys / "bucket-default-uat").unlink()
    elif problem == "symlink":
        (keys / "bucket-default-uat").unlink()
        (keys / "bucket-default-uat").symlink_to(keys / "bucket-default")
    elif problem == "no-index":
        (keys / ".buckets.json").unlink()
    elif problem == "bad-host-dir":
        monkeypatch.setenv("LAKEHOUSE_CHECKPOINT_KEYS_HOST_DIR", "relative/checkpoint-keys")
    elif problem == "bad-bucket":
        (keys / ".buckets.json").write_text(json.dumps({"default": {"uat": "../etc"}}))
    product = "other" if problem == "unknown-product" else "default"
    calls = []
    monkeypatch.setattr(factory, "_broker_request", lambda *a: calls.append(a))
    monkeypatch.setattr(factory.docker, "DockerClient", lambda base_url: pytest.fail("no container may be created"))
    with pytest.raises(AirflowException, match="checkpoint"):
        factory._create_spark_container("img", "net", "data", "unix://x", "/opt/airflow/dag_bundles/default-uat/versions/abc",
                                        "uat", product, "us-east-1", "/ca", "/run/ca", **context())
    assert calls == []


def test_create_cluster_failure_removes_the_container_and_revokes_the_run(monkeypatch):
    container = FakeContainer()
    fake = FakeDocker(container)
    fake.networks.get = lambda name: (_ for _ in ()).throw(RuntimeError("network down"))
    calls = []
    monkeypatch.setattr(factory.docker, "DockerClient", lambda base_url: fake)
    monkeypatch.setattr(factory, "_read_broker_control_token", lambda: "t" * 40)
    monkeypatch.setattr(factory, "_broker_request", lambda method, *a: calls.append(method) or {"run_handle": "h", "renewal_capability": "c", "access_token": "a"})
    with pytest.raises(RuntimeError):
        factory._create_spark_container("img", "net", "data", "unix://x", "/opt/airflow/dag_bundles/default-uat/versions/abc",
                                        "uat", "default", "us-east-1", "/ca", "/run/ca", **context())
    assert container.removed and calls == ["POST", "DELETE"]


def test_commands_run_in_the_registered_container_and_failures_are_redacted(monkeypatch, caplog):
    container = FakeContainer(exit_code=3, output=b"boom password=hunter2 Bearer abc.def")
    monkeypatch.setattr(factory.docker, "DockerClient", lambda base_url: FakeDocker(container))
    with pytest.raises(AirflowException, match="exited with status 3"):
        factory._validate_environment("uat", "default", "unix://x", **context({"container_name": "existing"}))
    assert container.commands[0] == (factory.validate_command("uat", "default"), "/opt/lakehouse-bundle")
    assert "hunter2" not in caplog.text and "<redacted>" in caplog.text
    with pytest.raises(AirflowException, match="not registered"):
        factory._submit_spark_job("job.py", "uat", "local[*]", [], "unix://x", **context(None))


def test_stop_cluster_removes_the_container_and_revokes(monkeypatch):
    container = FakeContainer()
    fake = FakeDocker(container)
    fake.created = {}  # the container exists
    calls = []
    monkeypatch.setattr(factory.docker, "DockerClient", lambda base_url: fake)
    monkeypatch.setattr(factory, "_read_broker_control_token", lambda: "t" * 40)
    monkeypatch.setattr(factory, "_broker_request", lambda method, route, *a: calls.append((method, route)))
    factory._stop_spark_container("unix://x", **context({"container_name": "c", "run_handle": "h/1"}))
    assert container.removed and calls == [("DELETE", "/v1/runs/h%2F1")]


# --- Property ------------------------------------------------------------------------


@settings(print_blob=True, max_examples=60, suppress_health_check=[HealthCheck.function_scoped_fixture, HealthCheck.too_slow])
@given(workflow=ws.workflows())
def test_p2_the_task_graph_follows_runs_after_and_cleanup_comes_last(tmp_path_factory, workflow):
    root = tmp_path_factory.mktemp("bundles") / "sales-main" / "tracking_repo"
    ws.write_repository(root, [workflow])
    dag = load(root)[next(iter(load(root)))]
    assert dag.dag_id == f"sales-main-{workflow.name}" and set(dag.tags) == {"sales-main", "spark", *workflow.tags}
    for task in workflow.tasks:
        submit = dag.get_task(f"submit_{task.name}")
        expected = {f"submit_{name}" for name in task.runs_after} or {"validate_environment"}
        assert submit.upstream_task_ids == expected
        assert {"stop_cluster", "verify_workloads_succeeded"} <= submit.downstream_task_ids
        assert submit.op_kwargs["args"] == list(task.args)
    assert dag.get_task("validate_environment").upstream_task_ids == {"install_requirements"}
    assert dag.get_task("install_requirements").upstream_task_ids == {"create_cluster"}


def test_a_subproject_task_runs_its_entrypoint_from_the_subproject_folder():
    """workflow-subprojects FR-2, FR-3: the DAG ID stays <bundle>-<name>; the code comes from notebooks/workload/<project>/."""
    workflow, problems = spec.parse_workflow(json.dumps(GOLDEN), "workflows/sample/test_environment.json", project="sample")
    assert problems == []
    dag = factory.build_dag(workflow, Path("/opt/airflow/dag_bundles/default-uat/tracking_repo"), IDENTITY)
    assert dag.dag_id == "default-uat-test_environment"
    submit = dag.get_task("submit_count_sample_rows")
    assert submit.op_kwargs["entrypoint"] == "sample/count_sample_rows.py"
    command = factory.submit_command(submit.op_kwargs["entrypoint"], "uat", "local[*]")
    assert command[3] == "/opt/lakehouse-bundle/notebooks/workload/sample/count_sample_rows.py"


def test_a_layer_entrypoint_runs_from_the_subproject_layer_folder():
    """CR-1: entrypoint "<layer>/<file>.py" runs notebooks/workload/<project>/<layer>/<file>.py."""
    document = json.loads(json.dumps(GOLDEN))
    for task in document["tasks"]:
        task["entrypoint"] = "ops/" + task["entrypoint"]
    workflow, problems = spec.parse_workflow(json.dumps(document), "workflows/sample/test_environment.json", project="sample")
    assert problems == []
    submit = factory.build_dag(workflow, Path("/opt/airflow/dag_bundles/default-uat/tracking_repo"), IDENTITY).get_task("submit_count_sample_rows")
    command = factory.submit_command(submit.op_kwargs["entrypoint"], "uat", "local[*]")
    assert command[3] == "/opt/lakehouse-bundle/notebooks/workload/sample/ops/count_sample_rows.py"


# --- Trigger-time task arguments (airflow-task-params FR-1 to FR-5) ---------------------


def test_every_dag_offers_an_empty_task_args_param_naming_its_tasks(tmp_path):
    dag = load(bundle(tmp_path))["dag_default_uat_test_environment"]
    param = dag.params.get_param("task_args")
    assert param.resolve() == {} and param.schema == {"type": "object"}
    assert "test_environment_first, test_environment_second, count_sample_rows" in param.description


def test_invalid_task_args_fail_create_cluster_before_any_container_or_registration(monkeypatch):
    monkeypatch.setattr(factory, "_broker_request", lambda *a: pytest.fail("the run may not be registered"))
    monkeypatch.setattr(factory.docker, "DockerClient", lambda base_url: pytest.fail("no container may be created"))
    with pytest.raises(AirflowException) as error:
        factory._create_spark_container("img", "net", "data", "unix://x", "/opt/airflow/dag_bundles/default-uat/versions/abc",
                                        "uat", "default", "us-east-1", "/ca", "/run/ca", **context(task_args={"nope": {"x": "1"}, "count_sample_rows": {"date": 7}}))
    assert "'nope' is not a task of this workflow" in str(error.value)
    assert "task_args.count_sample_rows.date: must be a printable string" in str(error.value)


def test_a_task_runs_with_its_trigger_values_replacing_the_same_option(monkeypatch, caplog):
    container = FakeContainer()
    monkeypatch.setattr(factory.docker, "DockerClient", lambda base_url: FakeDocker(container))
    run = context({"container_name": "existing"}, task_args={"count_sample_rows": {"date": "2026-11-11", "mode": "full"}})
    caplog.set_level("INFO")
    factory._submit_spark_job("job.py", "uat", "local[*]", ["--date", "2026-11-10", "--x"], "unix://x", task_name="count_sample_rows", **run)
    assert container.commands[-1][0][-4:] == ["--", "--x", "--date=2026-11-11", "--mode=full"]
    assert "Effective arguments" in caplog.text
    factory._submit_spark_job("job.py", "uat", "local[*]", ["--date", "2026-11-10"], "unix://x", task_name="test_environment_first", **run)
    assert container.commands[-1][0][-3:] == ["--", "--date", "2026-11-10"]  # other tasks run as written


# --- Materialized view promotion (mv-promotion FR-4, FR-5) -----------------------------

MV_SQL = "CREATE MATERIALIZED VIEW ${mv_database}.mv_daily REFRESH ASYNC AS SELECT 1 AS x FROM ${catalog}.${namespace}.t"


def mv_bundle(tmp_path):
    root = bundle(tmp_path)
    (root / "materialized_views/sample").mkdir(parents=True)
    (root / "materialized_views/sample/mv_daily.sql").write_text(MV_SQL + ";\n")
    return root


def test_a_bundle_with_views_deploys_them_before_its_tasks_and_gets_an_on_demand_dag(tmp_path):
    dags = load(mv_bundle(tmp_path))
    dag = dags["dag_default_uat_test_environment"]
    deploy = dag.get_task("deploy_materialized_views")
    assert deploy.op_kwargs["views"] == {"mv_daily": MV_SQL} and deploy.upstream_task_ids == {"validate_environment"}
    assert "deploy_materialized_views" in dag.get_task("submit_test_environment_first").upstream_task_ids
    assert "stop_cluster" in deploy.downstream_task_ids
    standalone = dags["dag_default_uat_deploy_materialized_views"]
    assert [t.task_id for t in standalone.tasks] == ["deploy_materialized_views"] and standalone.get_task("deploy_materialized_views").op_kwargs["revoke"] is True
    assert standalone.max_active_runs == 1


def test_a_bundle_without_views_has_no_deploy_task(tmp_path):
    dags = load(bundle(tmp_path))
    assert "deploy_materialized_views" not in dags["dag_default_uat_test_environment"].task_ids and "dag_default_uat_deploy_materialized_views" not in dags


class FakeConnection:
    def __init__(self, cursor):
        self._cursor, self.closed = cursor, False

    def cursor(self):
        return self._cursor

    def close(self):
        self.closed = True


class MvCursor:
    def __init__(self):
        self.statements = []

    def execute(self, sql, params=None):
        self.statements.append(sql)

    def fetchall(self):
        return []


def test_the_deploy_logs_in_as_the_writer_with_the_broker_token_and_revokes_on_demand_runs(monkeypatch, caplog):
    calls, logins, cursor = [], [], MvCursor()
    monkeypatch.setattr(factory, "_mv_placement", lambda product, environment: (factory.mv_deploy.Placement("lakehouse_uat", "default_lhuat", "default_lhuat"), "srv-default-writer"))
    monkeypatch.setattr(factory, "_read_broker_control_token", lambda: "c" * 40)
    monkeypatch.setattr(factory, "_broker_request", lambda method, route, payload, credential: calls.append((method, route)) or {"run_handle": "h", "access_token": "eyJtoken"})
    monkeypatch.setattr(factory.mv_deploy, "connect", lambda host, port, user, token, ca: logins.append((host, user, token, ca)) or FakeConnection(cursor))
    caplog.set_level("INFO")
    factory._deploy_materialized_views({"mv_daily": MV_SQL}, "default", "uat", revoke=True, **context())
    assert logins == [("starrocks-fe", "srv-default-writer", "eyJtoken", "/run/certs/starrocks-ca.crt")]
    assert any(sql.startswith("CREATE MATERIALIZED VIEW default_lhuat.mv_daily COMMENT 'lakehouse-mv sha256=") and "lakehouse_uat.default_lhuat.t" in sql for sql in cursor.statements)
    assert calls == [("POST", "/v1/runs"), ("DELETE", "/v1/runs/h")]
    assert "eyJtoken" not in caplog.text and "created ['mv_daily']" in caplog.text


def test_a_failed_view_fails_the_task_and_starrocks_off_skips(monkeypatch):
    class Failing(MvCursor):
        def execute(self, sql, params=None):
            if sql.startswith("CREATE"):
                raise RuntimeError("(1064, 'syntax error')")
    monkeypatch.setattr(factory, "_mv_placement", lambda product, environment: (factory.mv_deploy.Placement("c", "n", "db"), "srv-default-writer"))
    monkeypatch.setattr(factory, "_read_broker_control_token", lambda: "c" * 40)
    monkeypatch.setattr(factory, "_broker_request", lambda *a: {"run_handle": "h", "access_token": "t"})
    monkeypatch.setattr(factory.mv_deploy, "connect", lambda *a: FakeConnection(Failing()))
    with pytest.raises(AirflowException, match="failed to deploy: mv_daily"):
        factory._deploy_materialized_views({"mv_daily": MV_SQL}, "default", "uat", **context())
    monkeypatch.setenv("STARROCKS_ENABLED", "false")
    monkeypatch.setattr(factory, "_broker_request", lambda *a: pytest.fail("no token when StarRocks is off"))
    factory._deploy_materialized_views({"mv_daily": MV_SQL}, "default", "uat", **context())


# --- Run hygiene (intent 20261130-airflow-run-hygiene, FR-2) --------------------------------


class AgedContainer:
    def __init__(self, name, created):
        self.name, self.attrs, self.removed = name, {"Created": created}, False

    def remove(self, force):
        self.removed = True


def test_stale_run_containers_are_those_older_than_the_broker_run_lifetime():
    now = datetime(2026, 11, 30, 15, 0, tzinfo=timezone.utc)
    containers = [("old", now - timedelta(hours=25)), ("edge", now - timedelta(hours=24)), ("new", now - timedelta(minutes=5)), ("unknown", None)]
    assert factory.stale_run_containers(containers, now) == ["old"]
    assert factory.STALE_RUN_CONTAINER_AGE == timedelta(seconds=86400)


def test_docker_creation_times_are_parsed_or_ignored():
    created = factory._created_at(AgedContainer("x", "2026-11-27T04:29:52.325549292Z"))
    assert created == datetime(2026, 11, 27, 4, 29, 52, tzinfo=timezone.utc)
    assert factory._created_at(AgedContainer("x", "2026-11-27T04:29:52+01:00")).utcoffset() == timedelta(hours=1)
    assert factory._created_at(AgedContainer("x", "garbage")) is None and factory._created_at(object()) is None


def test_create_cluster_removes_leftovers_and_labels_its_container(monkeypatch):
    container = FakeContainer()
    fake = FakeDocker(container)
    old, new = AgedContainer("lakehouse-old", "2026-01-01T00:00:00Z"), AgedContainer("lakehouse-new", datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"))
    fake.others = [old, new]
    monkeypatch.setattr(factory.docker, "DockerClient", lambda base_url: fake)
    monkeypatch.setattr(factory, "_read_broker_control_token", lambda: "t" * 40)
    monkeypatch.setattr(factory, "_broker_request", lambda *a: {"run_handle": "h", "renewal_capability": "cap", "access_token": "tok"})
    factory._create_spark_container("img", "net", "data", "unix://x", "/opt/airflow/dag_bundles/default-uat/versions/abc",
                                    "uat", "default", "us-east-1", "/ca", "/run/ca", **context())
    assert fake.listed == {"label": "lakehouse-local.role=airflow-spark-run"}
    assert old.removed and not new.removed
    assert fake.created["labels"] == {
        "lakehouse-local.role": "airflow-spark-run", "lakehouse-local.run-handle": "h",
        "lakehouse-local.dag-id": "default-uat-test_environment", "lakehouse-local.run-id": "manual__1"}


def test_a_failing_sweep_never_fails_the_run(monkeypatch, caplog):
    container = FakeContainer()
    fake = FakeDocker(container)

    class Broken:
        name, attrs = "lakehouse-x", {"Created": "2020-01-01T00:00:00Z"}

        def remove(self, force):
            raise RuntimeError("daemon hiccup")

    later = AgedContainer("lakehouse-later", "2020-01-01T00:00:00Z")
    fake.others = [Broken(), later]
    monkeypatch.setattr(factory.docker, "DockerClient", lambda base_url: fake)
    monkeypatch.setattr(factory, "_read_broker_control_token", lambda: "t" * 40)
    monkeypatch.setattr(factory, "_broker_request", lambda *a: {"run_handle": "h", "renewal_capability": "cap", "access_token": "tok"})
    state = factory._create_spark_container("img", "net", "data", "unix://x", "/opt/airflow/dag_bundles/default-uat/versions/abc",
                                            "uat", "default", "us-east-1", "/ca", "/run/ca", **context())
    assert state["run_handle"] == "h" and container.started
    assert "Leftover Spark run container lakehouse-x was not removed: RuntimeError" in caplog.text
    assert later.removed  # one failed removal (another run removing it) doesn't skip the others


# --- Spark lineage (intent 20261202-spark-openlineage-capture, OL-1, OL-5, OL-6, OL-13) ------


def test_the_lineage_parent_is_stable_per_task_attempt():
    first = factory.lineage_parent("default-uat-tpch_medallion", "manual__1", "submit_tpch_region_load", 1, "default", "uat")
    assert first == factory.lineage_parent("default-uat-tpch_medallion", "manual__1", "submit_tpch_region_load", 1, "default", "uat")
    assert first["LAKEHOUSE_LINEAGE_PARENT_NAMESPACE"] == "lakehouse.default.uat"
    assert first["LAKEHOUSE_LINEAGE_PARENT_NAME"] == "default-uat-tpch_medallion.submit_tpch_region_load"
    assert first["LAKEHOUSE_LINEAGE_RUN_ID"] == first["LAKEHOUSE_LINEAGE_PARENT_RUN_ID"]
    retry = factory.lineage_parent("default-uat-tpch_medallion", "manual__1", "submit_tpch_region_load", 2, "default", "uat")
    assert retry["LAKEHOUSE_LINEAGE_RUN_ID"] != first["LAKEHOUSE_LINEAGE_RUN_ID"]


def test_submit_puts_the_lineage_key_on_the_driver_jvm_only():
    plain = factory.submit_command("tpch/bronze/x.py", "uat", "local[2]")
    assert not any("extraJavaOptions" in part for part in plain)
    command = factory.submit_command("tpch/bronze/x.py", "uat", "local[2]", ("--a=1",), "/run/secrets/lakehouse-lineage/default-uat")
    conf = command.index("--conf")
    assert command[conf + 1] == "spark.driver.extraJavaOptions=-Daws.sharedCredentialsFile=/run/secrets/lakehouse-lineage/default-uat"
    assert conf < command.index("/opt/lakehouse-bundle/notebooks/workload/tpch/bronze/x.py") and command[-2:] == ["--", "--a=1"]


def test_lineage_keys_are_mounted_when_staged_and_never_fail_the_run(tmp_path, monkeypatch):
    writers, readers = tmp_path / "lineage-keys", tmp_path / "lineage-reader-keys"
    writers.mkdir()
    readers.mkdir()
    monkeypatch.setenv("LAKEHOUSE_LINEAGE_KEYS_HOST_DIR", "/host/runtime/lineage-keys")
    monkeypatch.setenv("LAKEHOUSE_LINEAGE_READER_KEYS_HOST_DIR", "/host/runtime/lineage-reader-keys")
    assert factory._lineage_key_volumes("audit", "uat", writers, readers) == {}
    (writers / "audit-uat").write_text("[default]\n")
    (readers / "audit").write_text("{}")
    assert factory._lineage_key_volumes("audit", "uat", writers, readers) == {
        "/host/runtime/lineage-keys/audit-uat": {"bind": "/run/secrets/lakehouse-lineage/audit-uat", "mode": "ro"},
        "/host/runtime/lineage-reader-keys/audit": {"bind": "/run/secrets/lakehouse-lineage-readers/audit", "mode": "ro"},
    }
    monkeypatch.setenv("LAKEHOUSE_LINEAGE_KEYS_HOST_DIR", "relative")
    assert "/host/runtime/lineage-keys/audit-uat" not in factory._lineage_key_volumes("audit", "uat", writers, readers)
    assert factory._lineage_key_volumes("../x", "uat", writers, readers) == {}


def test_a_task_with_a_staged_key_passes_the_parent_in_its_exec_environment(tmp_path, monkeypatch):
    writers = tmp_path / "lineage-keys"
    writers.mkdir()
    (writers / "default-uat").write_text("[default]\n")
    monkeypatch.setattr(factory, "LINEAGE_KEYS_DIR", writers)
    calls = []
    monkeypatch.setattr(factory, "_run_in_container", lambda command, label, docker_url, exec_environment=None, **context: calls.append((command, exec_environment)))
    ti = type("Ti", (), {"task_id": "submit_tpch_region_load", "try_number": 1, "xcom_pull": lambda self, task_ids: None})()
    ctx = {"dag": type("Dag", (), {"dag_id": "default-uat-tpch_medallion", "task_ids": []})(), "run_id": "manual__1", "ti": ti, "params": {}}
    factory._submit_spark_job("tpch/bronze/x.py", "uat", "local[2]", [], "unix://x", "tpch_region_load", "default", **ctx)
    command, environment = calls[0]
    assert "spark.driver.extraJavaOptions=-Daws.sharedCredentialsFile=/run/secrets/lakehouse-lineage/default-uat" in command
    job = {"LAKEHOUSE_JOB_NAME": "default-uat-tpch_medallion.submit_tpch_region_load"}
    assert environment == {**job, **factory.lineage_parent("default-uat-tpch_medallion", "manual__1", "submit_tpch_region_load", 1, "default", "uat")}
    calls.clear()
    factory._submit_spark_job("tpch/bronze/x.py", "uat", "local[2]", [], "unix://x", "tpch_region_load", "other", **ctx)
    assert calls[0][1] == job and not any("extraJavaOptions" in part for part in calls[0][0])


# --- Killed tasks and CPU per run (change after Build and Test, 2026-12-02) ---------------


def test_a_task_runs_in_its_own_session_recorded_in_a_pid_file():
    pid_file = factory.task_pid_file("default-uat-tpch_medallion.submit_tpch_region_load")
    assert pid_file == "/tmp/lakehouse-tasks/default-uat-tpch_medallion.submit_tpch_region_load.pgid"
    for bad in ("", "../x", "a b", "a;b", "x" * 300):
        with pytest.raises(AirflowException):
            factory.task_pid_file(bad)
    command = factory.task_group_command(["/opt/spark/bin/spark-submit", "job.py"], pid_file)
    assert command[:4] == ["setsid", "--wait", "/bin/bash", "-c"] and command[5:] == ["lakehouse-task", pid_file, "/opt/spark/bin/spark-submit", "job.py"]
    assert 'echo $$ > "$f"' in command[4] and 'rm -f "$f"; exit $status' in command[4]


def test_the_kill_stops_the_whole_session_and_never_fails():
    command = factory.kill_task_command("/tmp/lakehouse-tasks/x.pgid")
    assert command[:2] == ["/bin/bash", "-c"] and command[-1] == "/tmp/lakehouse-tasks/x.pgid"
    script = command[2]
    assert 'pkill -TERM -s "$s"' in script and 'pkill -KILL -s "$s"' in script and '*[!0-9]*) exit 0' in script
    assert script.rstrip().endswith("exit 0")


@pytest.mark.parametrize("value, nano", [(None, 2_000_000_000), ("3", 3_000_000_000), ("0.5", 500_000_000), ("0.1", 2_000_000_000), ("100", 2_000_000_000), ("two", 2_000_000_000)])
def test_run_containers_get_a_cpu_quota(value, nano):
    assert factory.run_cpu_quota({} if value is None else {"LAKEHOUSE_SPARK_RUN_CPUS": value}) == nano


def test_create_cluster_limits_cpu_and_reaps_orphans(monkeypatch):
    container = FakeContainer()
    fake = FakeDocker(container)
    monkeypatch.setattr(factory.docker, "DockerClient", lambda base_url: fake)
    monkeypatch.setattr(factory, "_read_broker_control_token", lambda: "t" * 40)
    monkeypatch.setattr(factory, "_broker_request", lambda *a: {"run_handle": "h", "renewal_capability": "cap", "access_token": "tok"})
    monkeypatch.setenv("LAKEHOUSE_SPARK_RUN_CPUS", "1.5")
    factory._create_spark_container(
        image="img", network="net", data_network="data", docker_url="unix://x", bundle_source="/opt/airflow/dag_bundles/default-uat/versions/abc",
        environment="uat", product="default", aws_region="us-east-1", broker_ca_host_path="/ca", broker_ca_container_path="/run/ca", **context())
    assert fake.created["nano_cpus"] == 1_500_000_000 and fake.created["init"] is True


def test_a_submit_first_stops_a_leftover_copy_of_the_same_task(monkeypatch):
    killed, ran = [], []
    monkeypatch.setattr(factory, "_kill_task_group", lambda docker_url, container, pid_file: killed.append((container, pid_file)))
    monkeypatch.setattr(factory, "_run_in_container", lambda command, label, docker_url, exec_environment=None, **c: ran.append(command))
    ti = type("Ti", (), {"task_id": "submit_tpch_region_load", "try_number": 2, "xcom_pull": lambda self, task_ids: {"container_name": "run-c"}})()
    ctx = {"dag": type("Dag", (), {"dag_id": "default-uat-tpch_medallion", "task_ids": []})(), "run_id": "manual__1", "ti": ti, "params": {}}
    factory._submit_spark_job("tpch/bronze/x.py", "uat", "local[2]", [], "unix://x", "tpch_region_load", "other", **ctx)
    pid_file = "/tmp/lakehouse-tasks/default-uat-tpch_medallion.submit_tpch_region_load.pgid"
    assert killed == [("run-c", pid_file)]
    assert ran[0][:2] == ["setsid", "--wait"] and pid_file in ran[0] and "/opt/spark/bin/spark-submit" in ran[0]


def test_killing_a_submit_task_kills_its_spark_processes(monkeypatch):
    killed = []
    monkeypatch.setattr(factory, "_kill_task_group", lambda *target: killed.append(target))
    operator = factory.LakehouseSparkOperator(task_id="submit_x", python_callable=lambda **k: None, op_kwargs={"docker_url": "unix://x"})
    operator.on_kill()  # not started yet: nothing to kill
    assert killed == []
    operator._lakehouse_kill_target = ("unix://x", "run-c", "/tmp/lakehouse-tasks/d.submit_x.pgid")
    operator.on_kill()
    assert killed == [("unix://x", "run-c", "/tmp/lakehouse-tasks/d.submit_x.pgid")]


def test_the_kill_is_best_effort(monkeypatch):
    def broken(base_url):
        raise RuntimeError("docker down")

    monkeypatch.setattr(factory.docker, "DockerClient", broken)
    factory._kill_task_group("unix://x", "run-c", "/tmp/lakehouse-tasks/x.pgid")  # logs, never raises
    factory._kill_task_group("unix://x", None, "/tmp/lakehouse-tasks/x.pgid")
