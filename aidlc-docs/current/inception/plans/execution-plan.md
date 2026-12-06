# Execution Plan: DAG Processor Callback Stats (`20261206-dag-processor-callback-stats`)

## Detailed Analysis Summary

### Transformation Scope
- **Transformation type:** single component, the Airflow image (`infra/airflow`). The patch is used only by the `airflow-dag-processor` service.
- **Primary changes:**
  - a new `infra/airflow/airflow_local_settings.py` that installs a version-guarded wrapper around `DagFileProcessorManager._collect_results`;
  - the wrapper drops callback-only `_file_stats` entries that hide a file's real parse time (FR-1 to FR-3);
  - the Dockerfile copies the module to `/opt/airflow/config/`, which Airflow puts on `sys.path` and imports at start-up (`settings.import_local_settings`).
- **Related components:**
  - every Airflow service imports the module. It defines `__all__ = []`, so it adds nothing to `airflow.settings`, and it touches only the manager class.
  - `scripts/verify/dag-factory-tests.sh`, the image test run, gains the new test file.

### Change Impact Assessment
- **User-facing changes:** operator-facing only. No nonstop re-parse after a sleep, plus new log lines.
- **Structural changes:** none. No new service, mount, port, secret or identity.
- **Data model changes:** none. The change only touches in-memory bookkeeping.
- **API changes:** none.
- **NFR impact:** positive.
  - The cleanup is a pass over `_file_stats`, which holds 4 files today, once per loop iteration of about 1 s.
  - In the failure case it saves about 1.4 CPU cores and about 2,500 Postgres bulk writes per 10 minutes.

### Component Relationships
```text
scheduler --(task callback, bundle_version = run commit)--> dag-processor manager
                                                              |
                                      _collect_results (wrapped by airflow_local_settings)
                                                              |
                                  drop callback-only stat that shadows the parsed one
                                                              |
                                      prepare_file_queue honours min_file_process_interval
```

### Risk Assessment
- **Risk level:** low.
  - The patch removes only entries that have no finish time while a sibling for the same file has one. Upstream would ignore such an entry, except for the shadowing bug.
  - A non-3.3.2 Airflow skips the patch.
- **Rollback complexity:** easy. Remove the module, or rebuild the image from the previous commit.
- **Testing complexity:** low. A real `DagFileProcessorManager(max_runs=-1)` with hand-set `_file_stats` reproduces the bug without a database, as shown on 2026-12-06.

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
- [x] **Workspace Detection** (COMPLETED)
- [x] **Reverse Engineering** (SKIPPED): the canonical knowledge describes the Airflow services and image.
- [x] **Requirements Analysis** (COMPLETED, approved 2026-12-06)
- [x] **User Stories** (SKIPPED): an operator-facing fix inside one component.
- [x] **Execution Plan** (COMPLETED)
- [ ] **Application Design:** SKIP. No new component. The module lives inside the existing Airflow image boundary.
- [ ] **Units Generation:** SKIP. There is one unit.

### CONSTRUCTION PHASE
- [ ] **Functional Design:** SKIP. FR-1 states the drop rule completely: one condition per entry and per `presence_key`.
- [ ] **NFR Requirements and NFR Design:** SKIP. The security points are settled in the requirements and checked at Code Generation: no new secret or privilege, and log lines name only the bundle and file.
- [ ] **Infrastructure Design:** SKIP. The only change is one file copied into an existing image.
- [ ] **Code Generation:** EXECUTE.
  - Code:
    - `infra/airflow/airflow_local_settings.py`, the patch;
    - `infra/airflow/Dockerfile`, which copies it to `/opt/airflow/config/`.
  - Tests:
    - `tests/airflow/test_dag_processor_callback_stats.py`, new, run in the image (FR-4a to FR-4c);
    - a Dockerfile contract assertion in `tests/airflow/test_airflow_images.py` (FR-4d);
    - `scripts/verify/dag-factory-tests.sh`, which gains the new file.
  - Docs and knowledge (FR-5).
- [ ] **Build and Test:** EXECUTE.
  - Run the host tests.
  - Rebuild the Airflow image from the branch under a test tag, leaving the running `3.3.2` tag untouched, and run the image tests in it.
  - Check that the patch-installed log line appears when `airflow dag-processor` starts in the test image.

### DEPLOY PHASE
- [ ] **Deploy:** EXECUTE. Prepare `pr_request.md` and `deploy_instructions.md`:
  1. Merge.
  2. Wait until no run is in flight.
  3. Fast-forward the main checkout and run `start-airflow`, which rebuilds the Airflow image and recreates the services.
  4. Check that the "patch installed" log line appears.
  5. Check the DAG processor's parse rate, and check it again after the next sleep that causes a heartbeat timeout.

## Canonical Knowledge Impact Inventory

| Canonical path | Action | Requirement and owning component | Reason |
|---|---|---|---|
| `aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/airflow-workflows.md` | UPDATE | FR-1, FR-2, FR-5; Airflow services | Records the callback-stats patch: what it fixes, the 3.3.2 version guard, and when to remove it. |
| `aidlc-docs/knowledge/opensource-lakehouse-infra/application-design.md` | UPDATE | FR-2; Airflow image | The Airflow image inventory gains `airflow_local_settings.py`. |
| Other `functional-design/*.md` | RETAIN | — | Not affected. |
| `docs/reference/operations.md` | UPDATE | FR-5 | Adds the symptom (DAG processor CPU, log flood), the patch, and a restart as the fallback. |
| `docs/reference/airflow.md` | UPDATE | FR-5 | One line in the image or DAG processor description pointing to the patch. |

## Package Change Sequence
1. Patch module and Dockerfile copy.
2. Tests: image-run tests, Dockerfile contract, verify script.
3. Docs and knowledge.

All three go in one PR.

## Success Criteria
- **Primary goal:** after a heartbeat-timeout callback, each bundle file is parsed again at most every `min_file_process_interval`, and there's no nonstop loop.
- **Key deliverables:** the patch module, the image copy, tests, docs and knowledge.
- **Quality gates:**
  - the host and image tests pass;
  - the test image logs "patch installed";
  - DOC-01 sweep: the knowledge base and docs describe the patch consistently;
  - the security baseline holds, with no new secret, privilege or mount.
- **Release handoff:** the PR request plus ordered deploy instructions (`start-airflow` with no run in flight).
