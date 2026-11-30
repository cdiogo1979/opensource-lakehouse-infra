"""TLS material of the platform's Postgres databases that export audit views.

Shared by ``prepare-polaris-db-certificates.py`` (``polaris-db``, intent
20261126-polaris-audit-capture) and ``prepare-airflow-db-certificates.py``
(``airflow-postgres``, intent 20261130-airflow-audit-exposure). Each database has its own local
CA: private keys stay in ``.runtime/credentials`` (0600), only the CA certificate is staged
for containers (``.runtime/container-mounts``). The server certificate (SAN ``DNS:<host>``)
is re-issued from the same CA when it expires within 30 days, so clients keep trusting it.
Nothing prints key material.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CREDENTIALS = ROOT / ".runtime/credentials"
MOUNTS = ROOT / ".runtime/container-mounts"
RENEW_SECONDS = 30 * 86400


@dataclass(frozen=True)
class TlsTarget:
    """One database: its Compose host name, the file prefix, the CA's name and a label for messages."""

    host: str
    prefix: str
    ca_name: str
    label: str

    def paths(self, credentials: Path = CREDENTIALS, mounts: Path = MOUNTS) -> dict[str, Path]:
        return {
            "ca_key": credentials / f"{self.prefix}-ca-key.pem",
            "ca_cert": mounts / f"{self.prefix}-ca.crt",
            "server_cert": credentials / f"{self.prefix}-server.crt",
            "server_key": credentials / f"{self.prefix}-server-key.pem",
        }


POLARIS_DB = TlsTarget("polaris-db", "polaris-db", "Lakehouse Polaris DB CA", "Polaris database")
AIRFLOW_DB = TlsTarget("airflow-postgres", "airflow-db", "Lakehouse Airflow DB CA", "Airflow database")


def extensions(target: TlsTarget) -> str:
    return (
        "basicConstraints=critical,CA:FALSE\n"
        "subjectKeyIdentifier=hash\n"
        "authorityKeyIdentifier=keyid,issuer\n"
        f"subjectAltName=DNS:{target.host}\n"
        "extendedKeyUsage=serverAuth\n"
        "keyUsage=digitalSignature,keyEncipherment\n"
    )


def run(*args: str, capture: bool = False, check: bool = True) -> subprocess.CompletedProcess:
    try:
        result = subprocess.run(list(args), check=False, text=True, capture_output=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise RuntimeError("Certificate tooling failed; no key material was displayed.") from error
    if check and result.returncode:
        raise RuntimeError("Certificate tooling failed; no key material was displayed.")
    return result


def openssl(target: TlsTarget) -> str:
    path = shutil.which("openssl")
    if path is None:
        raise RuntimeError(f"OpenSSL is required to prepare the {target.label} TLS certificates.")
    return path


def expires_soon(tool: str, cert: Path, seconds: int | None = None) -> bool:
    """True when the certificate expires within ``seconds`` (default ``RENEW_SECONDS``; ``openssl x509 -checkend``)."""
    seconds = RENEW_SECONDS if seconds is None else seconds
    return run(tool, "x509", "-in", str(cert), "-noout", "-checkend", str(seconds), check=False).returncode != 0


def validate(tool: str, target: TlsTarget, paths: dict[str, Path]) -> None:
    for path in paths.values():
        if path.is_symlink() or not path.is_file():
            raise RuntimeError(f"{target.label} TLS material is missing or unsafe: {path.name}")
    for name in ("ca_key", "server_key"):
        if paths[name].stat().st_mode & 0o077:
            raise RuntimeError(f"{target.label} private key permissions must be 0600.")
    run(tool, "verify", "-CAfile", str(paths["ca_cert"]), str(paths["server_cert"]))
    san = run(tool, "x509", "-in", str(paths["server_cert"]), "-noout", "-ext", "subjectAltName", capture=True).stdout
    if f"DNS:{target.host}" not in san:
        raise RuntimeError(f"The {target.label} certificate must include its Compose DNS SAN ({target.host}).")
    if expires_soon(tool, paths["server_cert"], 86400):
        raise RuntimeError(f"The {target.label} certificate expires within a day.")


def issue_server(tool: str, target: TlsTarget, stage: Path, ca_key: Path, ca_cert: Path) -> tuple[Path, Path]:
    """A new server key and certificate signed by the given CA, in ``stage``."""
    key, csr, cert, ext = stage / "server-key.pem", stage / "server.csr", stage / "server.crt", stage / "server.ext"
    ext.write_text(extensions(target), encoding="ascii")
    run(tool, "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048", "-out", str(key))
    run(tool, "req", "-new", "-key", str(key), "-subj", f"/CN={target.host}", "-out", str(csr))
    run(tool, "x509", "-req", "-in", str(csr), "-CA", str(ca_cert), "-CAkey", str(ca_key), "-CAcreateserial",
        "-out", str(cert), "-days", "397", "-sha256", "-extfile", str(ext))
    return key, cert


def install(targets: dict[Path, Path], private: tuple[Path, ...]) -> None:
    for source, destination in targets.items():
        os.replace(source, destination)
        destination.chmod(0o600 if destination in private else 0o644)


def prepare(target: TlsTarget, credentials: Path | None = None, mounts: Path | None = None) -> str:
    """Create the material once, renew the server certificate near expiry, validate it; returns ``created``, ``renewed`` or ``valid``."""
    credentials = CREDENTIALS if credentials is None else credentials
    mounts = MOUNTS if mounts is None else mounts
    for directory in (credentials, mounts):
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        if directory.is_symlink() or not directory.is_dir():
            raise RuntimeError("Protected runtime directory is unavailable.")
        directory.chmod(0o700)
    paths = target.paths(credentials, mounts)
    private = (paths["ca_key"], paths["server_key"])
    existing = [path.exists() or path.is_symlink() for path in paths.values()]
    tool = openssl(target)
    if any(existing):
        if not all(existing):
            raise RuntimeError(f"{target.label} TLS material is incomplete; refusing automatic replacement.")
        cert = paths["server_cert"]
        if cert.is_file() and not cert.is_symlink() and expires_soon(tool, cert):
            with tempfile.TemporaryDirectory(prefix=f"{target.prefix}-tls-", dir=credentials) as temporary:
                key, new_cert = issue_server(tool, target, Path(temporary), paths["ca_key"], paths["ca_cert"])
                install({key: paths["server_key"], new_cert: cert}, private)
            validate(tool, target, paths)
            return "renewed"
        validate(tool, target, paths)
        return "valid"
    with tempfile.TemporaryDirectory(prefix=f"{target.prefix}-tls-", dir=credentials) as temporary:
        stage = Path(temporary)
        ca_key, ca_cert = stage / "ca-key.pem", stage / "ca.crt"
        run(tool, "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:3072", "-out", str(ca_key))
        run(tool, "req", "-x509", "-new", "-key", str(ca_key), "-sha256", "-days", "1825", "-subj", f"/CN={target.ca_name}",
            "-addext", "basicConstraints=critical,CA:TRUE", "-addext", "keyUsage=critical,keyCertSign,cRLSign",
            "-addext", "subjectKeyIdentifier=hash", "-out", str(ca_cert))
        key, cert = issue_server(tool, target, stage, ca_key, ca_cert)
        install({ca_key: paths["ca_key"], ca_cert: paths["ca_cert"], key: paths["server_key"], cert: paths["server_cert"]}, private)
    validate(tool, target, paths)
    return "created"


def main(target: TlsTarget) -> int:
    try:
        outcome = prepare(target)
    except RuntimeError as error:
        print(f"ERROR: {error}")
        return 1
    print(f"{target.label} TLS certificates: {outcome} (key values omitted).")
    return 0
