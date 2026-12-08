# Intent Summary: DAG Processor Callback Stats

## Intent
DAG Processor Callback Stats (`20261206-dag-processor-callback-stats`)

## Objective
The DAG processor drops the callback-only file stats that hide a file's real parse time, so a task-failure callback after a Mac sleep no longer makes it re-parse a bundle file nonstop.

## Date
2026-12-08

## Scope
infra/airflow/airflow_local_settings.py (new), infra/airflow/Dockerfile, tests/airflow/test_dag_processor_callback_stats.py (new) and test_airflow_images.py, scripts/verify/dag-factory-tests.sh, docs (reference/operations.md, reference/airflow.md), knowledge. Excluded: an upstream Airflow fix or upgrade, the heartbeat-timeout task failures themselves, preventing host sleep.

## Units / workstreams
Airflow DAG processor

## Major requirements
- FR-1 drop a _file_stats entry without last_finish_time when another entry for the same presence_key has one; keep a lone callback-only entry.
- FR-2 ship it as airflow_local_settings.py in the image, installed only in airflow dag-processor and only on Airflow 3.3.2; otherwise warn and change nothing.
- FR-3 log install, skip and each dropped entry; a cleanup error is logged and parsing continues.
- FR-4 tests in the Airflow image incl. a reproduction on the real 3.3.2 manager; FR-5 docs and knowledge.

## Architecture and design decisions
- Patch the stats cleanup through Airflow's local-settings hook rather than upgrading Airflow, restarting on a timer or changing the bundle version of callbacks.
- Version guard: a different Airflow version skips the patch and the tests fail, forcing a keep-or-remove decision.

## Implementation decisions
- Wrap DagFileProcessorManager._collect_results and clean up after the original call; install is idempotent via a marker attribute.
- __all__ is empty so nothing leaks into airflow.settings; the install is announced on the first loop because logging is not configured at import.
- The Dockerfile creates /opt/airflow/config before the COPY, since COPY --chmod=644 created it without the execute bit.

## Deviations
- Two defects (config folder mode, lost install log) were found and fixed in Build and Test with the built image.
- Closed with a user-accepted verification waiver: the live drop after a sleep-induced failure was not observed.

## Verification
Waived by the user 2026-12-08, not passed. Verified: construction/build-and-test/build-and-test-summary.md (host 851 passed, Airflow image 156 passed incl. the loop reproduction; dag-processor logs the patch, scheduler does not; 3.4.0 skips); live after PR #18 and start-airflow on 2026-12-06 16:45 the patch was installed in the running DAG processor, files parsed every 30 s, CPU 0.7%, no errors. Limitation: the live drop of a callback-only stat after a sleep that fails a task was not observed; Rancher and Airflow were stopped on 2026-12-07.

## Canonical documents updated
- aidlc-docs/knowledge/opensource-lakehouse-infra/application-design.md
- aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/airflow-workflows.md

## Superseded decisions
- Recovery from the re-parse loop was a manual dag-processor restart; the patch now prevents the loop and the restart remains the documented fallback.

## Archived artifacts
- aidlc-docs/archive/20261206-dag-processor-callback-stats/full-artifacts/aidlc-docs/current/inception/requirements/requirements.md
- aidlc-docs/archive/20261206-dag-processor-callback-stats/full-artifacts/aidlc-docs/current/inception/plans/execution-plan.md
- aidlc-docs/archive/20261206-dag-processor-callback-stats/full-artifacts/aidlc-docs/current/construction/plans/dag-processor-callback-stats-code-generation-plan.md
- aidlc-docs/archive/20261206-dag-processor-callback-stats/full-artifacts/aidlc-docs/current/construction/build-and-test/build-and-test-summary.md
- aidlc-docs/archive/20261206-dag-processor-callback-stats/full-artifacts/aidlc-docs/current/deploy/pr_request.md
- aidlc-docs/archive/20261206-dag-processor-callback-stats/full-artifacts/aidlc-docs/current/deploy/deploy_instructions.md
- aidlc-docs/archive/20261206-dag-processor-callback-stats/full-artifacts/infra/airflow/airflow_local_settings.py
- aidlc-docs/archive/20261206-dag-processor-callback-stats/full-artifacts/infra/airflow/Dockerfile
- aidlc-docs/archive/20261206-dag-processor-callback-stats/full-artifacts/tests/airflow/test_dag_processor_callback_stats.py
- aidlc-docs/archive/20261206-dag-processor-callback-stats/full-artifacts/tests/airflow/test_airflow_images.py

## Archive
- Full artifacts and audit snapshot: `aidlc-docs/archive/20261206-dag-processor-callback-stats/full-artifacts/`
