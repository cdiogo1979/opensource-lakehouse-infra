# DAG processor: stop the re-parse loop after a task-failure callback

## Problem

After the Mac sleeps during runs, `airflow-dag-processor` can start re-parsing a bundle's `lakehouse.py` about every second instead of every 30 seconds. It stays that way until someone restarts it.

**What it costs:**
- about 140% CPU;
- about 3,000 log lines a minute;
- every DAG of the bundle bulk-written to Postgres on each pass.

**When it happened:** 2026-12-05 and 2026-12-06, on `audit-main` and `audit-uat`. Both times a processor restart cleared it.

**Cause, in Airflow 3.3.2:**
1. A task failed by heartbeat timeout sends a callback to the DAG processor, tagged with the run's bundle commit.
2. The processor's own entry for the tracked checkout has no commit, so the callback creates a second stats entry for the same file.
3. Callback-only processing leaves that entry's `last_finish_time` empty.
4. `prepare_file_queue` maps stats by `presence_key`, so the later, empty entry wins and the file always looks unparsed.

This was reproduced with the real 3.3.2 manager. I found no upstream fix.

## Solution

`infra/airflow/airflow_local_settings.py`, copied to `/opt/airflow/config/` and imported by Airflow at start-up:
- **What it does:** wraps `DagFileProcessorManager._collect_results`, then drops every stats entry that has no finish time when another entry for the same file has one. A lone callback-only entry is kept.
- **Where it runs:** only in the `airflow dag-processor` process, and only on Airflow 3.3.2. Any other version logs "skipped" and runs as upstream.
- **Logs:**
  - "callback-stats patch installed" on the first loop;
  - "Dropped callback-only parse stats" for each removed entry;
  - any cleanup error, after which parsing continues.
- **Settings:** it adds nothing to `airflow.settings`.

Alternatives considered:
- **A restart watchdog:** not chosen. It treats the symptom, and restarting a container from inside Docker needs access to the Docker socket.
- **Disabling bundle versioning:** rejected. Runs are pinned to their commit, and the broker's bundle check relies on it.
- **Longer parse intervals:** rejected. The loop ignores them.

## Changes

- **Patch:** `infra/airflow/airflow_local_settings.py` (new).
- **Image:** `infra/airflow/Dockerfile` creates `/opt/airflow/config` and copies the module into it.
- **Tests:**
  - `tests/airflow/test_dag_processor_callback_stats.py` (new) has 14 tests that run in the image and are skipped on the host. They cover:
    - the reproduction and fix on the real manager;
    - the wrapper;
    - a single install announcement;
    - a lone entry being kept;
    - other files being untouched;
    - the version guard;
    - installing twice;
    - a cleanup error;
    - the command gate.
  - `tests/airflow/test_airflow_images.py` adds a Dockerfile check (folder created, module copied).
  - `scripts/verify/dag-factory-tests.sh` runs the new file.
- **Docs:**
  - `docs/reference/operations.md` gains a "DAG processor re-parse loop" section;
  - `docs/reference/airflow.md` gains one line.
- **Knowledge:** `application-design.md` and `functional-design/airflow-workflows.md`.
- **Intent records:** `aidlc-docs/current/` for intent `20261206-dag-processor-callback-stats`.

## Verification

- **Host tests:** 851 passed, 5 skipped.
- **Airflow image, built from this branch as a test tag:**
  - 156 tests passed;
  - the module is readable in `/opt/airflow/config`;
  - on a throwaway SQLite database, `airflow dag-processor` logs "patch installed for Airflow 3.3.2" and `airflow scheduler` doesn't load the patch;
  - a simulated Airflow 3.4.0 logs "skipped" and leaves the method unchanged.
- **Docs links:** clean.
- **Not yet verified:** a real callback entry being dropped in the running platform. That needs a task to fail by heartbeat timeout after deploy (deploy instructions, step 4).

## Risks

- **Low.** The patch removes only entries that upstream would ignore if not for this bug, and a different Airflow version turns it off. A cleanup error is logged and parsing carries on.
- **Deploying** rebuilds the Airflow image and recreates the Airflow services, so do it with no run in flight.
- **Rollback:** revert this change and run `start-airflow`.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
