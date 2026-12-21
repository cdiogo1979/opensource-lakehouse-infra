#!/usr/bin/env python3
"""Register LibreChat's sign-in client with OpenMetadata's MCP OAuth server, once.

The Glossary Steward's two MCP servers (openmetadata, glossary) sign in with OpenMetadata's
OAuth (infra/librechat/librechat.yaml). This registers one public client (no secret, PKCE)
at http://127.0.0.1:<OPENMETADATA_HOST_PORT>/mcp/register with LibreChat's two callback URLs,
and keeps {client_id, redirect_uris} in
.runtime/credentials/openmetadata-librechat-oauth-client.json (mode 0600).

It registers only when there is no record, or the record's callback URLs differ from the
wanted ones (LIBRECHAT_HOST_PORT changed). When OpenMetadata does not answer, it keeps the
record it has and says so: LibreChat starts anyway, and the Glossary Steward signs in once
OpenMetadata runs and start-librechat is run again. After an OpenMetadata reset, delete the
record and run start-librechat again.

  register-openmetadata-mcp-client.py           register when needed
  register-openmetadata-mcp-client.py --status  one status line

Exit code 0, always: the data agent does not depend on this.
"""

from __future__ import annotations

import argparse
import json
import os
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RECORD = ROOT / ".runtime" / "credentials" / "openmetadata-librechat-oauth-client.json"
SERVERS = ("openmetadata", "glossary")
CLIENT_NAME = "LibreChat Glossary Steward"


def redirect_uris(port: str | None = None) -> list[str]:
    """LibreChat's default MCP OAuth callbacks (DOMAIN_SERVER is http://127.0.0.1:<port>)."""
    port = port or os.environ.get("LIBRECHAT_HOST_PORT", "3080")
    return [f"http://127.0.0.1:{port}/api/mcp/{server}/oauth/callback" for server in SERVERS]


def register_url() -> str:
    return f"http://127.0.0.1:{os.environ.get('OPENMETADATA_HOST_PORT', '8585')}/mcp/register"


def read_record(path: Path = RECORD) -> dict | None:
    if path.is_symlink() or not path.is_file():
        return None
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(record, dict) or not isinstance(record.get("client_id"), str) or not record["client_id"]:
        return None
    return record


def write_record(record: dict, path: Path = RECORD) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(record, stream, indent=2, sort_keys=True)
            stream.write("\n")
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def post_registration(url: str, body: dict, timeout: float = 10) -> dict:
    request = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json", "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 (loopback URL)
        return json.loads(response.read().decode())


def ensure(post=post_registration, path: Path = RECORD) -> tuple[str, dict | None]:
    """('kept' | 'registered' | 'unreachable' | 'refused', the record in use)."""
    wanted = redirect_uris()
    record = read_record(path)
    if record and record.get("redirect_uris") == wanted:
        return "kept", record
    body = {"client_name": CLIENT_NAME, "redirect_uris": wanted, "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"], "token_endpoint_auth_method": "none"}
    try:
        answer = post(register_url(), body)
    except urllib.error.HTTPError as error:
        return f"refused (HTTP {error.code})", record
    except (urllib.error.URLError, OSError, ValueError):
        return "unreachable", record
    client_id = answer.get("client_id") if isinstance(answer, dict) else None
    if not isinstance(client_id, str) or not client_id:
        return "refused (no client_id)", record
    record = {"client_id": client_id, "redirect_uris": wanted}
    write_record(record, path)
    return "registered", record


def status_line(path: Path = RECORD) -> str:
    record = read_record(path)
    if record is None:
        return "not registered (start OpenMetadata, then start-librechat)"
    current = "" if record.get("redirect_uris") == redirect_uris() else "; callback port changed, run start-librechat"
    return f"client {record['client_id'][:8]}… registered{current}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--status", action="store_true", help="print one status line")
    args = parser.parse_args(argv)
    if args.status:
        print(f"{'glossary-steward sign-in':<24} {status_line()}")
        return 0
    outcome, record = ensure()
    if outcome in ("kept", "registered"):
        print(f"Glossary Steward sign-in client {outcome}: {record['client_id'][:8]}…")
    elif record:
        print(f"OpenMetadata {outcome}; keeping the registered client {record['client_id'][:8]}… "
              "(if OpenMetadata was reset, delete the record and run start-librechat again).")
    else:
        print(f"OpenMetadata {outcome}; the Glossary Steward cannot sign in until OpenMetadata runs "
              "and start-librechat is run again. The data agent is not affected.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
