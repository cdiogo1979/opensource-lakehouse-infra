"""The broker releases the slots of runs Airflow reports finished (FR-1 to FR-4, 20261205-broker-run-reconcile).

The contract tests need only the standard library. The behavioural tests fake Keycloak
and the Airflow API (including dagRuns) and run in the broker image with
scripts/verify/broker-unit-tests.sh.
"""

import asyncio
import json
import re
import uuid
from datetime import timedelta
from pathlib import Path
from urllib.parse import unquote

import pytest

ROOT = Path(__file__).resolve().parents[2]
SOURCE = (ROOT / "infra/airflow-token-broker/app.py").read_text(encoding="utf-8")


def test_compose_sets_the_reconcile_interval():
    compose = (ROOT / "compose.airflow.yml").read_text(encoding="utf-8")
    broker = compose[compose.index("  airflow-token-broker:\n"):]
    assert "AIRFLOW_BROKER_RECONCILE_SECONDS: ${AIRFLOW_BROKER_RECONCILE_SECONDS:-300}" in broker


def test_the_listing_is_documented_and_carries_no_secret():
    spec = (ROOT / "infra/airflow-token-broker/openapi.yaml").read_text(encoding="utf-8")
    assert "operationId: listRuns" in spec
    listing = spec[spec.index("    RunListing:"):spec.index("    AccessTokenResponse:")]
    assert not re.search(r"run_handle|capability|token", listing)
    body = SOURCE[SOURCE.index("def _active_listing"):SOURCE.index("@app.get(\"/health/live\"")]
    assert not re.search(r"run_handle|capability|verifier|token", body)


def test_release_and_refusal_logs_carry_no_secret():
    for line in re.findall(r"LOGGER\.(?:info|warning)\((.+?)\)\n", SOURCE, re.S):
        assert "password" not in line and "capability" not in line and "run_handle" not in line


fastapi = pytest.importorskip("fastapi")
httpx = pytest.importorskip("httpx")
from fastapi.testclient import TestClient  # noqa: E402
from test_token_broker_writers import CONTROL, WRITERS, FakeUpstreams, load_broker_app  # noqa: E402

DAG = "default-main-airflow_audit"
CAPACITY = 10


class FakeAirflowRuns(FakeUpstreams):
    """Adds GET /api/v2/dags/{dag}/dagRuns/{run}: a state per run, or a status for all."""

    def __init__(self):
        super().__init__()
        self.dags = {DAG: "default-main"}
        self.run_states = {}
        self.run_status = None
        self.run_lookups = []

    def __call__(self, request):
        path = request.url.path
        if "/dagRuns/" in path:
            run_id = unquote(request.url.raw_path.decode().rsplit("/", 1)[1])
            self.run_lookups.append(run_id)
            if self.run_status:
                return httpx.Response(self.run_status)
            if run_id not in self.run_states:
                return httpx.Response(404, json={"detail": "not found"})
            return httpx.Response(200, json={"dag_run_id": run_id, "state": self.run_states[run_id]})
        return super().__call__(request)


@pytest.fixture(scope="module")
def broker(tmp_path_factory):
    base = tmp_path_factory.mktemp("broker-reconcile")
    writers = base / "writers"
    writers.mkdir()
    (writers / "writers.json").write_text(json.dumps(WRITERS))
    for entry in WRITERS.values():
        (writers / entry["password_file"]).write_text(f"pw-{entry['username']}")
    secrets = {"AIRFLOW_BROKER_CONTROL_TOKEN_FILE": CONTROL, "KEYCLOAK_WRITER_CLIENT_SECRET_FILE": "s" * 20,
               "AIRFLOW_BROKER_VIEWER_PASSWORD_FILE": "v" * 20}
    patch = pytest.MonkeyPatch()
    for name, value in secrets.items():
        (base / name).write_text(value)
        patch.setenv(name, str(base / name))
    patch.setenv("AIRFLOW_BROKER_WRITERS_DIR", str(writers))
    patch.setenv("AIRFLOW_BROKER_MAX_ACTIVE_RUNS", str(CAPACITY))
    patch.setenv("AIRFLOW_BROKER_RECONCILE_SECONDS", "0")  # the sweep is called directly
    module = load_broker_app()
    fake = FakeAirflowRuns()
    with TestClient(module.app) as client:
        module.app.state.http = httpx.AsyncClient(transport=httpx.MockTransport(fake))
        yield client, fake, module
    patch.undo()


@pytest.fixture
def fresh(broker):
    """An empty broker, no grace period, and a reset fake Airflow."""
    client, fake, module = broker
    state = client.app.state
    state.registrations_by_key.clear()
    state.registrations_by_handle.clear()
    state.reconcile_grace = timedelta(0)
    fake.__init__()
    return client, fake, module


AUTH = {"Authorization": f"Bearer {CONTROL}"}


def register(client, run_id=None):
    return client.post("/v1/runs", json={"dag_id": DAG, "run_id": run_id or f"scheduled__{uuid.uuid4().hex}+00:00"}, headers=AUTH)


def reconcile(client, module):
    return client.portal.call(module._reconcile)


def released(module, reason):
    return module.RECONCILED.labels(reason)._value.get()


@pytest.mark.parametrize("state", ["success", "failed", None])
def test_a_finished_or_vanished_run_is_released(fresh, state):
    client, fake, module = fresh
    run_id = "scheduled__2026-12-04T23:35:00+00:00"
    body = register(client, run_id).json()
    if state:
        fake.run_states[run_id] = state
    reason = state or "missing"
    before = released(module, reason)
    assert reconcile(client, module) == 1
    assert released(module, reason) == before + 1
    assert fake.run_lookups == [run_id]  # ':' and '+' survive the URL
    assert client.get("/v1/runs", headers=AUTH).json()["active"] == []
    renewal = client.post("/v1/runs/token", json={"run_handle": body["run_handle"]},
                          headers={"Authorization": f"Bearer {body['renewal_capability']}"})
    assert renewal.status_code == 404
    assert register(client, run_id).status_code == 409  # a released run is never reactivated


@pytest.mark.parametrize("state", ["queued", "running"])
def test_an_unfinished_run_keeps_its_slot(fresh, state):
    client, fake, module = fresh
    run_id = "manual__1"
    register(client, run_id)
    fake.run_states[run_id] = state
    assert reconcile(client, module) == 0
    assert len(client.get("/v1/runs", headers=AUTH).json()["active"]) == 1


@pytest.mark.parametrize("status", [500, 503, 403])
def test_an_airflow_error_keeps_the_slot(fresh, status):
    client, fake, module = fresh
    register(client, "manual__1")
    fake.run_status = status
    assert reconcile(client, module) == 0
    assert len(client.app.state.registrations_by_handle) == 1


def test_an_unreachable_airflow_keeps_the_slot(fresh):
    client, fake, module = fresh
    register(client, "manual__1")

    def down(request):
        if "/dagRuns/" in request.url.path:
            raise httpx.ConnectTimeout("timeout")
        return fake(request)

    client.app.state.http = httpx.AsyncClient(transport=httpx.MockTransport(down))
    try:
        assert reconcile(client, module) == 0
    finally:
        client.app.state.http = httpx.AsyncClient(transport=httpx.MockTransport(fake))
    assert len(client.app.state.registrations_by_handle) == 1


def test_a_young_registration_is_not_checked(fresh):
    client, fake, module = fresh
    client.app.state.reconcile_grace = timedelta(seconds=60)
    register(client, "manual__1")  # Airflow would answer 404: not yet visible
    assert reconcile(client, module) == 0
    assert fake.run_lookups == []


def test_a_full_broker_releases_finished_runs_before_refusing(fresh):
    client, fake, module = fresh
    run_ids = [f"scheduled__{n}" for n in range(CAPACITY)]
    for run_id in run_ids:
        assert register(client, run_id).status_code == 201
        fake.run_states[run_id] = "running"
    assert register(client).status_code == 429  # every slot held by an unfinished run
    fake.run_states[run_ids[3]] = "failed"
    assert register(client, "scheduled__new").status_code == 201
    listing = client.get("/v1/runs", headers=AUTH).json()
    assert listing["capacity"] == CAPACITY
    assert [item["run_id"] for item in listing["active"]] == [r for r in run_ids if r != run_ids[3]] + ["scheduled__new"]


def test_the_listing_needs_the_control_credential_and_shows_no_secret(fresh):
    client, fake, module = fresh
    body = register(client, "manual__1").json()
    assert client.get("/v1/runs").status_code == 401
    assert client.get("/v1/runs", headers={"Authorization": "Bearer " + "x" * 40}).status_code == 401
    listing = client.get("/v1/runs", headers=AUTH)
    assert listing.status_code == 200
    (item,) = listing.json()["active"]
    assert set(item) == {"dag_id", "run_id", "created_at", "expires_at"}
    text = listing.text
    assert body["run_handle"] not in text and body["renewal_capability"] not in text and body["access_token"] not in text


def test_the_gauge_follows_the_held_slots(fresh):
    client, fake, module = fresh
    gauge = lambda: client.get("/metrics").text  # noqa: E731
    register(client, "manual__1")
    register(client, "manual__2")
    assert re.search(r"^airflow_broker_active_runs 2\.0$", gauge(), re.M)
    fake.run_states["manual__1"] = "success"
    fake.run_states["manual__2"] = "running"
    reconcile(client, module)
    assert re.search(r"^airflow_broker_active_runs 1\.0$", gauge(), re.M)


def test_the_sweep_releases_on_its_own(fresh):
    client, fake, module = fresh
    register(client, "manual__1")
    fake.run_states["manual__1"] = "success"
    client.app.state.reconcile_seconds = 0.05

    async def one_sweep():
        task = asyncio.create_task(module._reconcile_forever())
        for _ in range(100):
            await asyncio.sleep(0.02)
            if not client.app.state.registrations_by_handle:
                break
        task.cancel()

    client.portal.call(one_sweep)
    client.app.state.reconcile_seconds = 0
    assert client.app.state.registrations_by_handle == {}
