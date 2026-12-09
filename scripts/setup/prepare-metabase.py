#!/usr/bin/env python3
"""Create the Metabase module's secrets and stage its mounts (compose.metabase.yml).

Creates once, in .runtime/credentials (mode 0600):
  metabase-encryption-key        encrypts connection details in Metabase's database
  metabase-db-password           Metabase's own Postgres database
  metabase-admin-password        the break-glass admin (metabase-admin@lakehouse.local)
  metabase-sync-client-secret    Keycloak client metabase-sync (the sync's service account)
  starrocks-<product>-bi[-uat]-password   one StarRocks BI user per product and environment

The LDAP bind password (ldap-metabase-password) comes from prepare-runtime.py, because the
LDAP service mounts it whether or not Metabase runs. Writes
.runtime/container-mounts/metabase.env (0600) with MB_ENCRYPTION_SECRET_KEY, which the
image reads from no file. No value is ever printed.

Exit codes: 0 written (or unchanged), 1 a required file is unavailable.
"""

from __future__ import annotations

import importlib.util
import os
import secrets
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CREDENTIALS = ROOT / ".runtime" / "credentials"
CONTAINER_MOUNTS = ROOT / ".runtime" / "container-mounts"
ENV_FILE = CONTAINER_MOUNTS / "metabase.env"

# Credential file -> byte length of a new random value (hex, so twice as many characters).
GENERATED = {
    "metabase-encryption-key": 32,
    "metabase-db-password": 24,
    "metabase-admin-password": 24,
    "metabase-sync-client-secret": 32,
}
# Staged read-only for the containers: Postgres and Metabase read the database password,
# the sync its Keycloak client secret. The CAs are staged by prepare-runtime.py.
STAGED = ("metabase-db-password", "metabase-sync-client-secret")
# Made by prepare-runtime.py; read here so start-metabase fails early when it is missing.
REQUIRED = ("ldap-metabase-password", "starrocks-root-password")


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def bi_password_files() -> list[str]:
    """One password file per BI user (BR-10), from the data product files."""
    sys.path.insert(0, str(ROOT / "infra" / "starrocks"))
    import starrocks_common as sr  # noqa: E402

    sr.require_products()
    return [user.password_file for user in sr.BI_USERS]


def render_env(values: dict[str, str]) -> str:
    """The env file text: single-quoted values, so Compose interpolates nothing in them."""
    lines = ["# Written by scripts/setup/prepare-metabase.py; secrets of compose.metabase.yml. Do not edit or share."]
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
    runtime = _load("prepare_runtime", Path(__file__).with_name("prepare-runtime.py"))
    try:
        CREDENTIALS.mkdir(parents=True, exist_ok=True)
        CONTAINER_MOUNTS.mkdir(parents=True, exist_ok=True)
        values = {name: runtime.read_or_create(name, secrets.token_hex(size)) for name, size in GENERATED.items()}
        bi_files = bi_password_files()
        for name in bi_files:
            runtime.read_or_create(name, secrets.token_hex(24))
        for name in REQUIRED:
            path = CREDENTIALS / name
            if path.is_symlink() or not path.is_file():
                raise RuntimeError(f"Required credential file is unavailable: {name}; run scripts/lakehouse.sh start first")
        for name in STAGED:
            runtime.stage_readonly_mount(name)
        changed = write_private(ENV_FILE, render_env({"MB_ENCRYPTION_SECRET_KEY": values["metabase-encryption-key"]}))
    except Exception as error:  # noqa: BLE001 - a safe message only; no value is in it
        print(f"ERROR: Metabase secrets could not be prepared: {error}", file=sys.stderr)
        return 1
    state = "written" if changed else "unchanged"
    print(f"Metabase secrets ready ({len(GENERATED) + len(bi_files)} files in .runtime/credentials, mode 0600); "
          f"environment {state}: {ENV_FILE.relative_to(ROOT)} (values not shown).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
