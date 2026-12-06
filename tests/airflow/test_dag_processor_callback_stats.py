"""The DAG processor drops callback-only stats that hide a file's last parse (20261206-dag-processor-callback-stats).

Runs inside the Airflow image (scripts/verify/dag-factory-tests.sh), against the real Airflow 3.3.2 manager.
"""

import importlib
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

pytest.importorskip("airflow.dag_processing.manager")  # not just "airflow": tests/airflow is a namespace package on the host

import airflow_local_settings as patch  # noqa: E402
from airflow.dag_processing.manager import DagFileInfo, DagFileProcessorManager, DagFileStat, process_parse_results  # noqa: E402

BUNDLE = "audit-main"
BUNDLE_PATH = Path(__file__).resolve().parent  # any existing directory: the file below must exist for mtime sorting
FILE = Path(__file__).name


def parsed_file():
    """The processor's own entry for a GitDagBundle tracking checkout: no bundle_version."""
    return DagFileInfo(rel_path=Path(FILE), bundle_name=BUNDLE, bundle_path=BUNDLE_PATH)


def callback_file():
    """The entry a task callback creates: the run's bundle commit as bundle_version."""
    return DagFileInfo(rel_path=Path(FILE), bundle_name=BUNDLE, bundle_path=BUNDLE_PATH, bundle_version="076edb4d")


def callback_only_stat():
    return process_parse_results(
        run_duration=0.1, finish_time=datetime.now(timezone.utc), run_count=0, bundle_name=BUNDLE,
        parsing_result=None, is_callback_only=True)


def just_parsed_stat(run_count=6):
    return DagFileStat(num_dags=14, last_finish_time=datetime.now(timezone.utc), run_count=run_count)


def requeued_right_after_a_parse(manager):
    manager._file_queue.clear()
    manager._file_stats[parsed_file()] = just_parsed_stat()
    manager.prepare_file_queue(known_files={BUNDLE: {parsed_file()}})
    return len(manager._file_queue)


@pytest.fixture
def records():
    """Collect the patch's log records directly, whatever logging config Airflow installed."""
    captured = []

    class Collect(logging.Handler):
        def emit(self, record):
            captured.append(record)

    handler = Collect(level=logging.DEBUG)
    logger = logging.getLogger("lakehouse.dag_processor_patch")
    previous = logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.DEBUG)
    yield captured
    logger.removeHandler(handler)
    logger.setLevel(previous)


@pytest.fixture
def manager_cls():
    """A subclass, so installing the patch never changes the real class for other tests."""
    return type("Manager", (DagFileProcessorManager,), {})


def test_the_bug_reproduces_and_the_cleanup_stops_the_loop():
    manager = DagFileProcessorManager(max_runs=-1)
    manager._file_stats[parsed_file()] = just_parsed_stat(5)
    manager.prepare_file_queue(known_files={BUNDLE: {parsed_file()}})
    assert len(manager._file_queue) == 0  # parsed moments ago: waits for min_file_process_interval

    manager._file_stats[callback_file()] = callback_only_stat()
    assert [requeued_right_after_a_parse(manager) for _ in range(3)] == [1, 1, 1]  # the upstream loop

    assert patch.drop_shadowing_callback_stats(manager._file_stats) == [callback_file()]
    assert requeued_right_after_a_parse(manager) == 0
    assert list(manager._file_stats) == [parsed_file()]


def test_the_wrapped_collect_results_drops_the_entry_and_logs_it(manager_cls, records):
    assert patch.install(manager_cls=manager_cls) is True
    manager = manager_cls(max_runs=-1)
    manager._file_stats[parsed_file()] = just_parsed_stat()
    manager._file_stats[callback_file()] = callback_only_stat()

    manager._collect_results()

    assert list(manager._file_stats) == [parsed_file()]
    assert requeued_right_after_a_parse(manager) == 0
    messages = [r.getMessage() for r in records]
    assert messages.count("DAG processor callback-stats patch installed for Airflow 3.3.2") == 1
    assert f"Dropped callback-only parse stats that hid the last parse of {FILE} in bundle {BUNDLE}" in messages


def test_the_install_is_announced_once_on_the_first_call_after_logging_is_configured(manager_cls, records):
    assert patch.install(manager_cls=manager_cls) is True
    assert records == []  # Airflow configures logging only after it imports local settings
    manager = manager_cls(max_runs=-1)
    manager._collect_results()
    manager._collect_results()
    assert [r.getMessage() for r in records] == ["DAG processor callback-stats patch installed for Airflow 3.3.2"]


def test_a_lone_callback_only_entry_is_kept():
    stats = {callback_file(): callback_only_stat()}
    assert patch.drop_shadowing_callback_stats(stats) == []
    assert list(stats) == [callback_file()]


def test_entries_of_other_files_are_untouched():
    other = DagFileInfo(rel_path=Path("other.py"), bundle_name=BUNDLE, bundle_path=BUNDLE_PATH, bundle_version="076edb4d")
    stats = {parsed_file(): just_parsed_stat(), other: callback_only_stat()}
    assert patch.drop_shadowing_callback_stats(stats) == []
    assert len(stats) == 2


def test_another_airflow_version_skips_with_a_warning(manager_cls, records):
    original = manager_cls._collect_results
    assert patch.install(version="3.4.0", manager_cls=manager_cls) is False
    assert manager_cls._collect_results is original
    assert any(r.levelno == logging.WARNING and "running 3.4.0" in r.getMessage() for r in records)


def test_installing_twice_wraps_once(manager_cls):
    assert patch.install(manager_cls=manager_cls) is True
    wrapped = manager_cls._collect_results
    assert patch.install(manager_cls=manager_cls) is True
    assert manager_cls._collect_results is wrapped
    assert wrapped.__wrapped__ is DagFileProcessorManager._collect_results


def test_a_cleanup_error_is_logged_and_does_not_stop_parsing(manager_cls, records, monkeypatch):
    patch.install(manager_cls=manager_cls)
    manager = manager_cls(max_runs=-1)

    def boom(_stats):
        raise RuntimeError("cleanup failed")

    monkeypatch.setattr(patch, "drop_shadowing_callback_stats", boom)
    manager._collect_results()  # does not raise
    assert any(r.levelno == logging.ERROR and "cleanup failed" in r.getMessage() for r in records)


@pytest.mark.parametrize("argv, expected", [
    (["airflow", "dag-processor"], True),
    (["airflow", "scheduler"], False),
    (["airflow", "api-server"], False),
    (["airflow"], False),
])
def test_only_the_dag_processor_command_counts(argv, expected):
    assert patch._is_dag_processor(argv) is expected


def test_importing_in_another_airflow_process_leaves_the_manager_alone(monkeypatch):
    original = DagFileProcessorManager._collect_results
    monkeypatch.setattr(sys, "argv", ["airflow", "scheduler"])
    importlib.reload(patch)
    assert DagFileProcessorManager._collect_results is original


def test_the_module_exports_nothing_into_airflow_settings():
    assert patch.__all__ == []
