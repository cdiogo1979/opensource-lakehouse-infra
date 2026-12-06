# Requirements: DAG Processor Callback Stats (`20261206-dag-processor-callback-stats`)

**Request:** "open an infra intent for the dag processor fix". The DAG processor must stop re-parsing a bundle file nonstop after a task-failure callback, so that a Mac sleep no longer costs about 1.5 CPU cores until someone restarts the processor.

## Cause (measured 2026-12-06)

### Symptom

- **When:** twice in two days, each time after the Mac slept while audit runs were in flight:
  - 2026-12-05 from 18:07 UTC;
  - 2026-12-06 from about 11:44 UTC (the log shows "Heartbeat recovered after 3777.81 seconds").
- **What:** `airflow-dag-processor` re-parsed `lakehouse.py` of `audit-main` and `audit-uat` several times a second instead of every `min_file_process_interval` (30 s).
  - It used about 140% CPU and wrote about 3,000 "setting next dagrun info" log lines a minute.
  - Each pass bulk-wrote all 14 DAGs to Postgres, 1,500 to 2,700 bulk writes per 10 minutes.
- **What was not affected:** `default-main` and `default-uat` kept the 30 s interval.
- **Fix used both times:** a processor restart.

### Mechanism (Airflow 3.3.2, `airflow/dag_processing/manager.py`)

1. **Heartbeat timeouts create callbacks.** While the Mac sleeps, running tasks miss their heartbeats. The scheduler fails them with a heartbeat timeout and sends a task callback request to the DAG processor, even though no DAG defines a callback.
   - 51 audit task instances failed this way on 2026-12-06 between 07:43 and 12:12 UTC.
   - No default-bundle task failed, which explains why only the audit bundles looped.
2. **The callback gets its own `DagFileInfo`.** `_add_callback_to_queue` builds one with `bundle_version=request.bundle_version`. That is the run's git commit (for example `076edb4d…` for `audit-main`). The processor's own file entries for the GitDagBundle tracking checkout carry `bundle_version=None`.
   - `DagFileInfo` equality includes `bundle_version`, so the callback adds a second `_file_stats` key for the same file.
3. **The callback entry has no finish time.** After callback-only processing, `process_parse_results` stores a `DagFileStat` with `last_finish_time=None` by design ("don't update timestamps"), under that second key.
4. **The callback entry hides the real one.** `prepare_file_queue` builds `{file.presence_key: stat for file, stat in self._file_stats.items()}`. The callback entry was inserted later, so it wins for the shared `presence_key` (`bundle_name`, `rel_path`).
   - The file therefore always looks never-parsed, and is queued again every time the queue empties, about once a second.
   - Regular parses update the original entry, so the callback entry is never replaced.
   - `handle_removed_files` keeps it, because the file is still present.
   - Only a restart drops it, since `_file_stats` lives in memory.

### Reproduction

The mechanism was reproduced on 2026-12-06 against the installed Airflow 3.3.2 in the running image:
- a real `DagFileProcessorManager` with `max_runs=-1`;
- one parsed entry, then one callback-only entry with a `bundle_version`.

| State | Files queued again right after a parse |
|---|---|
| Parsed entry only | 0 |
| After the callback entry is added, on each of three passes | 1 |

### Upstream

A search on 2026-12-06 found no upstream report or fix. Airflow 3.3.2 is the pinned image (`apache/airflow:slim-3.3.2-python3.10`).

## Functional requirements

- **FR-1: Drop shadowing callback stats.** The DAG processor removes a `_file_stats` entry when both hold:
  - its `last_finish_time` is `None`;
  - another entry with the same `presence_key` has a `last_finish_time`.

  The cleanup runs after each `_collect_results`, so a callback is processed once and the file returns to the normal `min_file_process_interval`. A file whose only entry is callback-only is left alone, so a versioned callback before the first parse still behaves as upstream.
- **FR-2: Where the patch lives.** The patch is a small module installed through Airflow's supported local-settings hook (`airflow_local_settings.py`), copied into the Airflow image.
  - It wraps `DagFileProcessorManager._collect_results`. It doesn't edit Airflow's files.
  - It applies only when the Airflow version is `3.3.2` and the manager has the attributes it relies on.
  - Otherwise it logs a warning and changes nothing. A version bump then turns the patch off, and the FR-4 test fails, prompting a decision on whether it's still needed.
- **FR-3: Visibility.**
  - The processor logs one line when the patch is installed (or skipped, with the reason).
  - It logs an info line each time it drops an entry, naming the bundle and file.
- **FR-4: Tests** in the Airflow image (the dag-factory/image test run):
  - (a) the reproduction above, using the real manager, re-queues the file when the patch is off and doesn't when it is on;
  - (b) a lone callback-only entry is kept;
  - (c) the patch skips with a warning on a different Airflow version;
  - (d) a contract test that the image ships the module where Airflow imports it.
- **FR-5: Docs and knowledge.**
  - `docs/reference/operations.md` describes the symptom (DAG processor CPU, log flood) and the restart as the fallback.
  - The knowledge base (`functional-design/airflow-workflows.md`) records the callback-stats patch and when it can be removed.

## Alternatives considered

| Option | Decision | Reason |
|---|---|---|
| Patch the stats cleanup (FR-1, FR-2) | Chosen | It fixes the cause, is small and version-guarded, and changes nothing else. |
| Watchdog that restarts the processor when a file is parsed far too often | Not chosen | It treats the symptom and still burns CPU until it trips. A Docker health check can't restart a container without a docker-socket sidecar, which the security baseline rules out. |
| Disable bundle versioning (`disable_bundle_versioning`) | Rejected | Runs are pinned to their bundle commit, and the token broker's bundle check relies on it. |
| Raise `min_file_process_interval` or the bundle `refresh_interval` | Rejected | The loop ignores both: the shadowed file never counts as recently parsed. |
| Upgrade Airflow | Out of scope | There's no upstream fix to upgrade to. |

## Out of scope

- The task failures themselves: audit runs fail by heartbeat timeout when the Mac sleeps mid-run, 51 task instances on 2026-12-06. This is a separate question of host sleep and run timeouts.
- Reporting the bug upstream. It's worth doing, but isn't part of this change.
- Docker Desktop memory sizing.

## Apply

1. Rebuild the Airflow image (`local/lakehouse-airflow:3.3.2`).
2. Recreate the Airflow services with `start-airflow` after fast-forwarding main. Only the DAG processor uses the patched code path, but every Airflow component imports the local settings module.
3. Do this while no run is in flight.

## Extensions

| Extension | Decision | Note |
|---|---|---|
| Security Baseline | Yes | No new secret, port, mount or privilege. The patch only changes in-memory parse bookkeeping, and its log lines contain bundle and file names only. |
| Resiliency Baseline | No (PoC) | — |
| Property-Based Testing | No | — |
