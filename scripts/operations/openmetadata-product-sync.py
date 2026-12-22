#!/usr/bin/env python3
"""OpenMetadata step of create-data-product.sh and remove-data-product.sh (FR-3, FR-5; BR-D7).

    scripts/operations/openmetadata-product-sync.py [--dry-run] [--exclude NAME]

Runs the access sync of the daily DAG task ``access`` from the host, with every product file in
data-products/: access groups and their members, domains, data products and their assets.
``--exclude`` leaves one product out (the removal's dry run, before its file is gone).

OpenMetadata is an optional module: when it is not running (or not installed) the step says
so and exits 0; the next daily sync, or ``openmetadata-status --sync-now``, does the work.
When it runs but the sync fails, the step exits 1; what the script applied before stays, and a
rerun converges. Tokens are read from their files under .runtime/credentials and never printed.
"""

from __future__ import annotations

import argparse
import os
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "infra/openmetadata"), str(ROOT / "infra/products")]

import data_products  # noqa: E402

CREDENTIALS = ROOT / ".runtime" / "credentials"
TOKEN_FILE = CREDENTIALS / "openmetadata-sync-bot-token"
KEYCLOAK_SECRET_FILE = CREDENTIALS / "openmetadata-sync-client-secret"
KEYCLOAK_URL = "http://keycloak.localhost:8080"
HEALTH_TIMEOUT = 5.0


def host_port() -> str:
    """OPENMETADATA_HOST_PORT from the environment, then .env, then 8585 (as lakehouse.sh)."""
    if os.environ.get("OPENMETADATA_HOST_PORT"):
        return os.environ["OPENMETADATA_HOST_PORT"]
    env_file = ROOT / ".env"
    if env_file.is_file():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            key, _, value = line.partition("=")
            if key.strip() == "OPENMETADATA_HOST_PORT" and value.strip():
                return value.strip()
    return "8585"


def running(base: str) -> bool:
    try:
        with urllib.request.urlopen(f"{base}/v1/system/version", timeout=HEALTH_TIMEOUT) as response:
            return response.status == 200
    except Exception:
        return False


def read_secret(path: Path) -> str:
    try:
        value = path.read_text(encoding="utf-8").strip()
    except OSError:
        raise RuntimeError(f"{path.name} is missing under .runtime/credentials") from None
    if not value:
        raise RuntimeError(f"{path.name} is empty")
    return value


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="show what would change; change nothing")
    parser.add_argument("--exclude", metavar="NAME", help="leave this product out (it is being removed)")
    args = parser.parse_args(argv)

    base = f"http://127.0.0.1:{host_port()}/api"
    if not TOKEN_FILE.is_file() or not running(base):
        print("OpenMetadata is not running; the next sync (or scripts/lakehouse.sh openmetadata-status --sync-now) "
              "updates the catalog's domains and data products.")
        return 0

    from lakehouse_openmetadata.access import AccessSync, Keycloak
    from lakehouse_openmetadata.access_model import PERSON_ROLES, PLATFORM_ADMIN_GROUP
    from lakehouse_openmetadata.om_client import OpenMetadata

    try:
        products = [p for p in data_products.load_all() if p.name != args.exclude]
        keycloak = Keycloak(KEYCLOAK_URL, "openmetadata-sync", read_secret(KEYCLOAK_SECRET_FILE))
        groups = {p.groups[r] for p in products for r in PERSON_ROLES} | {PLATFORM_ADMIN_GROUP}
        sync = AccessSync(OpenMetadata(base, read_secret(TOKEN_FILE), timeout=60), products, keycloak.members(groups), dry_run=args.dry_run)
        report = sync.run()
    except Exception as error:  # the message only: no configuration or secret is printed
        print(f"ERROR: OpenMetadata sync failed: {type(error).__name__}: {error}", file=sys.stderr)
        print("The other components are applied; rerun the script once OpenMetadata is healthy.", file=sys.stderr)
        return 1

    if args.dry_run:
        changes = report["catalog_changes"] + report["access_changes"] + [f"remove Department team {n}" for n in report["department_teams_to_remove"]]
        changes += report.get("glossary_changes", []) + report.get("glossary_setup_changes", [])
        if report.get("read_all_missing"):
            changes.append("let everyone read all metadata (role lakehouse-read-all on Organization)")
        if report.get("table_read_missing"):
            changes.append("let everyone read tables, data values only with the value roles (role lakehouse-table-read on Organization)")
        if report.get("glossary_role_missing"):
            changes.append("let glossary owners manage their terms (role lakehouse-glossary-owner on Organization)")
        print("Would change in OpenMetadata:" if changes else "Nothing to change in OpenMetadata.")
        for line in changes:
            print(f"  {line}")
        for note in report["catalog_notes"] + report.get("glossary_notes", []) + report.get("glossary_setup_notes", []):
            print(f"  note: {note}")
        return 0
    assets = report.get("assets", {})
    print(f"OpenMetadata updated: {report.get('catalog_changes', 0)} domain or data product change(s), "
          f"{report.get('glossary_changes', 0)} glossary change(s), {report.get('glossary_setup_changes', 0)} glossary setup change(s), "
          f"{assets.get('assigned', 0)} asset(s) assigned, {assets.get('data_product_added', 0)} added to and "
          f"{assets.get('data_product_removed', 0)} removed from data products.")
    for note in report.get("catalog_notes") or []:
        print(f"  note: {note}")
    if assets.get("conflicts") or assets.get("data_product_refused"):
        print(f"  note: {assets.get('conflicts', 0) + assets.get('data_product_refused', 0)} asset(s) refused by OpenMetadata's "
              "data product domain rule (see openmetadata-status)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
