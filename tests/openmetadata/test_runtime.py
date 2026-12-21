"""Runtime parts of the OpenMetadata module: asset assignment (BR-5), value conditions (BR-4.3),
lineage publish safety (BR-7), the runner's exit codes and redaction (BR-8.3, BR-10), the DAG's
containers (BR-8.5, BR-10.1), the bootstrap's admin token (trial T-3) and the StarRocks grants
(BR-9). Properties: PBT-03 (idempotence, invariants)."""

from __future__ import annotations

import base64
import importlib.util
import json
import shutil
import subprocess
import sys
import types
from pathlib import Path

import pytest
from hypothesis import given, strategies as st

from om_strategies import ROOT, access_model as am, dp, lineage_model as lm, products

from lakehouse_openmetadata import __main__ as runner
from lakehouse_openmetadata import lineage

ITEMS = dp.load_all(ROOT / "data-products")


# ---- Value conditions (BR-4.3) ------------------------------------------------------------
def test_value_conditions_name_exactly_product_environment_and_kind():
    both = am.ValueGrant("sales", "prod", True, True, frozenset({"sales-owner"}))
    tables = am.ValueGrant("sales", "uat", True, False, frozenset({"sales-analyst"}))
    mvs = am.ValueGrant("sales", "prod", False, True, frozenset({"sales-analyst"}))
    assert am.value_condition(both) == "matchAllTags('LakehouseEnvironment.prod', 'LakehouseProduct.sales')"
    assert am.value_condition(tables) == ("matchAllTags('LakehouseEnvironment.uat', 'LakehouseProduct.sales') "
                                          "&& !matchAnyTag('LakehouseAssetKind.MaterializedView')")
    assert am.value_condition(mvs) == "matchAllTags('LakehouseEnvironment.prod', 'LakehouseProduct.sales', 'LakehouseAssetKind.MaterializedView')"


# ---- Asset assignment (BR-5) ----------------------------------------------------------------
def test_table_and_pipeline_targets_of_todays_products():
    assert am.table_target(ITEMS, "prod", "lakehouse", "default_lh") == am.AssetTarget("default", "prod", False)
    assert am.table_target(ITEMS, "uat", "lakehouse_uat", "default_lhuat") == am.AssetTarget("default", "uat", False)
    mv_db = next(e.mv_database for p in ITEMS if p.name == "default" for e in p.environments if e.key == "prod")
    assert am.table_target(ITEMS, "prod", "default_catalog", mv_db) == am.AssetTarget("default", "prod", True)
    assert am.table_target(ITEMS, "prod", "lakehouse_uat", "default_lhuat") is None  # wrong environment's service
    assert am.table_target(ITEMS, "prod", "lakehouse", "information_schema") is None
    assert am.pipeline_target(ITEMS, "default-main-tpch") == am.AssetTarget("default")
    assert am.pipeline_target(ITEMS, "platform-openmetadata_sync") is None


TAG_FQNS = ("LakehouseEnvironment.prod", "LakehouseEnvironment.uat", "LakehouseProduct.default", "LakehouseProduct.audit",
            "LakehouseAssetKind.MaterializedView", "PII.Sensitive", "Tier.Tier1")
targets = st.builds(am.AssetTarget, st.sampled_from(("default", "audit")), st.sampled_from((None, "prod", "uat")), st.booleans())
owners = st.lists(st.sampled_from(({"id": "t-owner", "type": "team"}, {"id": "t-dev", "type": "team"}, {"id": "t-other-platform", "type": "team"},
                                   {"id": "u-person", "type": "user"}, {"id": "t-people", "type": "team"})), unique_by=lambda o: o["id"], max_size=3)
assets = st.fixed_dictionaries({
    "domains": st.lists(st.sampled_from(({"id": "d-default"}, {"id": "d-audit"})), max_size=2, unique_by=lambda d: d["id"]),
    "owners": owners,
    "tags": st.lists(st.sampled_from(TAG_FQNS).map(lambda f: {"tagFQN": f, "source": "Classification", "labelType": "Manual", "state": "Confirmed"}),
                     unique_by=lambda t: t["tagFQN"], max_size=4),
})
PLATFORM_TEAMS = frozenset({"t-owner", "t-dev", "t-other-platform"})
OWNER_IDS = {"default-owner": "t-owner"}


def apply(asset: dict, ops: list[dict]) -> dict:
    result = dict(asset)
    for op in ops:
        assert op["op"] == "add" and op["path"] in ("/domains", "/owners", "/tags")
        result[op["path"][1:]] = op["value"]
    return result


@given(assets, targets)
def test_asset_patch_converges_and_keeps_what_people_set(asset, target):
    ops = am.asset_patch(asset, target, "d-default", OWNER_IDS, PLATFORM_TEAMS)
    after = apply(asset, ops)
    # Idempotent: a second pass changes nothing (PBT-03).
    assert am.asset_patch(after, target, "d-default", OWNER_IDS, PLATFORM_TEAMS) == [] or any(
        o.get("type") != "team" or o.get("id") not in PLATFORM_TEAMS for o in asset["owners"])
    assert [d["id"] for d in after["domains"]] == ["d-default"]
    managed = {t["tagFQN"] for t in after["tags"] if t["tagFQN"].split(".")[0] in am.MANAGED_CLASSIFICATIONS}
    assert managed == am.desired_tags(target)
    # Tags of other classifications are kept.
    assert {t["tagFQN"] for t in asset["tags"] if t["tagFQN"].split(".")[0] not in am.MANAGED_CLASSIFICATIONS} <= {t["tagFQN"] for t in after["tags"]}
    # Owners set by people are never replaced (BR-5.4).
    if any(o.get("type") != "team" or o.get("id") not in PLATFORM_TEAMS for o in asset["owners"]):
        assert after["owners"] == asset["owners"]
    else:
        assert sorted(o["id"] for o in after["owners"]) == sorted(OWNER_IDS.values())


# ---- Lineage publish (BR-7) -----------------------------------------------------------------
class FakeOpenMetadata:
    """Tables, pipelines and lineage edges in memory, with the endpoints the publish uses."""

    def __init__(self, tables: dict[str, str], edges: list[dict]) -> None:
        self.tables = tables  # fqn -> id
        self.edges = edges    # {"from", "to", "source", "description"}
        self.calls: list[tuple[str, str]] = []

    def list_all(self, path, **query):
        if path == "/v1/tables":
            prefix = query["service"] + "."
            return [{"id": i, "fullyQualifiedName": f} for f, i in self.tables.items() if f.startswith(prefix)]
        return []

    def get(self, path, **query):
        table_id = path.rsplit("/", 1)[1]
        return {"upstreamEdges": [{"fromEntity": e["from"], "toEntity": e["to"],
                                   "lineageDetails": {"source": e["source"], "description": e["description"]}}
                                  for e in self.edges if e["to"] == table_id]}

    def put(self, path, body):
        self.calls.append(("PUT", body["edge"]["fromEntity"]["id"] + ">" + body["edge"]["toEntity"]["id"]))

    def delete(self, path, **query):
        parts = path.split("/")
        self.calls.append(("DELETE", parts[4] + ">" + parts[6]))


FQN = {name: f"starrocks_prod.lakehouse.default_lh.{name}" for name in ("orders", "region", "nation", "summary")}
IDS = {FQN[name]: name for name in FQN}


def row(table, inputs):
    return lm.TableRow("lakehouse", "default_lh", table, input_tables=", ".join(f"lakehouse.default_lh.{i}" for i in inputs) or None)


def test_publish_adds_latest_and_removes_only_stale_platform_edges():
    edges = [
        {"from": "region", "to": "summary", "source": lm.SOURCE, "description": lm.MARKER + "; run old"},  # stale platform edge
        {"from": "nation", "to": "summary", "source": "ViewLineage", "description": "from a view"},           # not ours: kept
        {"from": "orders", "to": "summary", "source": lm.SOURCE, "description": lm.MARKER},                 # still latest
    ]
    om = FakeOpenMetadata(IDS, edges)
    report = lineage.publish(om, ITEMS, [row("summary", ["orders"]), row("orders", ["ghost"])], [])
    assert ("PUT", "orders>summary") in om.calls and ("DELETE", "region>summary") in om.calls
    assert not any(c == ("DELETE", "nation>summary") for c in om.calls)
    assert report["removed"] == 1 and "lakehouse.default_lh.ghost" in report["missing_tables"]


def test_publish_with_no_gold_rows_changes_nothing():
    om = FakeOpenMetadata(IDS, [{"from": "region", "to": "summary", "source": lm.SOURCE, "description": lm.MARKER}])
    with pytest.raises(lineage.LineageError):
        lineage.publish(om, ITEMS, [], [])
    assert om.calls == []


def test_fqn_and_gold_location():
    assert lineage.fqn(lm.TableName("lakehouse_uat", "default_lhuat", "t"), lineage.environment_of(ITEMS)) == "starrocks_uat.lakehouse_uat.default_lhuat.t"
    assert lineage.gold_location(ITEMS) == ("lakehouse", "audit_lh")
    with pytest.raises(lineage.LineageError):
        lineage.gold_location([p for p in ITEMS if p.name != "audit"])


# ---- Runner (BR-8.3, BR-10) -------------------------------------------------------------------
def test_validation_errors_are_described_without_their_values():
    class Invalid(Exception):
        def errors(self):
            return [{"loc": ("serviceConnection", "config", "password"), "type": "string_type", "input": "s3cret-value"}]

    text = runner.describe(Invalid("password: s3cret-value"))
    assert "s3cret-value" not in text and "password" in text


def test_metabase_not_running_is_a_skip(monkeypatch, tmp_path):
    monkeypatch.setattr(runner, "load_products", lambda: ITEMS)
    monkeypatch.setattr(runner, "reachable", lambda url: False)
    assert runner.main(["metabase"]) == runner.EXIT_SKIP


def test_missing_secret_fails_without_details(monkeypatch, tmp_path, caplog):
    monkeypatch.setattr(runner, "SECRETS_DIR", tmp_path)
    monkeypatch.setattr(runner, "load_products", lambda: ITEMS)
    assert runner.main(["airflow"]) == runner.EXIT_FAILED
    assert "airflow-password" in caplog.text or "ingestion-bot-token" in caplog.text


def test_environment_is_required_exactly_for_starrocks_tasks():
    for argv in (["starrocks_metadata"], ["access", "--environment", "prod"]):
        with pytest.raises(SystemExit):
            runner.main(argv)


# ---- DAG (BR-8.5, BR-10.1) ---------------------------------------------------------------------
def load_dag_module():
    """The DAG file with stub Airflow modules (the host test environment has no Airflow)."""
    stubs = {}
    for name in ("airflow", "airflow.exceptions", "airflow.providers", "airflow.providers.standard", "airflow.providers.standard.operators",
                 "airflow.providers.standard.operators.python", "airflow.task", "airflow.task.trigger_rule"):
        stubs[name] = types.ModuleType(name)

    class DAG:
        def __init__(self, **kwargs):
            self.kwargs, self.tasks = kwargs, []

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    class Operator:
        def __init__(self, task_id, dag, trigger_rule, **kwargs):
            self.task_id, self.trigger_rule, self.upstream = task_id, trigger_rule, set()
            dag.tasks.append(self)

        def __rshift__(self, other):
            for item in other if isinstance(other, list) else [other]:
                item.upstream.add(self.task_id)
            return other

        def __rrshift__(self, others):
            for item in others:
                self.upstream.add(item.task_id)
            return self

    class TriggerRule:
        ALL_SUCCESS, ALL_DONE, NONE_FAILED = "all_success", "all_done", "none_failed"

    stubs["airflow"].DAG = DAG
    stubs["airflow.exceptions"].AirflowException = type("AirflowException", (Exception,), {})
    stubs["airflow.exceptions"].AirflowSkipException = type("AirflowSkipException", (Exception,), {})
    stubs["airflow.providers.standard.operators.python"].PythonOperator = Operator
    stubs["airflow.task.trigger_rule"].TriggerRule = TriggerRule
    saved = {name: sys.modules.get(name) for name in stubs}
    sys.modules.update(stubs)
    try:
        spec = importlib.util.spec_from_file_location("openmetadata_sync_dag", ROOT / "infra/airflow/platform_dags/openmetadata_sync.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        for name, value in saved.items():
            if value is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = value


def test_dag_order_limits_and_names():
    module = load_dag_module()
    dag = module.dag
    assert dag.kwargs["max_active_tasks"] == 1 and dag.kwargs["max_active_runs"] == 1 and dag.kwargs["is_paused_upon_creation"]
    tasks = {t.task_id: t for t in dag.tasks}
    assert tasks["metabase"].upstream == {"starrocks_metadata_prod", "starrocks_metadata_uat"} and tasks["metabase"].trigger_rule == "all_done"
    assert tasks["access"].upstream == {"starrocks_metadata_prod", "starrocks_metadata_uat", "airflow", "metabase"}
    assert tasks["access"].trigger_rule == "none_failed"
    for env in ("prod", "uat"):
        # Values only after access (BR-8.2); samples before the profiler, which moves the profile time (BR-2.6).
        samples, profiler = tasks[f"starrocks_samples_{env}"], tasks[f"starrocks_profiler_{env}"]
        assert samples.upstream == {"access"} and samples.trigger_rule == "all_success"
        assert profiler.upstream == {samples.task_id} and profiler.trigger_rule == "none_failed"
        assert tasks[f"starrocks_lineage_{env}"].upstream == {f"starrocks_metadata_{env}"}
    assert tasks["lineage"].upstream == {"starrocks_metadata_prod", "starrocks_metadata_uat", "airflow"}
    assert tasks["grants"].upstream == {"access"} and tasks["grants"].trigger_rule == "none_failed"
    assert tasks["agents"].upstream == {"access"} and tasks["agents"].trigger_rule == "none_failed"  # data products first (BR-A1)
    name = module.container_name("starrocks_metadata", "prod", "manual__2026")
    assert name.startswith("lakehouse-om-starrocks-metadata-prod-") and len(name.rsplit("-", 1)[1]) == 12


@pytest.mark.parametrize("task", sorted(runner.TASKS))
def test_each_task_mounts_only_its_secrets(task):
    module = load_dag_module()
    volumes = module.mounts(task, Path("/repo"))
    secrets = sorted(v["bind"].rsplit("/", 1)[1] for v in volumes.values() if v["bind"].startswith("/run/secrets/"))
    assert secrets == sorted(module.TASK_SECRETS[task])
    assert all(v["mode"] == "ro" for v in volumes.values())
    assert ("sync-bot-token" in secrets) == (task in ("access", "lineage", "grants", "agents"))  # only these act as the admin bot
    starrocks_code = {v["bind"] for v in volumes.values() if v["bind"].startswith("/opt/lakehouse/infra/")}
    assert starrocks_code == ({"/opt/lakehouse/infra/starrocks", "/opt/lakehouse/infra/products"} if task == "grants" else set())
    # Every task imports the product model next to the package (a duplicate host key once dropped it).
    assert "/opt/lakehouse/openmetadata/data_products.py" in {v["bind"] for v in volumes.values()}
    librechat = {v["bind"] for v in volumes.values() if v["bind"].startswith("/opt/lakehouse/librechat/")}
    assert librechat == ({"/opt/lakehouse/librechat/librechat.yaml"} if task == "agents" else set())
    assert len({v["bind"] for v in volumes.values()}) == len(volumes)  # one host path per bind, none replaced
    extra = {"access": [module.IDENTITY_NETWORK], "agents": [module.LIBRECHAT_NETWORK]}.get(task, [])
    assert module.networks(task) == [module.INGEST_NETWORK, *extra]  # only agents reaches the MCP servers (BR-A8)


# ---- Bootstrap admin token (trial T-3) -----------------------------------------------------------
@pytest.mark.skipif(shutil.which("openssl") is None, reason="openssl is required")
def test_admin_token_is_short_lived_and_verifies_with_the_public_key(tmp_path, monkeypatch):
    private, public = tmp_path / "k.der", tmp_path / "p.pem"
    subprocess.run(["openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048", "-outform", "DER", "-out", str(private)], check=True, capture_output=True)
    subprocess.run(["openssl", "pkey", "-inform", "DER", "-in", str(private), "-pubout", "-out", str(public)], check=True, capture_output=True)
    (tmp_path / "kid").write_text("kid-1\n")
    spec = importlib.util.spec_from_file_location("bootstrap_openmetadata_test", ROOT / "infra/openmetadata/bootstrap-openmetadata.py")
    bootstrap = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bootstrap)
    monkeypatch.setattr(bootstrap, "PRIVATE_KEY", private)
    monkeypatch.setattr(bootstrap, "KEY_ID", tmp_path / "kid")
    token = bootstrap.admin_token(now=1_000_000)
    head, claims, signature = token.split(".")
    decode = lambda part: base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))  # noqa: E731
    assert json.loads(decode(head)) == {"kid": "kid-1", "typ": "JWT", "alg": "RS256"}
    body = json.loads(decode(claims))
    assert body["sub"] == "admin" and body["tokenType"] == "OM_USER" and body["exp"] - body["iat"] == 600
    (tmp_path / "sig").write_bytes(decode(signature))
    check = subprocess.run(["openssl", "dgst", "-sha256", "-verify", str(public), "-signature", str(tmp_path / "sig")],
                           input=f"{head}.{claims}".encode(), capture_output=True)
    assert check.returncode == 0


# ---- StarRocks grants (BR-9) ----------------------------------------------------------------------
def test_openmetadata_roles_read_exactly_prod_uat_and_the_gold_tables():
    sys.path.insert(0, str(ROOT / "infra/starrocks"))
    import starrocks_common as sr

    spec = importlib.util.spec_from_file_location("bootstrap_starrocks_om", ROOT / "infra/starrocks/bootstrap-starrocks.py")
    bootstrap = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = bootstrap  # dataclasses look their module up while the file runs
    spec.loader.exec_module(bootstrap)
    model = sr.build_model(ITEMS)
    grants = bootstrap.role_grants(model)
    reader = {g for g in grants if g.role == sr.OPENMETADATA_READER_ROLE}
    lineage_role = {g for g in grants if g.role == sr.OPENMETADATA_LINEAGE_ROLE}
    assert {g.privilege for g in reader} == {"USAGE", "SELECT"}
    assert not any("dev" in g.object or "dev" in g.catalog for g in reader)
    assert {"ALL TABLES IN DATABASE default_lh", "ALL TABLES IN DATABASE default_lhuat"} <= {g.object for g in reader}
    assert any(g.object.startswith("ALL MATERIALIZED VIEWS IN DATABASE") for g in reader)
    assert lineage_role == {bootstrap.Grant(sr.OPENMETADATA_LINEAGE_ROLE, "USAGE", "lakehouse", "CATALOG"),
                            bootstrap.Grant(sr.OPENMETADATA_LINEAGE_ROLE, "SELECT", "lakehouse", "TABLE audit_lh.lineage_table_latest"),
                            bootstrap.Grant(sr.OPENMETADATA_LINEAGE_ROLE, "SELECT", "lakehouse", "TABLE audit_lh.lineage_column_latest")}
    assert [u.name for u in model.openmetadata_users] == ["srv-openmetadata", "srv-openmetadata-lineage", "srv-openmetadata-grants"]
    assert [u.password_file for u in model.openmetadata_users] == ["starrocks-openmetadata-password", "starrocks-openmetadata-lineage-password",
                                                                   "starrocks-openmetadata-grants-password"]
    grants_role = {g for g in grants if g.role == sr.OPENMETADATA_GRANTS_ROLE}
    assert grants_role == {bootstrap.Grant(sr.OPENMETADATA_GRANTS_ROLE, "USAGE", "default_catalog", "CATALOG")} | {
        bootstrap.Grant(sr.OPENMETADATA_GRANTS_ROLE, "SELECT", "default_catalog", f"TABLE {view}") for view in sr.GRANT_VIEWS}


@given(products)
def test_value_grants_never_name_a_role_without_access(items):
    model = am.desired_access(items, {})
    for grant in model.value_grants:
        product = next(p for p in items if p.name == grant.product)
        for team in grant.teams:
            role = team.removeprefix(product.name + "-")
            if grant.tables:
                assert product.access[role][grant.environment] != "none"
            if grant.mvs:
                assert product.materialized_views[role][grant.environment] != "none"


def test_broker_viewer_users_get_their_own_email_and_silenced_output():
    # FAB refuses a second user with the same email, and Airflow's structured logger
    # writes past a Python-level redirect (it echoed a password hash in Build and Test).
    text = (ROOT / "infra/airflow/ensure-broker-viewer.py").read_text()
    assert '"--email", f"{USERNAME}@localhost"' in text
    assert "lakehouse-broker@localhost" not in text
    assert "os.dup2(devnull, 1)" in text and "os.dup2(devnull, 2)" in text


FAKE_WORKFLOW = '''
import os


class _Workflow:
    def __init__(self, config):
        self.config = config

    @classmethod
    def create(cls, config):
        return cls(config)

    def execute(self):
        with open(self.config["record"], "a", encoding="utf-8") as stream:
            stream.write(f"{os.getpid()} {self.config['source']['serviceConnection']['config']['databaseName']}\\n")

    def print_status(self):
        pass

    def result_status(self):
        return self.config["status"]

    def get_failures(self):
        return [type("Failure", (), {"name": name})() for name in self.config.get("failures", [])]

    def stop(self):
        pass


MetadataWorkflow = ProfilerWorkflow = AutoClassificationWorkflow = _Workflow
'''


def _fake_metadata(root: Path) -> None:
    package = root / "metadata" / "workflow"
    package.mkdir(parents=True)
    (root / "metadata" / "__init__.py").write_text("")
    (package / "__init__.py").write_text("")
    for module in ("metadata", "profiler", "classification"):
        (package / f"{module}.py").write_text(FAKE_WORKFLOW)


def _config(record: Path, catalog: str, status: str = "WorkflowResultStatus.SUCCESS", failures=()) -> dict:
    return {"record": str(record), "status": status, "failures": list(failures),
            "source": {"serviceName": "starrocks_uat", "serviceConnection": {"config": {"databaseName": catalog}}}}


def test_each_workflow_runs_in_its_own_process(tmp_path):
    # OpenMetadata caches engines by URL; the catalogs differ only in init_command, so a second
    # workflow in one process reused the first one's catalog (Build and Test, 2026-12-17).
    # Called from a real ``__main__`` (as ``python -m lakehouse_openmetadata`` does): a spawned
    # child must not need anything from ``__main__`` (it failed so in Build and Test).
    _fake_metadata(tmp_path)
    record = tmp_path / "record.txt"
    configs = [_config(record, "lakehouse_uat"), _config(record, "default_catalog")]
    script = ("import json, sys\nfrom lakehouse_openmetadata.workflows import run_workflows\n"
              "run_workflows(json.loads(sys.stdin.read()), 'profiler')\n")
    package_root = str(ROOT / "infra/openmetadata")
    result = subprocess.run([sys.executable, "-c", script], input=json.dumps(configs), text=True, capture_output=True,
                            env={"PYTHONPATH": f"{tmp_path}:{package_root}", "PATH": "/usr/bin:/bin"}, timeout=120)
    assert result.returncode == 0, result.stderr[-2000:]
    rows = [line.split() for line in record.read_text().splitlines()]
    assert [catalog for _, catalog in rows] == ["lakehouse_uat", "default_catalog"]
    pids = {pid for pid, _ in rows}
    assert len(pids) == 2 and str(__import__("os").getpid()) not in pids


def test_a_workflow_that_does_not_succeed_stops_the_task(tmp_path, monkeypatch):
    _fake_metadata(tmp_path)
    monkeypatch.syspath_prepend(str(tmp_path))
    record = tmp_path / "record.txt"
    with pytest.raises(RuntimeError, match="lakehouse_uat ended with WorkflowResultStatus.FAILURE"):
        runner.run_workflows([_config(record, "lakehouse_uat", "WorkflowResultStatus.FAILURE"), _config(record, "default_catalog")], "samples")
    assert len(record.read_text().splitlines()) == 1


def test_any_failed_record_fails_the_workflow(tmp_path, monkeypatch):
    # OpenMetadata reported SUCCESS at 77% while the StarRocks FE restarted (Build and Test).
    _fake_metadata(tmp_path)
    monkeypatch.syspath_prepend(str(tmp_path))
    config = _config(tmp_path / "record.txt", "lakehouse_uat", failures=["starrocks_uat.lakehouse_uat.default_lhuat.tpch_orders"])
    with pytest.raises(RuntimeError, match="1 record\\(s\\) failed, first starrocks_uat.lakehouse_uat.default_lhuat.tpch_orders"):
        runner.run_workflows([config], "samples")


def _fake_docker(record: list[str], missing_networks: frozenset[str] = frozenset()):
    docker = types.ModuleType("docker")
    errors = types.ModuleType("docker.errors")
    errors.DockerException = type("DockerException", (Exception,), {})
    errors.NotFound = type("NotFound", (errors.DockerException,), {})
    docker.errors = errors

    class Container:
        def __init__(self, name):
            self.name = name

        def remove(self, force=False):
            record.append(f"remove {self.name}")

        def start(self):
            record.append(f"start {self.name}")

        def wait(self, timeout=None):
            return {"StatusCode": 0}

        def logs(self, **kwargs):
            return b"done"

    class Containers:
        def list(self, all=False, filters=None):
            record.append(f"list {sorted(filters['label'])}")
            return [Container("lakehouse-om-starrocks-profiler-prod-orphan")]

        def get(self, name):
            raise errors.NotFound(name)

        def create(self, name, **kwargs):
            return Container(name)

    class Network:
        def __init__(self, name):
            self.name = name

        def connect(self, container):
            record.append(f"connect {self.name}")

    def get_network(name):
        if name in missing_networks:
            raise errors.NotFound(name)
        return Network(name)

    class Client:
        def __init__(self, base_url):
            self.containers, self.networks = Containers(), types.SimpleNamespace(get=get_network)

        def close(self):
            pass

    docker.DockerClient = Client
    return docker


def test_a_task_removes_leftover_sync_containers_first(monkeypatch):
    # A task Airflow killed left its container running beside the next task (Build and Test).
    module = load_dag_module()
    record: list[str] = []
    monkeypatch.setitem(sys.modules, "docker", _fake_docker(record))
    monkeypatch.setenv("LAKEHOUSE_HOST_ROOT", "/repo")
    module.run_task("lineage", run_id="manual__x")
    name = module.container_name("lineage", None, "manual__x")
    assert record[0] == f"list ['lakehouse-local.dag-id={module.DAG_ID}', 'lakehouse-local.role={module.ROLE_LABEL}']"
    assert record[1] == "remove lakehouse-om-starrocks-profiler-prod-orphan"
    assert record[-2:] == [f"start {name}", f"remove {name}"]


def test_agents_runs_without_the_librechat_network_until_it_exists(monkeypatch):
    # LibreChat never started: no network yet; the task still runs and skips by itself (BR-A7).
    module = load_dag_module()
    record: list[str] = []
    monkeypatch.setitem(sys.modules, "docker", _fake_docker(record, frozenset({module.LIBRECHAT_NETWORK})))
    monkeypatch.setenv("LAKEHOUSE_HOST_ROOT", "/repo")
    module.run_task("agents", run_id="manual__x")
    assert record[-2:] == [f"start {module.container_name('agents', None, 'manual__x')}",
                           f"remove {module.container_name('agents', None, 'manual__x')}"]
    record.clear()
    monkeypatch.setitem(sys.modules, "docker", _fake_docker(record))
    module.run_task("agents", run_id="manual__y")
    assert f"connect {module.LIBRECHAT_NETWORK}" in record


def test_a_missing_required_network_still_fails(monkeypatch):
    module = load_dag_module()
    record: list[str] = []
    fake = _fake_docker(record, frozenset({module.IDENTITY_NETWORK}))
    monkeypatch.setitem(sys.modules, "docker", fake)
    monkeypatch.setenv("LAKEHOUSE_HOST_ROOT", "/repo")
    with pytest.raises(fake.errors.NotFound):
        module.run_task("access", run_id="manual__z")
