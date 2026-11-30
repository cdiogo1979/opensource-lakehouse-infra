#!/usr/bin/env python3
"""The StarRocks JDBC catalogs over the platform's audit exports.

- ``polaris_audit`` (intent 20261126-polaris-audit-capture) reads the views of schema
  ``audit_export`` in Polaris's database as ``polaris_audit_reader``;
- ``airflow_audit`` (intent 20261130-airflow-audit-exposure) reads the views of schema
  ``audit_export`` in Airflow's metadata database as ``airflow_audit_reader``.

Both connect over TLS with the server certificate verified (``sslmode=verify-full``, the
database's CA mounted in the FE and the BE). Their driver is the vendored PostgreSQL JDBC jar in
``drivers/``, verified against ``drivers/postgresql.lock`` before any change (BR-18).
StarRocks masks the password in ``SHOW CREATE CATALOG``, so a fingerprint of the password and
the driver hash, stored under ``.runtime/state``, tells whether a catalog must be recreated
(BR-19, BR-20, AR-12).

Product roles get ``USAGE`` on a catalog and ``SELECT`` on the tables of its ``audit_export``
(a JDBC catalog needs both; the databases' own schemas stay unreadable) through
``platform_sources.<catalog>`` in their product file (bootstrap-starrocks.py ``role_grants``).
``--status`` prints one line per catalog.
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

# The Postgres schema of the views: StarRocks shows Postgres schemas as databases.
EXPORT_DATABASE = "audit_export"
DRIVER_DIR = Path(__file__).resolve().parent / "drivers"
LOCK_FILE = DRIVER_DIR / "postgresql.lock"
# Same paths in the FE and the BE containers (compose.starrocks.yml).
CONTAINER_DRIVER_DIR = "/opt/lakehouse/drivers"
CONTAINER_CERTS = "/run/certs"
STATE_DIR = sr.ROOT / ".runtime" / "state"
SECRET_KEYS = frozenset({"password"})
LOCK_KEYS = ("version", "file", "source_url", "sha256", "license", "retrieved")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_JAR = re.compile(r"postgresql-[0-9][0-9A-Za-z.\-]*\.jar")


@dataclass(frozen=True)
class CatalogSpec:
    """One audit catalog: its name (also the ``platform_sources`` key), login, database and files."""

    name: str
    reader: str
    host: str
    database: str
    ca_file: str
    password_file: Path
    state_file: Path
    label: str

    @property
    def jdbc_uri(self) -> str:
        return f"jdbc:postgresql://{self.host}:5432/{self.database}?sslmode=verify-full&sslrootcert={CONTAINER_CERTS}/{self.ca_file}"


POLARIS = CatalogSpec(
    name="polaris_audit",
    reader="polaris_audit_reader",
    host="polaris-db",
    database="polaris",
    ca_file="polaris-db-ca.crt",
    password_file=sr.CREDENTIALS / "polaris-audit-reader-password",
    state_file=STATE_DIR / "polaris-audit-catalog.sha256",
    label="polaris-audit",
)
AIRFLOW = CatalogSpec(
    name="airflow_audit",
    reader="airflow_audit_reader",
    host="airflow-postgres",
    database="airflow",
    ca_file="airflow-db-ca.crt",
    password_file=sr.CREDENTIALS / "airflow-audit-reader-password",
    state_file=STATE_DIR / "airflow-audit-catalog.sha256",
    label="airflow-audit",
)
SPECS = (POLARIS, AIRFLOW)


def spec_for(name: str) -> CatalogSpec:
    for spec in SPECS:
        if spec.name == name:
            return spec
    raise KeyError(name)


class CatalogError(sr.StarRocksError):
    """A safe failure of an audit catalog step (never a password)."""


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


def catalog_properties(spec: CatalogSpec, password: str, lock: DriverLock) -> dict[str, str]:
    """The catalog's properties (BR-19, AR-12)."""
    return {
        "type": "jdbc",
        "user": spec.reader,
        "password": password,
        "jdbc_uri": spec.jdbc_uri,
        "driver_url": f"file://{CONTAINER_DRIVER_DIR}/{lock.file}",
        "driver_class": "org.postgresql.Driver",
    }


def fingerprint(spec: CatalogSpec, password: str, lock: DriverLock) -> str:
    """Changes with the catalog, the password or the driver; nothing else is derivable from it."""
    return hashlib.sha256(f"{spec.name}\0{password}\0{lock.sha256}".encode("utf-8")).hexdigest()


def plan(existing: dict[str, str] | None, desired: dict[str, str], stored: str | None, current: str) -> Literal["create", "unchanged", "recreate"]:
    """Create when absent; recreate when a non-secret property or the fingerprint differs (BR-20)."""
    if existing is None:
        return "create"
    for key, value in desired.items():
        if key not in SECRET_KEYS and existing.get(key) != value:
            return "recreate"
    return "unchanged" if stored == current else "recreate"


def read_state(path: Path) -> str | None:
    if path.is_symlink() or not path.is_file():
        return None
    value = path.read_text(encoding="utf-8").strip()
    return value if _SHA256.fullmatch(value) else None


def write_state(value: str, path: Path) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.parent.chmod(0o700)
    path.write_text(value + "\n", encoding="utf-8")
    path.chmod(0o600)


def catalog_exists(runner: sr.SqlRunner, spec: CatalogSpec) -> bool:
    return any(row.get("Catalog") == spec.name for row in runner.query("SHOW CATALOGS;", "list catalogs"))


def ensure_catalog(
    runner: sr.SqlRunner,
    spec: CatalogSpec,
    dry_run: bool = False,
    password_file: Path | None = None,
    lock_file: Path = LOCK_FILE,
    state_file: Path | None = None,
) -> str:
    """Create, keep or recreate the catalog; returns ``created``, ``unchanged`` or ``recreated``."""
    password_file = spec.password_file if password_file is None else password_file
    state_file = spec.state_file if state_file is None else state_file
    lock = verify_driver(lock_file)
    password = sr.read_secret(password_file)
    desired = catalog_properties(spec, password, lock)
    current = fingerprint(spec, password, lock)
    existing = None
    if catalog_exists(runner, spec):
        rows = runner.query(f"SHOW CREATE CATALOG {sr.quote_identifier(spec.name)};", f"read catalog {spec.name}")
        existing = sr.parse_catalog_properties(rows[0].get("Create Catalog", "") if rows else "")
    outcome = plan(existing, desired, read_state(state_file), current)
    if dry_run or outcome == "unchanged":
        return outcome if not dry_run else f"{outcome} (dry run)"
    name = sr.quote_identifier(spec.name)
    if outcome == "recreate":
        runner.execute(f"DROP CATALOG {name};", f"drop catalog {spec.name}")
    runner.execute(f"CREATE EXTERNAL CATALOG {name}\n{sr.render_catalog_properties(desired)};", f"create catalog {spec.name}")
    write_state(current, state_file)
    return "created" if outcome == "create" else "recreated"


def status_line(runner: sr.SqlRunner, spec: CatalogSpec) -> str:
    return f"{spec.label:<16} catalog {spec.name} {'present' if catalog_exists(runner, spec) else 'missing'}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--status", action="store_true", help="print whether each catalog exists")
    parser.add_argument("--catalog", choices=[spec.name for spec in SPECS], help="only this catalog (default: all)")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--transport", choices=("docker", "network"), default="docker")
    parser.add_argument("--root-password-file", type=Path, default=sr.CREDENTIALS / "starrocks-root-password")
    args = parser.parse_args(argv)
    try:
        runner = sr.root_runner(args.transport, args.root_password_file)
        specs = [spec_for(args.catalog)] if args.catalog else list(SPECS)
        if args.status:
            for spec in specs:
                print(status_line(runner, spec))
            return 0
        for spec in specs:
            print(f"StarRocks catalog {spec.name}: {ensure_catalog(runner, spec, dry_run=args.dry_run)}.")
    except sr.StarRocksError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
