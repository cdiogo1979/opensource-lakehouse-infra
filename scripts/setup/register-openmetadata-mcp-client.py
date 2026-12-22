#!/usr/bin/env python3
"""Register LibreChat's sign-in clients with OpenMetadata's MCP OAuth server, once.

The Glossary Steward's two MCP servers (openmetadata, glossary) sign in with OpenMetadata's
OAuth (infra/librechat/librechat.yaml), each with its own public client (no secret, PKCE),
registered at http://127.0.0.1:<OPENMETADATA_HOST_PORT>/mcp/register with that server's
LibreChat callback URL. One client per server because OpenMetadata 2.1.1 revokes every refresh
token of a client and person on each refresh: with one shared client, each server's refresh
signed the other out (Build and Test, 2026-12-22). The ids are kept in
.runtime/credentials/openmetadata-librechat-oauth-client.json (mode 0600) as
{"clients": {"openmetadata": {client_id, redirect_uris}, "glossary": {...}}}; a record in the
earlier one-client format ({client_id, redirect_uris}) is read as the openmetadata client.

A server's client is registered only when the record has none for it, or its callback URLs do
not contain the wanted one (LIBRECHAT_HOST_PORT changed). When OpenMetadata does not answer, the
record is kept and the script says so: LibreChat starts anyway, and the Glossary Steward signs in
once OpenMetadata runs and start-librechat is run again. After an OpenMetadata reset, delete the
record and run start-librechat again. OpenMetadata has no API to delete a client: a replaced
client stays registered, unused.

  register-openmetadata-mcp-client.py           register when needed
  register-openmetadata-mcp-client.py --status  one status line per server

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


def redirect_uri(server: str, port: str | None = None) -> str:
    """LibreChat's default MCP OAuth callback for one server (DOMAIN_SERVER is http://127.0.0.1:<port>)."""
    port = port or os.environ.get("LIBRECHAT_HOST_PORT", "3080")
    return f"http://127.0.0.1:{port}/api/mcp/{server}/oauth/callback"


def register_url() -> str:
    return f"http://127.0.0.1:{os.environ.get('OPENMETADATA_HOST_PORT', '8585')}/mcp/register"


def _client(entry) -> dict | None:
    if not isinstance(entry, dict) or not isinstance(entry.get("client_id"), str) or not entry["client_id"]:
        return None
    uris = entry.get("redirect_uris")
    return {"client_id": entry["client_id"], "redirect_uris": [u for u in uris if isinstance(u, str)] if isinstance(uris, list) else []}


def read_record(path: Path = RECORD) -> dict[str, dict]:
    """The registered clients by server; the earlier one-client format is the openmetadata client."""
    if path.is_symlink() or not path.is_file():
        return {}
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(record, dict):
        return {}
    if "clients" not in record:
        old = _client(record)
        return {"openmetadata": old} if old else {}
    clients = record["clients"] if isinstance(record["clients"], dict) else {}
    return {server: c for server in SERVERS if (c := _client(clients.get(server)))}


def write_record(clients: dict[str, dict], path: Path = RECORD) -> None:
    record = {"clients": {server: clients[server] for server in SERVERS if server in clients}}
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


def current(client: dict | None, server: str) -> bool:
    return bool(client) and redirect_uri(server) in client["redirect_uris"]


def ensure(post=post_registration, path: Path = RECORD) -> dict[str, tuple[str, dict | None]]:
    """Per server: ('kept' | 'registered' | 'unreachable' | 'refused (...)', the client in use)."""
    clients = read_record(path)
    outcomes: dict[str, tuple[str, dict | None]] = {}
    changed = False
    for server in SERVERS:
        client = clients.get(server)
        if current(client, server):
            outcomes[server] = ("kept", client)
            continue
        body = {"client_name": f"{CLIENT_NAME} ({server})", "redirect_uris": [redirect_uri(server)],
                "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"], "token_endpoint_auth_method": "none"}
        try:
            answer = post(register_url(), body)
        except urllib.error.HTTPError as error:
            outcomes[server] = (f"refused (HTTP {error.code})", client)
            continue
        except (urllib.error.URLError, OSError, ValueError):
            outcomes[server] = ("unreachable", client)
            continue
        client_id = answer.get("client_id") if isinstance(answer, dict) else None
        if not isinstance(client_id, str) or not client_id:
            outcomes[server] = ("refused (no client_id)", client)
            continue
        clients[server] = {"client_id": client_id, "redirect_uris": [redirect_uri(server)]}
        outcomes[server] = ("registered", clients[server])
        changed = True
    if changed or (clients and not _new_format(path)):
        write_record(clients, path)
    return outcomes


def _new_format(path: Path) -> bool:
    try:
        return "clients" in json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return False


def status_lines(path: Path = RECORD) -> list[str]:
    clients = read_record(path)
    lines = []
    for server in SERVERS:
        client = clients.get(server)
        if client is None:
            lines.append(f"({server}) not registered (start OpenMetadata, then start-librechat)")
        else:
            note = "" if current(client, server) else "; callback port changed, run start-librechat"
            lines.append(f"({server}) client {client['client_id'][:8]}… registered{note}")
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--status", action="store_true", help="print one status line")
    args = parser.parse_args(argv)
    if args.status:
        for line in status_lines():
            print(f"{'glossary-steward sign-in':<24} {line}")
        return 0
    for server, (outcome, client) in ensure().items():
        if outcome in ("kept", "registered"):
            print(f"Glossary Steward sign-in client for {server} {outcome}: {client['client_id'][:8]}…")
        elif client:
            print(f"OpenMetadata {outcome}; keeping the {server} client {client['client_id'][:8]}… "
                  "(if OpenMetadata was reset, delete the record and run start-librechat again).")
        else:
            print(f"OpenMetadata {outcome}; the Glossary Steward's {server} server cannot sign in until OpenMetadata "
                  "runs and start-librechat is run again. The data agent is not affected.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
