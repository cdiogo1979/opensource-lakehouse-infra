"""The sync's entry point: cycles never overlap (BR-9.3)."""

import threading
import time

import sync_strategies  # noqa: F401  (puts the package on the path)
from metabase_sync.__main__ import cycle_lock


def test_cycles_run_one_at_a_time(tmp_path):
    events = []

    def cycle(name):
        with cycle_lock(tmp_path / "state"):
            events.append(f"{name} start")
            time.sleep(0.2)
            events.append(f"{name} end")

    first = threading.Thread(target=cycle, args=("first",))
    first.start()
    time.sleep(0.05)
    cycle("second")  # waits for the first cycle to finish
    first.join()
    assert events == ["first start", "first end", "second start", "second end"]
    assert (tmp_path / "state" / "cycle.lock").exists()
