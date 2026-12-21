# Integration Test Instructions: openmetadata-ai-agents

Live, before merge. The DAG's own `run_task("agents")` is loaded from the worktree with stub Airflow modules, so it uses the DAG's exact `mounts()`, `networks()` and `command()`, with `LAKEHOUSE_HOST_ROOT` set to the worktree. The Docker SDK talks to the same daemon. No scheduled run may be in progress, because `run_task` removes leftover sync containers of the DAG.

1. LibreChat stopped: expect a skip (exit 3) with nothing written.
2. Start LibreChat (`start-librechat`, or the same Compose command with `--no-build` while Alpine builds fail), then run: everything is created, and the report has 0 failed.
3. Run again: `changed` and `deleted` are empty.
4. Edit the worktree's `librechat.yaml` (titles off, one server removed) and run: the server and the model are soft-deleted. Restore the file and run: both come back, and the next run changes nothing.
5. Stop one MCP container and run: the task fails, naming the server, and writes nothing. Start the container again.
6. Check `openmetadata-status` for the "Agent catalog" line, then stop LibreChat.
