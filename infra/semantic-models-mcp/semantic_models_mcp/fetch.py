"""Keep a local copy of each product's ``semantic_models/`` per environment branch.

Each copy is a shallow, sparse git checkout under ``<cache>/<product>/<environment>``.
A refresh fetches the branch tip; a failed refresh keeps the last good copy and records
the error. Git runs without prompts, credential helpers or hooks, with a timeout.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from .catalog import Source
from .models import Model, load_models

GIT_TIMEOUT_SECONDS = 60
ALLOWED_SCHEMES = ("https://", "file://")


class FetchError(RuntimeError):
    pass


@dataclass
class CopyState:
    source: Source
    commit: str | None = None
    refreshed_at: float | None = None
    last_error: str | None = None
    models: list[Model] = field(default_factory=list)
    invalid: list[tuple[str, str]] = field(default_factory=list)

    @property
    def loaded(self) -> bool:
        return self.commit is not None


def _git(args: list[str], cwd: Path | None = None) -> str:
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": os.environ.get("HOME", "/tmp"),
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": "/dev/null",
    }
    command = ["git", "-c", "core.hooksPath=/dev/null", "-c", "credential.helper=", "-c", "protocol.file.allow=always", *args]
    try:
        completed = subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=True, timeout=GIT_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        raise FetchError(f"git {args[0]} timed out after {GIT_TIMEOUT_SECONDS} s") from None
    if completed.returncode != 0:
        message = (completed.stderr or completed.stdout).strip().splitlines()
        raise FetchError(f"git {args[0]} failed: {message[-1] if message else 'no output'}")
    return completed.stdout.strip()


def _fetch_into(source: Source, target: Path) -> str:
    """Fetch the branch tip of ``source`` into ``target``; return its commit."""
    if not source.url.startswith(ALLOWED_SCHEMES):
        raise FetchError("repository URL must use https:// (file:// for tests)")
    if (target / ".git").is_dir():
        # The product file may have changed its repository since the copy was made.
        _git(["remote", "set-url", "origin", source.url], cwd=target)
        _git(["fetch", "--depth", "1", "origin", source.branch], cwd=target)
        _git(["reset", "--hard", "FETCH_HEAD"], cwd=target)
    else:
        staging = target.with_name(target.name + ".new")
        shutil.rmtree(staging, ignore_errors=True)
        staging.parent.mkdir(parents=True, exist_ok=True)
        _git(["clone", "--depth", "1", "--filter=blob:none", "--sparse", "--branch", source.branch, "--", source.url, str(staging)])
        _git(["sparse-checkout", "set", "semantic_models"], cwd=staging)
        shutil.rmtree(target, ignore_errors=True)
        staging.rename(target)
    return _git(["rev-parse", "HEAD"], cwd=target)


class ModelStore:
    """The copies of every source, refreshed on demand or on a timer."""

    def __init__(self, sources: list[Source], cache_dir: Path):
        self.cache_dir = cache_dir
        self._lock = threading.Lock()
        self._states = {source.key: CopyState(source) for source in sources}

    def refresh_one(self, source: Source) -> None:
        target = self.cache_dir / source.product / source.environment
        try:
            commit = _fetch_into(source, target)
            models, invalid = load_models(source.product, target)
        except FetchError as error:
            with self._lock:
                self._states[source.key].last_error = str(error)
            return
        with self._lock:
            state = self._states[source.key]
            state.commit, state.refreshed_at, state.last_error = commit, time.time(), None
            state.models, state.invalid = models, invalid

    def refresh_all(self) -> None:
        for state in list(self._states.values()):
            self.refresh_one(state.source)

    def states(self, environment: str | None = None) -> list[CopyState]:
        with self._lock:
            return [s for s in self._states.values() if environment is None or s.source.environment == environment]

    def any_loaded(self) -> bool:
        return any(state.loaded for state in self.states())

    def start_refresher(self, interval_seconds: int) -> threading.Thread:
        def loop() -> None:
            while True:
                self.refresh_all()
                time.sleep(interval_seconds)

        thread = threading.Thread(target=loop, name="semantic-model-refresh", daemon=True)
        thread.start()
        return thread
