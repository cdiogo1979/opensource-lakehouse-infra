#!/usr/bin/env python3
"""Make a running OpenMetadata server match the platform (C2), idempotently, at each start.

1. Signs a 10-minute token for the initial admin with the platform-generated server key
   (trial T-3); no password sign-in exists under Keycloak SSO.
2. Ensures the bot ``lakehouse-sync-bot`` (admin flag) next to OpenMetadata's ``ingestion-bot``,
   and stages both bots' tokens for the DAG's task containers
   (.runtime/container-mounts/openmetadata/{ingestion,sync}-bot-token; the credentials copies are 0600).
3. Narrows OpenMetadata's default rules (BR-4), so nobody sees data values before the first
   access sync runs.

With ``--admin-token-file PATH`` it only writes a fresh 10-minute admin token there (0600): the
break-glass path for an operator. No token or secret is ever printed.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "infra" / "openmetadata"))
from lakehouse_openmetadata import access_model  # noqa: E402
from lakehouse_openmetadata.om_client import OpenMetadata, OpenMetadataError  # noqa: E402

CREDENTIALS = ROOT / ".runtime" / "credentials"
STAGING = ROOT / ".runtime" / "container-mounts" / "openmetadata"
PRIVATE_KEY = CREDENTIALS / "openmetadata-jwt-private.der"
KEY_ID = CREDENTIALS / "openmetadata-jwt-key-id"
SYNC_BOT = "lakehouse-sync-bot"
TOKEN_SECONDS = 600


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def admin_token(now: int | None = None) -> str:
    """A short-lived OM_USER token for ``admin``, signed with the server key (RS256, via openssl)."""
    openssl = shutil.which("openssl")
    if openssl is None or not PRIVATE_KEY.is_file() or not KEY_ID.is_file():
        raise RuntimeError("the OpenMetadata signing key is missing; run scripts/setup/prepare-openmetadata.py")
    now = int(time.time()) if now is None else now
    header = {"kid": KEY_ID.read_text(encoding="utf-8").strip(), "typ": "JWT", "alg": "RS256"}
    claims = {"iss": "open-metadata.org", "sub": "admin", "email": "admin@lakehouse.local", "isBot": False,
              "tokenType": "OM_USER", "iat": now, "exp": now + TOKEN_SECONDS}
    signing_input = f"{b64(json.dumps(header).encode())}.{b64(json.dumps(claims).encode())}"
    result = subprocess.run([openssl, "dgst", "-sha256", "-sign", str(PRIVATE_KEY), "-keyform", "DER"],
                            input=signing_input.encode(), capture_output=True, timeout=30, check=False)
    if result.returncode != 0 or not result.stdout:
        raise RuntimeError("signing the admin token failed")
    return f"{signing_input}.{b64(result.stdout)}"


def write_file(path: Path, text: str, mode: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file() and not path.is_symlink() and path.read_text(encoding="utf-8") == text:
        path.chmod(mode)
        return
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(text)
        os.chmod(temporary, mode)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def bot_token(om: OpenMetadata, bot_name: str) -> str:
    bot = om.get(f"/v1/bots/name/{bot_name}")
    mechanism = om.get(f"/v1/users/auth-mechanism/{bot['botUser']['id']}")  # type: ignore[index]
    token = (mechanism or {}).get("config", {}).get("JWTToken")  # type: ignore[union-attr]
    if not token:
        raise RuntimeError(f"OpenMetadata returned no token for {bot_name}")
    return token


def ensure_sync_bot(om: OpenMetadata) -> None:
    user = om.get_or_none(f"/v1/users/name/{SYNC_BOT}")
    if user is None:
        om.put("/v1/users", {"name": SYNC_BOT, "email": f"{SYNC_BOT}@lakehouse.local", "isBot": True, "isAdmin": True,
                             "description": f"{access_model.MANAGED}: runs the access sync and the lineage publish.",
                             "authenticationMechanism": {"authType": "JWT", "config": {"JWTTokenExpiry": "Unlimited"}}})
    elif not user.get("isAdmin"):
        om.patch(f"/v1/users/{user['id']}", [{"op": "replace", "path": "/isAdmin", "value": True}])
    if om.get_or_none(f"/v1/bots/name/{SYNC_BOT}") is None:
        om.put("/v1/bots", {"name": SYNC_BOT, "botUser": SYNC_BOT, "description": f"{access_model.MANAGED}."})


def narrow_default_rules(om: OpenMetadata) -> int:
    changed = 0
    for (policy_name, rule_name), operations in access_model.DEFAULT_RULES.items():
        policy = om.get(f"/v1/policies/name/{policy_name}")
        rules = policy["rules"]  # type: ignore[index]
        index = next((i for i, rule in enumerate(rules) if rule["name"] == rule_name), None)
        if index is None:
            raise RuntimeError(f"OpenMetadata default rule {rule_name} is missing")
        if sorted(rules[index]["operations"]) != sorted(operations):
            om.patch(f"/v1/policies/{policy['id']}", [{"op": "replace", "path": f"/rules/{index}/operations", "value": list(operations)}])  # type: ignore[index]
            changed += 1
    return changed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base-url", default=f"http://127.0.0.1:{os.environ.get('OPENMETADATA_HOST_PORT', '8585')}/api")
    parser.add_argument("--admin-token-file", type=Path, help="write a 10-minute admin token here (0600) and stop")
    args = parser.parse_args(argv)
    try:
        token = admin_token()
        if args.admin_token_file:
            write_file(args.admin_token_file, token + "\n", 0o600)
            print(f"Wrote a 10-minute OpenMetadata admin token to {args.admin_token_file} (mode 0600; value not shown).")
            return 0
        om = OpenMetadata(args.base_url, token)
        ensure_sync_bot(om)
        for bot, name in (("ingestion-bot", "ingestion-bot-token"), (SYNC_BOT, "sync-bot-token")):
            value = bot_token(om, bot)
            write_file(CREDENTIALS / f"openmetadata-{name}", value + "\n", 0o600)
            write_file(STAGING / name, value + "\n", 0o644)
        changed = narrow_default_rules(om)
    except (OpenMetadataError, RuntimeError, KeyError, OSError) as error:
        print(f"ERROR: OpenMetadata bootstrap failed: {error}", file=sys.stderr)
        return 1
    print(f"OpenMetadata bootstrap ok: bots ingestion-bot and {SYNC_BOT} ready (tokens staged, not shown); "
          f"default rules {'narrowed' if changed else 'already narrowed'}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
