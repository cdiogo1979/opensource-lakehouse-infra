"""Running OpenMetadata workflows, each in its own spawned process (C3).

A module of its own, not ``__main__``: a spawned child imports its target by module name, and
``python -m lakehouse_openmetadata`` makes ``__main__`` unimportable there.
"""

from __future__ import annotations

import logging
import sys

LOGGER = logging.getLogger("lakehouse_openmetadata")
QUIET_LOGGERS = ("sqlfluff", "sqlglot", "sqllineage")


def describe(error: Exception) -> str:
    """A failure message without values: validation errors echo their input (passwords included)."""
    errors = getattr(error, "errors", None)
    if callable(errors):
        try:
            return "; ".join(f"{'.'.join(map(str, e.get('loc', ())))}: {e.get('type')}" for e in errors())[:2000]
        except Exception:
            pass
    return str(error)[:2000]


def _run_one(config: dict, kind: str) -> str:
    """Run one OpenMetadata workflow; returns its result status.

    Any failed record fails the workflow: OpenMetadata's own status passes below its success
    threshold (a sample run at 77% passed while the StarRocks FE restarted; Build and Test), and
    a table left out would only be read again after its next write (BR-2.7).
    """
    from metadata.workflow.classification import AutoClassificationWorkflow
    from metadata.workflow.metadata import MetadataWorkflow
    from metadata.workflow.profiler import ProfilerWorkflow

    workflow_class = {"metadata": MetadataWorkflow, "lineage": MetadataWorkflow, "profiler": ProfilerWorkflow,
                      "samples": AutoClassificationWorkflow}[kind]
    workflow = workflow_class.create(config)
    try:
        workflow.execute()
        workflow.print_status()
        failures = workflow.get_failures()
        if failures:  # the entity name only: error texts may carry values
            return f"FAILED: {len(failures)} record(s) failed, first {getattr(failures[0], 'name', '?')}"
        return str(workflow.result_status())
    finally:
        workflow.stop()


def _child(config: dict, kind: str, results) -> None:  # runs in a spawned process
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s", stream=sys.stdout)
    # The SQL parsers of view lineage log whole parse trees (10,000 lines for 18 MVs; Build and Test).
    for noisy in QUIET_LOGGERS:
        logging.getLogger(noisy).setLevel(logging.ERROR)
    try:
        results.send(_run_one(config, kind))
    except Exception as error:  # noqa: BLE001 - reported by the parent without values
        results.send(f"FAILED: {type(error).__name__}: {describe(error)}")


def run_workflows(configs: list[dict], kind: str) -> None:
    """Run OpenMetadata workflows in order; fail on the first that doesn't succeed.

    Each workflow runs in its own spawned process: OpenMetadata caches SQLAlchemy engines by
    connection URL, and the StarRocks catalogs differ only in ``init_command``, so a second
    workflow in the same process reused the first one's catalog (Build and Test, 2026-12-17).
    The configuration reaches the child through a pipe, never through arguments or environment.
    """
    import multiprocessing

    context = multiprocessing.get_context("spawn")
    for config in configs:
        name = config["source"]["serviceName"]
        database = config["source"]["serviceConnection"]["config"].get("databaseName", "")
        receive, send = context.Pipe(duplex=False)
        process = context.Process(target=_child, args=(config, kind, send), name=f"{kind}-{name}-{database}")
        process.start()
        send.close()
        try:
            status = receive.recv()
        except EOFError:  # the child died without a result (for example an OOM kill)
            status = ""
        process.join()
        if process.exitcode != 0 or not status.endswith("SUCCESS"):
            raise RuntimeError(f"{kind} workflow for {name} {database} ended with {status or f'exit {process.exitcode}'}")
        LOGGER.info("%s workflow for %s %s succeeded.", kind, name, database)
