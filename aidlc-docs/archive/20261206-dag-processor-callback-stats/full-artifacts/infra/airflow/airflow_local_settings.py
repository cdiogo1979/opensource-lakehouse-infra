"""Airflow local settings for the lakehouse image.

Airflow imports this module in every process at start-up (``settings.import_local_settings``)
because the image copies it to ``/opt/airflow/config``. It does one thing: in the DAG processor
only, it works around an Airflow 3.3.2 bug that makes the processor re-parse a bundle file
nonstop (intent 20261206-dag-processor-callback-stats).

The bug: a task callback (for example a heartbeat-timeout failure after the host slept) is
queued with the run's ``bundle_version``, while the processor's own entry for the same file
of a GitDagBundle tracking checkout has ``bundle_version=None``. Callback-only processing then
stores a second ``_file_stats`` entry for the file, with ``last_finish_time=None``.
``prepare_file_queue`` maps stats by ``presence_key``, the later entry wins, and the file
looks never parsed, so it is queued again about every second until the processor restarts.

The fix: after each ``_collect_results``, drop a stats entry without a finish time when
another entry for the same file has one. Remove this module when Airflow is no longer 3.3.2
and the upstream manager no longer shows the bug; the version guard already turns it off.
"""

from __future__ import annotations

import functools
import logging
import sys
from typing import Any

# Airflow copies every public name of this module into airflow.settings; export nothing.
__all__: list[str] = []

PATCHED_AIRFLOW_VERSION = "3.3.2"
_MARKER = "_lakehouse_callback_stats_patch"

log = logging.getLogger("lakehouse.dag_processor_patch")


def drop_shadowing_callback_stats(file_stats: dict[Any, Any]) -> list[Any]:
    """Remove the stats entries that hide a file's last parse, and return them.

    An entry is removed when its ``last_finish_time`` is None and another entry with the same
    ``presence_key`` has a ``last_finish_time``. A lone entry without one is kept.
    """
    parsed = {file.presence_key for file, stat in file_stats.items() if stat.last_finish_time is not None}
    shadowing = [
        file for file, stat in file_stats.items() if stat.last_finish_time is None and file.presence_key in parsed
    ]
    for file in shadowing:
        del file_stats[file]
    return shadowing


def install(version: str | None = None, *, manager_cls: type | None = None) -> bool:
    """Wrap ``DagFileProcessorManager._collect_results``; return whether the patch is active."""
    if version is None:
        import airflow

        version = airflow.__version__
    if version != PATCHED_AIRFLOW_VERSION:
        # Warnings reach stderr even before Airflow configures logging (Python's last-resort handler).
        log.warning(
            "DAG processor callback-stats patch skipped: written for Airflow %s, running %s",
            PATCHED_AIRFLOW_VERSION,
            version,
        )
        return False
    if manager_cls is None:
        from airflow.dag_processing.manager import DagFileProcessorManager

        manager_cls = DagFileProcessorManager
    original = getattr(manager_cls, "_collect_results", None)
    if original is None:
        log.warning("DAG processor callback-stats patch skipped: the manager has no _collect_results")
        return False
    if getattr(original, _MARKER, False):
        return True

    announced = False

    @functools.wraps(original)
    def _collect_results(self, *args, **kwargs):
        nonlocal announced
        if not announced:
            # Airflow imports local settings before it configures logging, so the install is
            # announced here, on the first call, which also shows the running manager uses it.
            announced = True
            log.info("DAG processor callback-stats patch installed for Airflow %s", version)
        result = original(self, *args, **kwargs)
        try:
            for file in drop_shadowing_callback_stats(self._file_stats):
                log.info(
                    "Dropped callback-only parse stats that hid the last parse of %s in bundle %s",
                    file.rel_path,
                    file.bundle_name,
                )
        except Exception:
            log.exception("DAG processor callback-stats cleanup failed; parsing continues unpatched this cycle")
        return result

    setattr(_collect_results, _MARKER, True)
    manager_cls._collect_results = _collect_results
    return True


def _is_dag_processor(argv: list[str]) -> bool:
    return len(argv) > 1 and argv[1] == "dag-processor"


if _is_dag_processor(sys.argv):
    try:
        install()
    except Exception:
        log.warning("DAG processor callback-stats patch could not be installed", exc_info=True)
