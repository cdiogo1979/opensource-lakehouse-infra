#!/usr/bin/env python3
"""Create or check the platform's Spark lineage storage in RustFS (intent 20261202-spark-openlineage-capture).

  bootstrap-lineage.py [--product FILE ...] [--rotate] [--dry-run]   converge bucket and keys (default: every file)
  bootstrap-lineage.py --remove --product FILE [--dry-run]           remove a product's lineage keys
  bootstrap-lineage.py --check-staged                                 every product environment has a staged key
  bootstrap-lineage.py --status                                       one status line (bucket, versioning, events)

- **Bucket** ``lakehouse-lineage`` (platform-owned, no product access):
  - versioning on, so an overwrite can't erase an event;
  - a lifecycle rule expiring objects and non-current versions after 30 days (OL-9).
- **Write keys:** one per product environment, user ``lineage-<product>-<environment>``.
  - Policy: ``s3:PutObject`` and ``s3:GetObject`` on ``lakehouse-lineage/<product>/<environment>/*`` only; no listing, no delete (OL-7).
  - Stored in ``.runtime/credentials/lineage-keys/<product>-<environment>`` (JSON, 600).
  - Staged for containers in ``.runtime/container-mounts/lineage-keys/<product>-<environment>`` as an AWS shared-credentials file (644), which the OpenLineage S3 transport reads through the driver JVM's ``aws.sharedCredentialsFile`` (OL-6).
- **Reader keys:** one per product that declares ``platform_sources.spark_lineage: read`` for some role, user ``lineage-reader-<product>``.
  - Policy: list and read the whole bucket (OL-8).
  - Stored and staged as JSON (like the checkpoint keys) in ``lineage-reader-keys/<product>``.

Checkpoint keys are untouched (``bootstrap-checkpoint-keys.py``); this script reuses its helpers. Secrets are never printed.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import secrets
import sys
from datetime import datetime, timezone
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "infra" / "products"))
import data_products  # noqa: E402

BUCKET = "lakehouse-lineage"
SOURCE = "spark_lineage"
RETENTION_DAYS = 30
CREDENTIALS = ROOT / ".runtime" / "credentials"
MOUNTS = ROOT / ".runtime" / "container-mounts"
WRITE_STORE, WRITE_STAGE = CREDENTIALS / "lineage-keys", MOUNTS / "lineage-keys"
READER_STORE, READER_STAGE = CREDENTIALS / "lineage-reader-keys", MOUNTS / "lineage-reader-keys"
NAME_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{0,61}[a-z0-9]$")
WRITE_ACTIONS = ("s3:GetObject", "s3:PutObject")
READ_ACTIONS = ("s3:GetObject", "s3:GetObjectVersion")
S3_NS = "{http://s3.amazonaws.com/doc/2006-03-01/}"


def _load(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "infra/rustfs" / file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


CHECKPOINT = _load("rustfs_bootstrap_checkpoint_keys_for_lineage", "bootstrap-checkpoint-keys.py")


class LineageError(Exception):
    """A RustFS or file step failed; the message never holds a secret."""


# --- Names and policies (pure) ------------------------------------------------------------------


def checked_name(name: str) -> str:
    if not isinstance(name, str) or not NAME_PATTERN.fullmatch(name):
        raise LineageError(f"Invalid lineage key name {name!r}.")
    return name


def write_key_name(product: str, environment: str) -> str:
    """``<product>-<environment>``: the staged file and the prefix's two first levels (OL-4)."""
    return checked_name(f"{checked_name(product)}-{checked_name(environment)}")


def write_user(product: str, environment: str) -> str:
    return f"lineage-{write_key_name(product, environment)}"


def reader_user(product: str) -> str:
    return f"lineage-reader-{checked_name(product)}"


def write_policy(product: str, environment: str, bucket: str = BUCKET) -> dict:
    """Put and get below ``<product>/<environment>/`` only: no list, no delete (OL-7)."""
    prefix = f"{checked_name(product)}/{checked_name(environment)}/*"
    return {
        "Version": "2012-10-17",
        "Statement": [{"Effect": "Allow", "Action": list(WRITE_ACTIONS), "Resource": [f"arn:aws:s3:::{bucket}/{prefix}"]}],
    }


def reader_policy(bucket: str = BUCKET) -> dict:
    """List and read every event of the bucket (OL-8)."""
    return {
        "Version": "2012-10-17",
        "Statement": [
            {"Effect": "Allow", "Action": ["s3:ListBucket", "s3:ListBucketVersions"], "Resource": [f"arn:aws:s3:::{bucket}"]},
            {"Effect": "Allow", "Action": list(READ_ACTIONS), "Resource": [f"arn:aws:s3:::{bucket}/*"]},
        ],
    }


def lifecycle_document(days: int = RETENTION_DAYS) -> bytes:
    """Expire objects and non-current versions after ``days`` (OL-9)."""
    return (
        '<LifecycleConfiguration xmlns="http://s3.amazonaws.com/doc/2006-03-01/"><Rule><ID>expire-lineage</ID>'
        "<Filter><Prefix></Prefix></Filter><Status>Enabled</Status>"
        f"<Expiration><Days>{days}</Days></Expiration>"
        f"<NoncurrentVersionExpiration><NoncurrentDays>{days}</NoncurrentDays></NoncurrentVersionExpiration>"
        "</Rule></LifecycleConfiguration>"
    ).encode()


def credentials_file(key: dict) -> str:
    """An AWS shared-credentials file with the key as the default profile."""
    return f"[default]\naws_access_key_id = {key['access_key']}\naws_secret_access_key = {key['secret_key']}\n"


def write_names(products) -> list[tuple[str, str]]:
    """(product, environment) of every product environment."""
    return [(product.name, env.key) for product in products for env in product.environments]


def readers(products) -> list[str]:
    """Products whose file grants ``spark_lineage: read`` to some role."""
    return [product.name for product in products if any(product.platform_source_level(SOURCE, role) == "read" for role in data_products.ROLES)]


# --- RustFS steps -------------------------------------------------------------------------------


def _ok(status: int, step: str, ok=(200, 204)) -> int:
    if status not in ok:
        raise LineageError(f"RustFS {step} failed (HTTP {status}).")
    return status


def ensure_bucket(client, dry_run: bool = False) -> str:
    """Create the bucket if missing, then converge versioning and the lifecycle rule."""
    buckets = _load("rustfs_bootstrap_buckets_for_lineage", "bootstrap-buckets.py")
    exists = buckets.bucket_exists(client, BUCKET)
    if dry_run:
        return "unchanged" if exists else "created"
    if not exists:
        _ok(client.request("PUT", f"/{BUCKET}", {})[0], "create bucket")
    versioning = b'<VersioningConfiguration xmlns="http://s3.amazonaws.com/doc/2006-03-01/"><Status>Enabled</Status></VersioningConfiguration>'
    _ok(client.request("PUT", f"/{BUCKET}", {"versioning": ""}, versioning)[0], "enable versioning")
    # RustFS accepts the rule without Content-MD5 (trial L-11); the signed payload hash covers the body.
    _ok(client.request("PUT", f"/{BUCKET}", {"lifecycle": ""}, lifecycle_document())[0], "set lifecycle")
    return "unchanged" if exists else "created"


class Keys:
    """Lineage write and reader keys; ``client`` signs with the root key on the host."""

    def __init__(self, client, policies, s3_client_class, credentials: Path = CREDENTIALS, mounts: Path = MOUNTS):
        self.client, self.policies, self.s3_client_class = client, policies, s3_client_class
        self.write_store, self.write_stage = credentials / "lineage-keys", mounts / "lineage-keys"
        self.reader_store, self.reader_stage = credentials / "lineage-reader-keys", mounts / "lineage-reader-keys"

    def _admin(self, method: str, path: str, query: dict, body: bytes = b"", ok=(200, 204)) -> int:
        return _ok(self.client.request(method, f"/rustfs/admin/v3/{path}", query, body)[0], path, ok)

    @staticmethod
    def _read(path: Path, user: str) -> dict | None:
        if path.is_symlink() or not path.is_file():
            return None
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            return None
        if not isinstance(value, dict) or set(value) != {"access_key", "secret_key"} or value["access_key"] != user:
            return None
        return value if isinstance(value["secret_key"], str) and value["secret_key"] else None

    def _works(self, user: str, key: dict, writer: str | None) -> bool:
        client = self.s3_client_class(self.client.endpoint, key["access_key"], key["secret_key"])
        if writer is None:  # reader: a listing succeeds
            return client.request("GET", f"/{BUCKET}", {"list-type": "2", "max-keys": "1"})[0] == 200
        # writer: reading a missing object below its prefix is "not found", not "denied"
        return client.request("GET", f"/{BUCKET}/{writer}/.probe-missing", {})[0] in (200, 404)

    def _ensure(self, user: str, policy_name: str, policy: dict, store: Path, stage_path: Path, stage_text, writer: str | None, rotate: bool, dry_run: bool) -> str:
        self.policies.ensure_policy(self.client, policy_name, policy, converge=True, dry_run=dry_run)
        stored = self._read(store, user)
        exists = self._admin("GET", "user-info", {"accessKey": user}, ok=(200, 404)) == 200
        outcome = "created" if not exists else ("rotated" if rotate or stored is None or not self._works(user, stored, writer) else "unchanged")
        if dry_run:
            return outcome
        if outcome != "unchanged":
            stored = {"access_key": user, "secret_key": secrets.token_urlsafe(40)}
            self._admin("PUT", "add-user", {"accessKey": user}, json.dumps({"secretKey": stored["secret_key"], "status": "enabled"}).encode())
            CHECKPOINT._write(store, json.dumps(stored, sort_keys=True), 0o600, 0o700)
        self._admin("PUT", "set-user-or-group-policy", {"policyName": policy_name, "userOrGroup": user, "isGroup": "false"})
        text = stage_text(stored)
        if stage_path.is_symlink() or not stage_path.is_file() or stage_path.read_text(encoding="utf-8") != text:
            CHECKPOINT._write(stage_path, text, 0o644, 0o755)
        return outcome

    def ensure_write(self, product: str, environment: str, *, rotate: bool = False, dry_run: bool = False) -> str:
        name = write_key_name(product, environment)
        user = write_user(product, environment)
        return self._ensure(user, user, write_policy(product, environment), self.write_store / name, self.write_stage / name,
                            credentials_file, f"{product}/{environment}", rotate, dry_run)

    def ensure_reader(self, product: str, *, rotate: bool = False, dry_run: bool = False) -> str:
        user = reader_user(product)
        return self._ensure(user, user, reader_policy(), self.reader_store / product, self.reader_stage / product,
                            lambda key: json.dumps(key, sort_keys=True), None, rotate, dry_run)

    def remove(self, user: str, files: list[Path], *, dry_run: bool = False) -> str:
        if dry_run:
            return "removed"
        self._admin("DELETE", "remove-user", {"accessKey": user}, ok=(200, 204, 404))
        self.policies.remove_policy(self.client, user, False)
        for path in files:
            path.unlink(missing_ok=True)
        return "removed"

    def prune(self, write_keep: list[str], reader_keep: list[str], *, dry_run: bool = False) -> list[str]:
        """Remove users and files of product environments or readers no longer in the model."""
        stale = []
        for folder, keep, user_of in ((self.write_stage, write_keep, lambda n: f"lineage-{n}"), (self.reader_stage, reader_keep, lambda n: f"lineage-reader-{n}")):
            if not folder.is_dir():
                continue
            for path in sorted(folder.iterdir()):
                if path.name.startswith(".") or path.name in keep:
                    continue
                stale.append(path.name)
                store = (self.write_store if folder == self.write_stage else self.reader_store) / path.name
                self.remove(user_of(path.name), [path, store], dry_run=dry_run)
        return stale


def missing_staged(products, mounts: Path = MOUNTS) -> list[str]:
    names = [write_key_name(p, e) for p, e in write_names(products)]
    stage = mounts / "lineage-keys"
    return [name for name in names if (stage / name).is_symlink() or not (stage / name).is_file()]


def status_line(client) -> str:
    """``lineage  bucket …, versioning …, <n> events in the last hour, oldest <age>`` (no secret)."""
    buckets = _load("rustfs_bootstrap_buckets_for_lineage_status", "bootstrap-buckets.py")
    if not buckets.bucket_exists(client, BUCKET):
        return f"{'lineage':<16} bucket {BUCKET} missing"
    status, body = client.request("GET", f"/{BUCKET}", {"versioning": ""})
    versioning = "on" if status == 200 and b"<Status>Enabled</Status>" in body else "off"
    now = datetime.now(timezone.utc)
    recent, oldest, token = 0, None, None
    while True:
        query = {"list-type": "2", "max-keys": "1000"}
        if token:
            query["continuation-token"] = token
        status, body = client.request("GET", f"/{BUCKET}", query)
        if status != 200:
            break
        root = ElementTree.fromstring(body)
        for item in root.iter(f"{S3_NS}Contents"):
            modified = datetime.fromisoformat(item.findtext(f"{S3_NS}LastModified").replace("Z", "+00:00"))
            recent += (now - modified).total_seconds() <= 3600
            oldest = modified if oldest is None or modified < oldest else oldest
        token = root.findtext(f"{S3_NS}NextContinuationToken")
        if root.findtext(f"{S3_NS}IsTruncated") != "true" or not token:
            break
    age = "none" if oldest is None else f"{(now - oldest).days} days"
    return f"{'lineage':<16} bucket {BUCKET} present, versioning {versioning}, {recent} event(s) in the last hour, oldest {age}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--product", type=Path, action="append", default=[])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--remove", action="store_true")
    mode.add_argument("--rotate", action="store_true")
    mode.add_argument("--check-staged", action="store_true")
    mode.add_argument("--status", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    if args.remove and len(args.product) != 1:
        parser.error("--remove needs exactly one --product")
    prefix = "would be " if args.dry_run else ""
    policies = CHECKPOINT._load("rustfs_bootstrap_policies_for_lineage", "bootstrap-policies.py")
    buckets_module = CHECKPOINT._load("rustfs_bootstrap_buckets_for_lineage_main", "bootstrap-buckets.py")
    try:
        selected, every = data_products.resolve_products(args.product, removal=args.remove)
        if args.check_staged:
            missing = missing_staged(every)
            if missing:
                print(f"Lineage keys are not staged for: {', '.join(missing)}. Run the product bootstrap.", file=sys.stderr)
                return 1
            return 0
        endpoint = os.environ.get("RUSTFS_S3_ENDPOINT", "http://127.0.0.1:9000")
        client = buckets_module.S3Client(endpoint, buckets_module.read_secret("rustfs-access-key"), buckets_module.read_secret("rustfs-secret-key"))
        if args.status:
            print(status_line(client))
            return 0
        keys = Keys(client, policies, buckets_module.S3Client)
        if args.remove:
            product = selected[0]
            if product.protected:
                raise data_products.ProductError("The default data product cannot be removed.")
            for _, environment in write_names([product]):
                name = write_key_name(product.name, environment)
                print(f"Lineage key {name}: {prefix}{keys.remove(write_user(product.name, environment), [keys.write_stage / name, keys.write_store / name], dry_run=args.dry_run)}")
            print(f"Lineage reader key {product.name}: {prefix}{keys.remove(reader_user(product.name), [keys.reader_stage / product.name, keys.reader_store / product.name], dry_run=args.dry_run)}")
            return 0
        print(f"Lineage bucket {BUCKET}: {prefix}{ensure_bucket(client, args.dry_run)}")
        for product_name, environment in write_names(selected):
            outcome = keys.ensure_write(product_name, environment, rotate=args.rotate, dry_run=args.dry_run)
            print(f"Lineage key {write_key_name(product_name, environment)}: {prefix}{outcome}")
        for product_name in readers(selected):
            print(f"Lineage reader key {product_name}: {prefix}{keys.ensure_reader(product_name, rotate=args.rotate, dry_run=args.dry_run)}")
        if not args.product:
            for name in keys.prune([write_key_name(p, e) for p, e in write_names(every)], readers(every), dry_run=args.dry_run):
                print(f"Lineage key {name}: {prefix}removed (no longer in the product model)")
        if args.rotate and not args.dry_run:
            print("Restart the Airflow runs and Jupyter servers that use the rotated keys; the old secrets are refused now.")
    except data_products.ProductError as error:
        print(f"Lineage step refused: {error}", file=sys.stderr)
        return 2
    except (LineageError, policies.PolicyBootstrapError, RuntimeError) as error:
        print(f"Lineage step failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
