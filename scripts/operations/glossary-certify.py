#!/usr/bin/env python3
"""Certify a product's tables from the glossary rules (GR-8, BR-22): `scripts/lakehouse.sh glossary-certify`.

One level: a table that meets the rules (coverage of at least 90%, one live term per column,
its entity term holding, onboarded and Active) gets `Certification.Certified`; a certified table that no longer
meets them loses it at once; a certification expiring within 7 days is set again (OpenMetadata
expires it after 30 days). Owners may not set certification in OpenMetadata, so this runs with
a 10-minute admin token signed with the module's key, as openmetadata-status does; nothing is
stored and no token is printed. The rules are glossary-mcp's own code (infra/glossary-mcp).

Retired tables (EOL, Obsolete) are left as they are and reported, unless --include-retired: then a
certified retired table is not eligible and loses its certification (BR-22, change request 2026-12-22).

Usage: glossary-certify.py <product> [--env prod|uat] [--include-retired] [--dry-run]
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "infra/glossary-mcp"))
from glossary_mcp import catalog, scoring, service  # noqa: E402
from glossary_mcp.envelope import Collector  # noqa: E402
from glossary_mcp.om_client import Client, OpenMetadataError  # noqa: E402

CERTIFIED_LABEL = {"tagFQN": catalog.CERTIFIED, "source": "Classification", "labelType": "Manual", "state": "Confirmed"}


def admin_token() -> str:
    spec = importlib.util.spec_from_file_location("bootstrap_openmetadata", ROOT / "infra/openmetadata/bootstrap-openmetadata.py")
    bootstrap = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bootstrap)  # type: ignore[union-attr]
    return bootstrap.admin_token()


def plan(client: Client, product: str, environment: str, now_ms: int,
         include_retired: bool = False) -> tuple[list[scoring.CertifyAction], dict[str, dict], Collector]:
    out = Collector()
    reader = service.Reader(client, out)
    scores = service._scores(reader, product, environment, include_retired)
    return scoring.certify_plan(scores, now_ms), {fqn: raw for fqn, raw in reader.tables.items() if raw}, out


def apply(client: Client, action: scoring.CertifyAction, raw: dict) -> None:
    path = f"/v1/tables/{raw['id']}"
    if action.action in ("remove", "renew"):
        client.patch(path, [{"op": "remove", "path": "/certification"}])
    if action.action in ("set", "renew"):
        client.patch(path, [{"op": "add", "path": "/certification", "value": {"tagLabel": CERTIFIED_LABEL}}])


def main(argv: list[str] | None = None, client: Client | None = None, now_ms: int | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("product")
    parser.add_argument("--env", default="prod", choices=("prod", "uat"))
    parser.add_argument("--include-retired", action="store_true", help="also EOL and Obsolete tables (their certification is removed)")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    now_ms = now_ms if now_ms is not None else int(time.time() * 1000)
    try:
        client = client or Client(f"http://127.0.0.1:{os.environ.get('OPENMETADATA_HOST_PORT', '8585')}/api", admin_token(), timeout=30)
        actions, tables, out = plan(client, args.product, args.env, now_ms, args.include_retired)
    except (OpenMetadataError, OSError, RuntimeError) as error:
        print(f"ERROR: could not read OpenMetadata: {error}", file=sys.stderr)
        return 1
    retired = [text for text in out.notes if text.startswith("left out, retired")]
    if not actions:
        print(f"No tables of product {args.product} in {args.env}" + (" in focus." if retired else "."))
        for text in retired:
            print(f"  {text}")
        return 0
    verb = "Would" if args.dry_run else "Will"
    print(f"{verb} certify product {args.product} in {args.env} (one level: Certification.Certified):")
    failed = 0
    for action in actions:
        line = f"  {action.action:6s} {action.table}: {action.reason}"
        if not args.dry_run and action.action in ("set", "remove", "renew"):
            try:
                apply(client, action, tables[action.table])
            except OpenMetadataError as error:
                failed += 1
                line += f" [FAILED: {error}]"
        print(line)
    for text in retired:
        print(f"  {text}")
    for text in out.unknowns:
        print(f"  unknown: {text}")
    expiring = [a.table for a in actions if a.action == "renew"]
    if expiring:
        print(f"  {len(expiring)} certification(s) were within 7 days of expiry" + (" and would be set again." if args.dry_run else " and were set again."))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
