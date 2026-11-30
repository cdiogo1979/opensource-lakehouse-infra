#!/usr/bin/env python3
"""The StarRocks JDBC catalog ``polaris_audit`` over Polaris's audit export (intent 20261126-polaris-audit-capture).

The catalog reads the three views of schema ``audit_export`` in Polaris's database (contract
AD-1 of the audit data product) as ``polaris_audit_reader``, over TLS with the server
certificate verified (``sslmode=verify-full``, CA ``polaris-db-ca.crt`` mounted in the FE and
the BE). Its driver is the vendored PostgreSQL JDBC jar in ``drivers/``, verified against
``drivers/postgresql.lock`` before any change (BR-18). StarRocks masks the password in
``SHOW CREATE CATALOG``, so a fingerprint of the password and the driver hash, stored under
``.runtime/state``, tells whether the catalog must be recreated (BR-19, BR-20).

Product roles get ``USAGE`` on the catalog and ``SELECT`` on the tables of ``audit_export`` (a JDBC
catalog needs both; Polaris's own schema stays unreadable) through ``platform_sources.polaris_audit`` in their
product file (bootstrap-starrocks.py ``role_grants``). ``--status`` prints one line.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

sys.path.insert(0, str(Path(__file__).resolve().parent))
import starrocks_common as sr  # noqa: E402

CATALOG = "polaris_audit"
# The Postgres schema of the three views: StarRocks shows Postgres schemas as databases.
EXPORT_DATABASE = "audit_export"
READER = "polaris_audit_reader"
DRIVER_DIR = Path(__file__).resolve().parent / "drivers"
LOCK_FILE = DRIVER_DIR / "postgresql.lock"
# Same path in the FE and the BE containers (compose.starrocks.yml).
CONTAINER_DRIVER_DIR = "/opt/lakehouse/drivers"
CONTAINER_CA = "/run/certs/polaris-db-ca.crt"
PASSWORD_FILE = sr.CREDENTIALS / "polaris-audit-reader-password"
STATE_FILE = sr.ROOT / ".runtime" / "state" / "polaris-audit-catalog.sha256"
JDBC_URI = f"jdbc:postgresql://polaris-db:5432/polaris?sslmode=verify-full&sslrootcert={CONTAINER_CA}"
SECRET_KEYS = frozenset({"password"})
LOCK_KEYS = ("version", "file", "source_url", "sha256", "license", "retrieved")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_JAR = re.compile(r"postgresql-[0-9][0-9A-Za-z.\-]*\.jar")


class CatalogError(sr.StarRocksError):
    """A safe failure of the polaris_audit catalog step (never a password)."""


@dataclass(frozen=True)
class DriverLock:
    version: str
    file: str
    source_url: str
    sha256: str
    license: str
    retrieved: str


def parse_lock(text: str) -> DriverLock:
    """The driver lock: ``key: value`` lines, ``#`` comments, every key exactly once."""
    values: dict[str, str] = {}
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        key, separator, value = stripped.partition(":")
        key, value = key.strip(), value.strip()
        if not separator or key not in LOCK_KEYS or key in values or not value:
            raise CatalogError("The PostgreSQL driver lock file is invalid.")
        values[key] = value
    if set(values) != set(LOCK_KEYS) or not _SHA256.fullmatch(values["sha256"]) or not _JAR.fullmatch(values["file"]):
        raise CatalogError("The PostgreSQL driver lock file is incomplete or invalid.")
    return DriverLock(**values)


def render_lock(lock: DriverLock) -> str:
    return "".join(f"{key}: {getattr(lock, key)}\n" for key in LOCK_KEYS)


def verify_driver(lock_file: Path = LOCK_FILE) -> DriverLock:
    """The lock, when the vendored jar's SHA-256 equals it (BR-18)."""
    if lock_file.is_symlink() or not lock_file.is_file():
        raise CatalogError("The PostgreSQL driver lock file is missing.")
    lock = parse_lock(lock_file.read_text(encoding="utf-8"))
    jar = lock_file.parent / lock.file
    if jar.is_symlink() or not jar.is_file():
        raise CatalogError(f"The vendored PostgreSQL driver {lock.file} is missing.")
    if hashlib.sha256(jar.read_bytes()).hexdigest() != lock.sha256:
        raise CatalogError(f"The vendored PostgreSQL driver {lock.file} does not match its locked SHA-256; refusing to use it.")
    return lock


def catalog_properties(password: str, lock: DriverLock) -> dict[str, str]:
    """The catalog's properties (BR-19)."""
    return {
        "type": "jdbc",
        "user": READER,
        "password": password,
        "jdbc_uri": JDBC_URI,
        "driver_url": f"file://{CONTAINER_DRIVER_DIR}/{lock.file}",
        "driver_class": "org.postgresql.Driver",
    }


def fingerprint(password: str, lock: DriverLock) -> str:
    """Changes with the password or the driver; nothing else is derivable from it."""
    return hashlib.sha256(f"{CATALOG}\0{password}\0{lock.sha256}".encode("utf-8")).hexdigest()


def plan(existing: dict[str, str] | None, desired: dict[str, str], stored: str | None, current: str) -> Literal["create", "unchanged", "recreate"]:
    """Create when absent; recreate when a non-secret property or the fingerprint differs (BR-20)."""
    if existing is None:
        return "create"
    for key, value in desired.items():
        if key not in SECRET_KEYS and existing.get(key) != value:
            return "recreate"
    return "unchanged" if stored == current else "recreate"


def read_state(path: Path = STATE_FILE) -> str | None:
    if path.is_symlink() or not path.is_file():
        return None
    value = path.read_text(encoding="utf-8").strip()
    return value if _SHA256.fullmatch(value) else None


def write_state(value: str, path: Path = STATE_FILE) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.parent.chmod(0o700)
    path.write_text(value + "\n", encoding="utf-8")
    path.chmod(0o600)


def catalog_exists(runner: sr.SqlRunner) -> bool:
    return any(row.get("Catalog") == CATALOG for row in runner.query("SHOW CATALOGS;", "list catalogs"))


def ensure_catalog(
    runner: sr.SqlRunner,
    dry_run: bool = False,
    password_file: Path = PASSWORD_FILE,
    lock_file: Path = LOCK_FILE,
    state_file: Path = STATE_FILE,
) -> str:
    """Create, keep or recreate the catalog; returns ``created``, ``unchanged`` or ``recreated``."""
    lock = verify_driver(lock_file)
    password = sr.read_secret(password_file)
    desired = catalog_properties(password, lock)
    current = fingerprint(password, lock)
    existing = None
    if catalog_exists(runner):
        rows = runner.query(f"SHOW CREATE CATALOG {sr.quote_identifier(CATALOG)};", f"read catalog {CATALOG}")
        existing = sr.parse_catalog_properties(rows[0].get("Create Catalog", "") if rows else "")
    outcome = plan(existing, desired, read_state(state_file), current)
    if dry_run or outcome == "unchanged":
        return outcome if not dry_run else f"{outcome} (dry run)"
    name = sr.quote_identifier(CATALOG)
    if outcome == "recreate":
        runner.execute(f"DROP CATALOG {name};", f"drop catalog {CATALOG}")
    runner.execute(f"CREATE EXTERNAL CATALOG {name}\n{sr.render_catalog_properties(desired)};", f"create catalog {CATALOG}")
    write_state(current, state_file)
    return "created" if outcome == "create" else "recreated"


def status_line(runner: sr.SqlRunner) -> str:
    return f"polaris-audit    catalog {CATALOG} {'present' if catalog_exists(runner) else 'missing'}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--status", action="store_true", help="print whether the catalog exists")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--transport", choices=("docker", "network"), default="docker")
    parser.add_argument("--root-password-file", type=Path, default=sr.CREDENTIALS / "starrocks-root-password")
    args = parser.parse_args(argv)
    try:
        runner = sr.root_runner(args.transport, args.root_password_file)
        if args.status:
            print(status_line(runner))
            return 0
        print(f"StarRocks catalog {CATALOG}: {ensure_catalog(runner, dry_run=args.dry_run)}.")
    except sr.StarRocksError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
