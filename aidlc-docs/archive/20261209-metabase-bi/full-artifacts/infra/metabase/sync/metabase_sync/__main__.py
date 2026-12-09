"""Run the Metabase sync: a cycle at start, then every METABASE_SYNC_SECONDS (BR-9.1).

    python -m metabase_sync          # the service
    python -m metabase_sync --once   # one cycle (start-metabase, metabase-status --sync-now)

Exit code with --once: 0 ok, 1 partial or failed.
"""

from __future__ import annotations

import argparse
import fcntl
import sys
import time
from contextlib import contextmanager
from pathlib import Path

from . import config
from .cycle import ModelCopies, run_cycle
from .keycloak_groups import KeycloakGroups
from .metabase_api import MetabaseApi


def one_cycle(settings: config.Settings, copies: ModelCopies) -> dict:
    data_products = config.load_data_products(settings.products_module)
    api = MetabaseApi(settings.metabase_url, config.read_secret(settings.api_key_file))
    keycloak = KeycloakGroups(settings.keycloak_url, settings.realm, settings.client_id, config.read_secret(settings.client_secret_file))
    return run_cycle(api, keycloak, data_products, settings.products_dir, copies, settings.state_file)


@contextmanager
def cycle_lock(state_dir: Path):
    """One cycle at a time: the service's own, `--once` from metabase-status --sync-now (exec in the
    same container) and start-metabase's first cycle (another container on the same volume) would
    otherwise refresh the same model copies together, and git fails ("shallow file has changed")."""
    state_dir.mkdir(parents=True, exist_ok=True)
    with open(state_dir / "cycle.lock", "a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def summary(result: dict) -> str:
    counts = {key: sum(c.get(key, 0) for c in result["connections"].values()) for key in ("created", "updated", "archived", "skipped")}
    return (f"Metabase sync {result['result']} at {result['finished']}: created {counts['created']}, updated {counts['updated']}, "
            f"archived {counts['archived']}, skipped {counts['skipped']}; {len(result['errors'])} error(s).")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--once", action="store_true", help="run one cycle and exit")
    args = parser.parse_args(argv)
    try:
        settings = config.from_environment()
    except config.ConfigError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 2
    copies = ModelCopies(settings.cache_dir)
    while True:
        try:
            with cycle_lock(settings.state_dir):
                result = one_cycle(settings, copies)
            print(summary(result), flush=True)
            for error in result["errors"][:10]:
                print(f"  error: {error}", flush=True)
        except config.ConfigError as error:
            print(f"ERROR: {error}", file=sys.stderr, flush=True)
            result = {"result": "failed"}
        if args.once:
            return 0 if result["result"] == "ok" else 1
        time.sleep(settings.interval_seconds)


if __name__ == "__main__":
    raise SystemExit(main())
