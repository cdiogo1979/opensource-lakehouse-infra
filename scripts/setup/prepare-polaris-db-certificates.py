#!/usr/bin/env python3
"""Create or validate the TLS material of Polaris's database (``polaris-db``).

The audit export logins (the StarRocks catalog ``polaris_audit`` and the purge service)
may only connect over TLS and verify the server (intent 20261126-polaris-audit-capture,
BR-6 to BR-8). The server certificate comes from a local CA, as for StarRocks and LDAP:
private keys stay in ``.runtime/credentials`` (0600), only the CA certificate is staged
for containers. The server certificate is re-issued from the same CA when it expires
within 30 days, so clients keep trusting it.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CREDENTIALS = ROOT / ".runtime/credentials"
MOUNTS = ROOT / ".runtime/container-mounts"
CA_KEY = CREDENTIALS / "polaris-db-ca-key.pem"
CA_CERT = MOUNTS / "polaris-db-ca.crt"
SERVER_CERT = CREDENTIALS / "polaris-db-server.crt"
SERVER_KEY = CREDENTIALS / "polaris-db-server-key.pem"
MATERIALS = (CA_KEY, CA_CERT, SERVER_CERT, SERVER_KEY)
PRIVATE = (CA_KEY, SERVER_KEY)
SAN = "DNS:polaris-db"
RENEW_SECONDS = 30 * 86400
EXTENSIONS = (
    "basicConstraints=critical,CA:FALSE\n"
    "subjectKeyIdentifier=hash\n"
    "authorityKeyIdentifier=keyid,issuer\n"
    f"subjectAltName={SAN}\n"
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


def openssl() -> str:
    path = shutil.which("openssl")
    if path is None:
        raise RuntimeError("OpenSSL is required to prepare the Polaris database TLS certificates.")
    return path


def expires_soon(tool: str, cert: Path, seconds: int | None = None) -> bool:
    """True when the certificate expires within ``seconds`` (default ``RENEW_SECONDS``; ``openssl x509 -checkend``)."""
    seconds = RENEW_SECONDS if seconds is None else seconds
    return run(tool, "x509", "-in", str(cert), "-noout", "-checkend", str(seconds), check=False).returncode != 0


def validate(tool: str) -> None:
    for path in MATERIALS:
        if path.is_symlink() or not path.is_file():
            raise RuntimeError(f"Polaris database TLS material is missing or unsafe: {path.name}")
    for path in PRIVATE:
        if path.stat().st_mode & 0o077:
            raise RuntimeError("Polaris database private key permissions must be 0600.")
    run(tool, "verify", "-CAfile", str(CA_CERT), str(SERVER_CERT))
    san = run(tool, "x509", "-in", str(SERVER_CERT), "-noout", "-ext", "subjectAltName", capture=True).stdout
    if SAN not in san:
        raise RuntimeError("The Polaris database certificate must include its Compose DNS SAN (polaris-db).")
    if expires_soon(tool, SERVER_CERT, 86400):
        raise RuntimeError("The Polaris database certificate expires within a day.")


def issue_server(tool: str, stage: Path, ca_key: Path, ca_cert: Path) -> tuple[Path, Path]:
    """A new server key and certificate signed by the given CA, in ``stage``."""
    key, csr, cert, ext = stage / "server-key.pem", stage / "server.csr", stage / "server.crt", stage / "server.ext"
    ext.write_text(EXTENSIONS, encoding="ascii")
    run(tool, "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048", "-out", str(key))
    run(tool, "req", "-new", "-key", str(key), "-subj", "/CN=polaris-db", "-out", str(csr))
    run(tool, "x509", "-req", "-in", str(csr), "-CA", str(ca_cert), "-CAkey", str(ca_key), "-CAcreateserial",
        "-out", str(cert), "-days", "397", "-sha256", "-extfile", str(ext))
    return key, cert


def install(targets: dict[Path, Path]) -> None:
    for source, target in targets.items():
        os.replace(source, target)
        target.chmod(0o600 if target in PRIVATE else 0o644)


def prepare() -> str:
    for directory in (CREDENTIALS, MOUNTS):
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        if directory.is_symlink() or not directory.is_dir():
            raise RuntimeError("Protected runtime directory is unavailable.")
        directory.chmod(0o700)
    existing = [path.exists() or path.is_symlink() for path in MATERIALS]
    tool = openssl()
    if any(existing):
        if not all(existing):
            raise RuntimeError("Polaris database TLS material is incomplete; refusing automatic replacement.")
        if SERVER_CERT.is_file() and not SERVER_CERT.is_symlink() and expires_soon(tool, SERVER_CERT):
            with tempfile.TemporaryDirectory(prefix="polaris-db-tls-", dir=CREDENTIALS) as temporary:
                key, cert = issue_server(tool, Path(temporary), CA_KEY, CA_CERT)
                install({key: SERVER_KEY, cert: SERVER_CERT})
            validate(tool)
            return "renewed"
        validate(tool)
        return "valid"
    with tempfile.TemporaryDirectory(prefix="polaris-db-tls-", dir=CREDENTIALS) as temporary:
        stage = Path(temporary)
        ca_key, ca_cert = stage / "ca-key.pem", stage / "ca.crt"
        run(tool, "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:3072", "-out", str(ca_key))
        run(tool, "req", "-x509", "-new", "-key", str(ca_key), "-sha256", "-days", "1825", "-subj", "/CN=Lakehouse Polaris DB CA",
            "-addext", "basicConstraints=critical,CA:TRUE", "-addext", "keyUsage=critical,keyCertSign,cRLSign",
            "-addext", "subjectKeyIdentifier=hash", "-out", str(ca_cert))
        key, cert = issue_server(tool, stage, ca_key, ca_cert)
        install({ca_key: CA_KEY, ca_cert: CA_CERT, key: SERVER_KEY, cert: SERVER_CERT})
    validate(tool)
    return "created"


def main() -> int:
    try:
        outcome = prepare()
    except RuntimeError as error:
        print(f"ERROR: {error}")
        return 1
    print(f"Polaris database TLS certificates: {outcome} (key values omitted).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
