#!/usr/bin/env python3
"""Create the OpenMetadata module's secrets and stage its mounts (compose.openmetadata.yml).

Creates once, in .runtime/credentials (mode 0600):
  openmetadata-db-password                 the server's Postgres database
  openmetadata-oidc-client-secret          Keycloak client openmetadata (sign-in)
  openmetadata-sync-client-secret          Keycloak client openmetadata-sync (the access sync reads groups)
  starrocks-openmetadata-password          StarRocks user srv-openmetadata (metadata, profiler, samples)
  starrocks-openmetadata-lineage-password  StarRocks user srv-openmetadata-lineage (the two gold tables)
  starrocks-openmetadata-grants-password   StarRocks user srv-openmetadata-grants (the sys grant views)
  openmetadata-airflow-password            Airflow Viewer openmetadata-ingest
  openmetadata-jwt-private.der, openmetadata-jwt-public.der, openmetadata-jwt-key-id
                                           the server's token signing key (RSA 2048, PKCS#8 DER);
                                           the bootstrap signs its short-lived admin token with it (trial T-3)

Stages read-only copies for the containers in .runtime/container-mounts/openmetadata/ and writes
.runtime/container-mounts/openmetadata.env (0600) with the values the server image reads only
from its environment. The bot tokens are written later by infra/openmetadata/bootstrap-openmetadata.py,
the Metabase API key by infra/metabase/bootstrap-metabase.py.
No value is ever printed.

Exit codes: 0 written (or unchanged), 1 a required file or tool is unavailable.
"""

from __future__ import annotations

import importlib.util
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CREDENTIALS = ROOT / ".runtime" / "credentials"
CONTAINER_MOUNTS = ROOT / ".runtime" / "container-mounts"
STAGING = CONTAINER_MOUNTS / "openmetadata"
ENV_FILE = CONTAINER_MOUNTS / "openmetadata.env"

GENERATED = {
    "openmetadata-db-password": 24,
    "openmetadata-oidc-client-secret": 32,
    "openmetadata-sync-client-secret": 32,
    "starrocks-openmetadata-password": 24,
    "starrocks-openmetadata-lineage-password": 24,
    "starrocks-openmetadata-grants-password": 24,
    "openmetadata-airflow-password": 24,
}
PRIVATE_KEY = "openmetadata-jwt-private.der"
PUBLIC_KEY = "openmetadata-jwt-public.der"
KEY_ID = "openmetadata-jwt-key-id"
# Credential file -> name inside .runtime/container-mounts/openmetadata/ (what containers mount).
STAGED = {
    "openmetadata-db-password": "db-password",
    "starrocks-openmetadata-password": "starrocks-password",
    "starrocks-openmetadata-lineage-password": "starrocks-lineage-password",
    "starrocks-openmetadata-grants-password": "starrocks-grants-password",
    "openmetadata-airflow-password": "airflow-password",
    "openmetadata-sync-client-secret": "keycloak-sync-secret",
    PRIVATE_KEY: "jwt-private.der",
    PUBLIC_KEY: "jwt-public.der",
}
REQUIRED = ("starrocks-root-password",)


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def ensure_signing_key() -> str:
    """The RSA key pair (created once) and its key id; returns the key id."""
    private, public, key_id = CREDENTIALS / PRIVATE_KEY, CREDENTIALS / PUBLIC_KEY, CREDENTIALS / KEY_ID
    openssl = shutil.which("openssl")
    if openssl is None:
        raise RuntimeError("openssl is required to create the OpenMetadata signing key")
    if not private.is_file():
        descriptor, temporary = tempfile.mkstemp(prefix=f".{PRIVATE_KEY}.", dir=CREDENTIALS)
        os.close(descriptor)
        try:
            subprocess.run([openssl, "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048",
                            "-outform", "DER", "-out", temporary], check=True, capture_output=True, timeout=60)
            os.chmod(temporary, 0o600)
            os.replace(temporary, private)
        except BaseException:
            Path(temporary).unlink(missing_ok=True)
            raise
        public.unlink(missing_ok=True)
    if not public.is_file():
        subprocess.run([openssl, "pkey", "-inform", "DER", "-in", str(private), "-pubout", "-outform", "DER", "-out", str(public)],
                       check=True, capture_output=True, timeout=60)
    for path in (private, public):
        if path.is_symlink() or not path.is_file() or path.stat().st_size == 0:
            raise RuntimeError(f"Required credential file is unavailable: {path.name}")
        path.chmod(0o600)
    if not key_id.is_file():
        key_id.write_text(str(uuid.uuid4()) + "\n", encoding="utf-8")
    key_id.chmod(0o600)
    return key_id.read_text(encoding="utf-8").strip()


def stage(source_name: str, target_name: str) -> None:
    """A container-readable copy (0644) in a private directory; unchanged files keep their inode."""
    source, destination = CREDENTIALS / source_name, STAGING / target_name
    if source.is_symlink() or not source.is_file():
        raise RuntimeError(f"Required credential file is unavailable: {source_name}")
    data = source.read_bytes()
    if destination.is_file() and not destination.is_symlink() and destination.read_bytes() == data:
        destination.chmod(0o644)
        return
    descriptor, temporary = tempfile.mkstemp(prefix=f".{target_name}.", dir=STAGING)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
        os.chmod(temporary, 0o644)
        os.replace(temporary, destination)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def main() -> int:
    runtime = _load("prepare_runtime", Path(__file__).with_name("prepare-runtime.py"))
    metabase = _load("prepare_metabase", Path(__file__).with_name("prepare-metabase.py"))
    try:
        CREDENTIALS.mkdir(parents=True, exist_ok=True)
        STAGING.mkdir(parents=True, exist_ok=True)
        values = {name: runtime.read_or_create(name, secrets.token_hex(size)) for name, size in GENERATED.items()}
        for name in REQUIRED:
            path = CREDENTIALS / name
            if path.is_symlink() or not path.is_file():
                raise RuntimeError(f"Required credential file is unavailable: {name}; run scripts/lakehouse.sh start first")
        key_id = ensure_signing_key()
        for source, target in STAGED.items():
            stage(source, target)
        changed = metabase.write_private(ENV_FILE, metabase.render_env({
            "OIDC_CLIENT_SECRET": values["openmetadata-oidc-client-secret"],
            "DB_USER_PASSWORD": values["openmetadata-db-password"],
            "JWT_KEY_ID": key_id,
        }).replace("prepare-metabase.py", "prepare-openmetadata.py").replace("compose.metabase.yml", "compose.openmetadata.yml"))
    except Exception as error:  # noqa: BLE001 - a safe message only; no value is in it
        print(f"ERROR: OpenMetadata secrets could not be prepared: {error}", file=sys.stderr)
        return 1
    state = "written" if changed else "unchanged"
    print(f"OpenMetadata secrets ready ({len(GENERATED) + 3} files in .runtime/credentials, mode 0600); "
          f"environment {state}: {ENV_FILE.relative_to(ROOT)} (values not shown).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
