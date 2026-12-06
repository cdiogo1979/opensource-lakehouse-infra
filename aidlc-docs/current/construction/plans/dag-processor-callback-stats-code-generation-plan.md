# Code Generation Plan: DAG Processor Callback Stats (`20261206-dag-processor-callback-stats`)

- **Unit:** the Airflow image (`infra/airflow`). It is the only unit.
- **Requirements:** FR-1 to FR-5 in `inception/requirements/requirements.md`.
- **Execution plan:** `inception/plans/execution-plan.md`.
- **Worktree:** `../infra-dag-processor`, branch `dag-processor-callback-stats`.

## Design decisions

- **D1: Wrap, don't edit.**
  - The fix wraps `DagFileProcessorManager._collect_results`, which is where callback-only stats are written. After the original method runs, the wrapper drops shadowing entries.
  - No file under `site-packages` is changed, so rebuilding the image with the module removed restores upstream behaviour.
- **D2: Only the DAG processor installs it.**
  - `airflow_local_settings.py` is imported by every Airflow process. It installs the patch only when the process is `airflow dag-processor` (`sys.argv[1] == "dag-processor"`), so the API server, scheduler, triggerer and task processes don't import the manager.
  - A probe on 2026-12-06, run in a throwaway container from the current image, showed the manager imports cleanly from local settings during Airflow's start-up.
- **D3: Version guard.**
  - The patch installs only when `airflow.__version__ == "3.3.2"` and the manager class has `_collect_results`. On any other version it logs a warning and does nothing.
  - An install twice is a no-op, detected by a marker attribute on the wrapper.
- **D4: The drop rule (FR-1).** It is a pure function, `drop_shadowing_callback_stats(file_stats)`. It removes every entry where both hold:
  - `last_finish_time is None`;
  - another entry with the same `presence_key` has a `last_finish_time`.

  It returns the removed entries for logging. A lone callback-only entry is kept.
- **D5: No namespace leak.** The module sets `__all__ = []`, so Airflow's `import_local_settings` copies nothing into `airflow.settings`.
- **D6: Errors never stop the processor.**
  - If the cleanup raises inside the wrapper, the exception is logged and the original result is returned, so the patch can never break parsing.
  - If installation fails, it logs a warning and Airflow starts unpatched.

## Security check points

- No secret, credential, port, mount or privilege is added.
- Log lines contain only the bundle name, the relative file path and the Airflow version.
- The module is copied with mode 644 and owned by `airflow:root`, like the other files in `/opt/airflow/`.

## Steps

- [x] **1.** Create `infra/airflow/airflow_local_settings.py`, covering D1 to D6, FR-1 to FR-3:
  - a docstring with the cause and the removal condition (an Airflow version other than 3.3.2, or an upstream fix);
  - `drop_shadowing_callback_stats`, `install(version=None, *, manager_cls=None)` and the guarded call at import.
- [x] **2.** `infra/airflow/Dockerfile`: copy the module to `/opt/airflow/config/airflow_local_settings.py` (`--chown=airflow:root --chmod=644`) (FR-2).
- [x] **3.** Create `tests/airflow/test_dag_processor_callback_stats.py`, run in the Airflow image (FR-4a to FR-4c), with these tests:
  - **Reproduction:** a real `DagFileProcessorManager(max_runs=-1)` holding a parsed entry and a later callback-only entry with a `bundle_version`.
    - Unpatched, `prepare_file_queue` re-queues the file right after a parse.
    - After the patched cleanup, it does not.
  - **Through the wrapper:** `install()` on a subclass, then `_collect_results` with no processors drops the shadowing entry, logs it, and leaves the queue empty.
  - **Lone entry:** a callback-only entry with no sibling is kept.
  - **Other version:** `install(version="3.4.0")` returns False, logs a warning and leaves the method untouched.
  - **Idempotent:** a second `install()` doesn't wrap twice.
  - **Command gate:** importing the module under a non-`dag-processor` `argv` doesn't patch.
  - **Cleanup error:** an exception in the cleanup is logged and doesn't propagate.
- [x] **4.** `tests/airflow/test_airflow_images.py`: add a contract test that the Dockerfile copies `airflow_local_settings.py` into `/opt/airflow/config/` (FR-4d).
- [x] **5.** `scripts/verify/dag-factory-tests.sh`: add the new test file to the image test run.
- [x] **6.** `docs/reference/operations.md`: add a "DAG processor re-parse loop" section covering the symptom, the patch's log lines, and a restart as the fallback (FR-5).
- [x] **7.** `docs/reference/airflow.md`: add one line on the DAG processor patch (FR-5).
- [x] **8.** Knowledge `functional-design/airflow-workflows.md`: add the callback-stats patch, its version guard and its removal condition (FR-5).
- [x] **9.** Knowledge `application-design.md`: add `airflow_local_settings.py` to the Airflow image inventory (FR-2).
- [x] **10.** Run the host tests and the image tests from the current image with the module mounted. The full rebuild belongs to Build and Test.
- [x] **11.** DOC-01 sweep across `aidlc-docs/` and `docs/` for DAG processor and re-parse wording.

## Results (2026-12-06)

- **Host suite:** 851 passed, 5 skipped. `tests/jupyterhub/test_unit2_token_broker.py` was ignored: it can't be collected on the host because `tornado` is missing, the same as on main.
- **Airflow image run** (`scripts/verify/dag-factory-tests.sh`, current `local/lakehouse-airflow:3.3.2` with the repository mounted): 155 passed, 13 of them new.
- **Docs links:** 26 files, none broken.
- **DOC-01 sweep:**
  - The patch is described the same way in `docs/reference/operations.md`, `docs/reference/airflow.md`, the knowledge `application-design.md` and `functional-design/airflow-workflows.md`.
  - No maintained artifact describes the loop without the patch.
- **Fixes made during generation:**
  - The tests use the standard library's UTC clock, avoiding the deprecated `airflow.utils.timezone.utcnow`.
  - They skip on the host with `importorskip`, like `test_dag_factory.py`.
  - The Dockerfile contract test compares against the last `USER airflow` line.

## Changes during Build and Test (DOC-02)

- [x] **12.** `infra/airflow/Dockerfile`: create `/opt/airflow/config` in the `mkdir` step. `COPY --chmod=644` had created it without the execute bit. The contract test in `test_airflow_images.py` now checks this.
- [x] **13.** `airflow_local_settings.py`: log "installed" on the first `_collect_results` call rather than at import, because Airflow configures logging after it imports local settings. Added the test `test_the_install_is_announced_once_on_the_first_call_after_logging_is_configured`, and updated the knowledge wording.
