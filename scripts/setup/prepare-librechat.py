#!/usr/bin/env python3
"""Write LibreChat's secret environment for the lakehouse data agent (compose.librechat.yml).

Reads the Anthropic API key the operator put in .runtime/credentials/anthropic-api-key,
creates LibreChat's own keys and the Keycloak client secret once (in
.runtime/credentials, mode 0600), adds the Glossary Steward's OpenMetadata sign-in client id
(a public client, not a secret; "not-registered" until it is), and writes them to
.runtime/container-mounts/librechat.env (mode 0600). No value is ever printed.
Everything that is not a secret is in compose.librechat.yml.

Exit codes: 0 written (or unchanged), 2 the Anthropic API key is missing or invalid.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import secrets
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CREDENTIALS = ROOT / ".runtime" / "credentials"
CONTAINER_MOUNTS = ROOT / ".runtime" / "container-mounts"
ANTHROPIC_KEY_FILE = CREDENTIALS / "anthropic-api-key"
ENV_FILE = CONTAINER_MOUNTS / "librechat.env"
# The Glossary Steward's sign-in client (scripts/setup/register-openmetadata-mcp-client.py).
OAUTH_CLIENT_FILE = CREDENTIALS / "openmetadata-librechat-oauth-client.json"
NOT_REGISTERED = "not-registered"
CLIENT_SECRET_FILE = "keycloak-librechat-client-secret"

# Environment variable -> (credential file, byte length of a new random value).
GENERATED = {
    "CREDS_KEY": ("librechat-creds-key", 32),          # AES-256 key, 64 hex characters
    "CREDS_IV": ("librechat-creds-iv", 16),            # AES IV, 32 hex characters
    "JWT_SECRET": ("librechat-jwt-secret", 32),
    "JWT_REFRESH_SECRET": ("librechat-jwt-refresh-secret", 32),
    "OPENID_SESSION_SECRET": ("librechat-openid-session-secret", 32),
    "OPENID_CLIENT_SECRET": (CLIENT_SECRET_FILE, 32),
}
_API_KEY = re.compile(r"[A-Za-z0-9_\-]{20,256}")

MISSING_KEY = f"""LibreChat needs an Anthropic API key and none was found.
Put it in {ANTHROPIC_KEY_FILE.relative_to(ROOT)} (one line, nothing else), readable only by you:
  umask 077 && printf '%s\\n' '<your key>' > {ANTHROPIC_KEY_FILE.relative_to(ROOT)}
Then run scripts/lakehouse.sh start-librechat again."""


def _prepare_runtime():
    spec = importlib.util.spec_from_file_location("prepare_runtime", Path(__file__).with_name("prepare-runtime.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def read_anthropic_key(path: Path | None = None) -> str | None:
    """The key's first line, or None when the file is missing, a link, empty or not a key."""
    path = path or ANTHROPIC_KEY_FILE
    if path.is_symlink() or not path.is_file():
        return None
    lines = path.read_text(encoding="utf-8").splitlines()
    value = lines[0].strip() if lines else ""
    if not _API_KEY.fullmatch(value):
        return None
    path.chmod(0o600)
    return value


def mcp_client_id(server: str = "openmetadata", path: Path | None = None) -> str:
    """The registered sign-in client's id for one Glossary Steward server (openmetadata, glossary), or
    NOT_REGISTERED (that server then cannot sign in). The record's earlier one-client format is the
    openmetadata client (scripts/setup/register-openmetadata-mcp-client.py)."""
    path = path or OAUTH_CLIENT_FILE
    if path.is_symlink() or not path.is_file():
        return NOT_REGISTERED
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
        entry = (record.get("clients") or {}).get(server) if "clients" in record else (record if server == "openmetadata" else None)
        client_id = entry.get("client_id") if isinstance(entry, dict) else None
    except (OSError, ValueError, AttributeError):
        return NOT_REGISTERED
    if not isinstance(client_id, str) or not re.fullmatch(r"[A-Za-z0-9_.:\-]{1,128}", client_id):
        return NOT_REGISTERED
    return client_id


def openmetadata_client_id(path: Path | None = None) -> str:
    return mcp_client_id("openmetadata", path)


def render_env(values: dict[str, str]) -> str:
    """The env file text: single-quoted values, so Compose interpolates nothing in them."""
    lines = ["# Written by scripts/setup/prepare-librechat.py; secrets of compose.librechat.yml. Do not edit or share."]
    for name in sorted(values):
        value = values[name]
        if not value or any(ch in value for ch in "'\n\r\x00"):
            raise ValueError(f"{name} has a value that cannot be written to an env file")
        lines.append(f"{name}='{value}'")
    return "\n".join(lines) + "\n"


def write_private(path: Path, text: str) -> bool:
    """Write ``text`` to ``path`` with mode 0600 (atomically); False when it was already so."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file() and not path.is_symlink() and path.read_text(encoding="utf-8") == text:
        path.chmod(0o600)
        return False
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(text)
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
    return True


def main() -> int:
    key = read_anthropic_key()
    if key is None:
        print(MISSING_KEY, file=sys.stderr)
        return 2
    CREDENTIALS.mkdir(parents=True, exist_ok=True)
    runtime = _prepare_runtime()
    values = {name: runtime.read_or_create(file, secrets.token_hex(size)) for name, (file, size) in GENERATED.items()}
    values["ANTHROPIC_API_KEY"] = key
    values["OPENMETADATA_MCP_CLIENT_ID"] = openmetadata_client_id()
    values["GLOSSARY_MCP_CLIENT_ID"] = mcp_client_id("glossary")
    changed = write_private(ENV_FILE, render_env(values))
    state = "written" if changed else "unchanged"
    print(f"LibreChat environment {state}: {ENV_FILE.relative_to(ROOT)} (mode 0600; values not shown).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
