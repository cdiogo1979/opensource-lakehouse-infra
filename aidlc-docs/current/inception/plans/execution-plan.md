# Execution Plan — Broker Run Reconcile (`20261205-broker-run-reconcile`)

## Detailed Analysis Summary

### Transformation Scope
- **Transformation type**: single component (the Airflow writer token broker), plus one error message in the DAG factory.
- **Primary changes**:
  - the broker reconciles `ACTIVE` registrations against the Airflow run state, before a capacity refusal and on a timer;
  - it lists active registrations at `GET /v1/runs`;
  - it exports an active-run gauge and a reconcile counter;
  - it logs refusals and releases.
- **Related components**:
  - Airflow API: read-only, through the existing Viewer `lakehouse-broker`;
  - `infra/airflow/lakehouse_dags/factory.py`: the `create_cluster` error text for a 429;
  - `compose.airflow.yml` / `.env.example`: the new `AIRFLOW_BROKER_RECONCILE_SECONDS`, default 300.

### Change Impact Assessment
- **User-facing changes**: yes, operator-facing.
  - Finished runs no longer hold slots.
  - Active runs can be listed.
  - A `create_cluster` 429 names the cause.
- **Structural changes**: no. The broker already calls the Airflow API, so there's no new service, mount or identity.
- **Data model changes**: no. The in-memory `Registration` gains a release reason.
- **API changes**: yes, one additive endpoint, `GET /v1/runs`, behind the control credential, documented in `openapi.yaml`.
- **NFR impact**: small.
  - At most 10 Airflow reads per reconcile, with a 3-second timeout each, under the state lock.
  - The 5-minute sweep adds about 0.03 requests a second at full capacity.

### Component Relationships
```text
create_cluster / stop_cluster (scheduler)
        |  POST /v1/runs, DELETE /v1/runs/{h}, GET /v1/runs (control credential)
        v
airflow-token-broker --- GET /api/v2/dags/{dag}/dagRuns/{run} (Viewer, read-only) ---> airflow-api-server
        |
        +--- password grant (unchanged) ---> keycloak
```

### Risk Assessment
- **Risk level**: low to medium. A wrong release would cut a live run off from token renewal, which FR-3's fail-safe rules guard against:
  - only `success`, `failed` and 404 release a slot;
  - errors keep it;
  - a 60-second grace period applies.
- **Rollback complexity**: easy. Rebuild the broker from the previous commit; the state is in memory.
- **Testing complexity**: moderate. The fake Airflow upstream in `tests/airflow/test_token_broker_writers.py` gains a `dagRuns` route, and timing uses an injectable clock.

## Workflow Visualization

```mermaid
flowchart TD
    Start(["User Request"])
    subgraph INCEPTION["INCEPTION PHASE"]
        WD["Workspace Detection<br/><b>COMPLETED</b>"]
        RE["Reverse Engineering<br/><b>SKIP</b>"]
        RA["Requirements Analysis<br/><b>COMPLETED</b>"]
        US["User Stories<br/><b>SKIP</b>"]
        WP["Workflow Planning<br/><b>COMPLETED</b>"]
        AD["Application Design<br/><b>SKIP</b>"]
        UG["Units Generation<br/><b>SKIP</b>"]
    end
    subgraph CONSTRUCTION["CONSTRUCTION PHASE"]
        FD["Functional Design<br/><b>SKIP</b>"]
        NFRA["NFR Requirements<br/><b>SKIP</b>"]
        NFRD["NFR Design<br/><b>SKIP</b>"]
        ID["Infrastructure Design<br/><b>SKIP</b>"]
        CG["Code Generation<br/><b>EXECUTE</b>"]
        BT["Build and Test<br/><b>EXECUTE</b>"]
    end
    subgraph DEPLOY["DEPLOY PHASE"]
        Deploy["Deploy<br/><b>PREPARE HANDOFF</b>"]
    end
    Start --> WD
    WD --> RA
    RA --> WP
    WP --> CG
    CG --> BT
    BT --> Deploy
    Deploy --> End(["Complete"])
```

Text alternative:
- Workspace Detection, Requirements Analysis and Workflow Planning are done.
- Code Generation, Build and Test, and the Deploy handoff follow.
- Every other stage is skipped.

## Phases to Execute

### INCEPTION PHASE
- [x] Workspace Detection (COMPLETED)
- [x] Reverse Engineering (SKIPPED): the canonical knowledge describes the broker and the factory.
- [x] Requirements Analysis (COMPLETED)
- [x] User Stories (SKIPPED): an operator-facing fix inside one component.
- [x] Execution Plan (COMPLETED)
- [ ] Application Design: SKIP. No new component; the broker's boundary and its Airflow dependency already exist.
- [ ] Units Generation: SKIP. One unit.

### CONSTRUCTION PHASE
- [ ] Functional Design: SKIP. FR-1 to FR-3 state the release, keep and timing rules completely; the logic is a small state transition.
- [ ] NFR Requirements and NFR Design: SKIP. The security points (credential-gated listing, no secrets, read-only Viewer) are settled in the requirements and checked at Code Generation.
- [ ] Infrastructure Design: SKIP. One new environment variable on an existing service.
- [ ] Code Generation: EXECUTE.
  - `infra/airflow-token-broker/app.py`: reconcile, sweep task, `GET /v1/runs`, metrics, logs.
  - `infra/airflow-token-broker/openapi.yaml`.
  - `compose.airflow.yml` and `.env.example`: `AIRFLOW_BROKER_RECONCILE_SECONDS`.
  - `infra/airflow/lakehouse_dags/factory.py`: the 429 message, which must not echo response details.
  - Tests in `tests/airflow/test_token_broker_writers.py` (or a new `test_token_broker_reconcile.py`) and the factory test.
  - Docs.
- [ ] Build and Test: EXECUTE.
  - Host tests.
  - Broker image tests.
  - Broker image rebuild and live check: with no run in flight, `GET /v1/runs` returns empty; a manual run registers, appears in the list and is released after it finishes.

### DEPLOY PHASE
- [ ] Deploy: EXECUTE. Prepare `pr_request.md` and `deploy_instructions.md`: rebuild and recreate `airflow-token-broker` with no run in flight, then fast-forward main and run `start-airflow` for the factory change.

## Canonical Knowledge Impact Inventory

| Canonical path | Action | Requirement and owning component | Reason |
|---|---|---|---|
| `aidlc-docs/knowledge/opensource-lakehouse-infra/application-design.md` | UPDATE | FR-1, FR-2, FR-4; broker | Step 5 ("Run state also expires on its own") gains the reconcile release, and the broker paragraph gains `GET /v1/runs` and the sweep setting. |
| `aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/airflow-workflows.md` | UPDATE | FR-1, FR-4d; DAG factory and broker | The `stop_cluster` note ("registration until expiry") and the paused-DAG note change to "until Airflow reports the run finished", and the `create_cluster` 429 message is added. |
| `aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/lakehouse-product-access.md` | RETAIN | Writer selection | Writer and bundle rules are unchanged. |
| Other `functional-design/*.md` | RETAIN | — | Not affected. |
| `docs/reference/airflow.md`, `docs/reference/operations.md`, `docs/security.md` | UPDATE (where they describe broker expiry or capacity) | FR-5 | Operator docs: the release rule and how to list active runs. |

## Package Change Sequence
1. Broker (`app.py`, `openapi.yaml`, compose setting) and its tests.
2. Factory message and its test.
3. Docs and knowledge.

All of this goes in one PR, and the broker change works without the factory change.

## Success Criteria
- **Primary goal**: a run that ends without revoking no longer holds a broker slot past the next reconcile, at most 5 minutes later or immediately when capacity is reached.
- **Key deliverables**: the reconcile logic, `GET /v1/runs`, metrics and logs, a clear 429 in task logs, tests, and docs and knowledge.
- **Quality gates**:
  - host and broker-image tests pass;
  - the live check passes;
  - DOC-01 sweep: no "until expiry" wording remains in the maintained docs;
  - the security baseline holds: the listing returns no secrets and needs the control credential.
- **Release handoff**: the PR request plus ordered deploy instructions (broker recreate with no run in flight).
