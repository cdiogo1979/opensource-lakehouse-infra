"""Pure admission and stable-home naming policy shared by Hub hooks/tests."""

import hashlib
import logging
import re
import sys
from collections.abc import Awaitable, Callable
from pathlib import Path

# The product model is mounted next to this module (/etc/jupyterhub) with the
# product files; in the repository it lives in infra/products.
try:
    import data_products
except ImportError:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "products"))
    import data_products


# The platform administrator is admitted with owner-level data access and is the Hub admin.
ADMIN_GROUPS = frozenset({data_products.PLATFORM_ADMIN_GROUP})
LOG = logging.getLogger("lakehouse.policy")
MAX_ACTIVE_SERVERS = 2
DEFAULT_CPU_LIMIT = 1.0
DEFAULT_MEMORY_LIMIT = "2G"


def approved_groups() -> frozenset[str]:
    """Groups admitted by the product files' apps.jupyterhub, read at every sign-in (BR-6).

    An unreadable or invalid product file fails closed to the platform administrator.
    """
    try:
        return data_products.jupyterhub_groups(data_products.load_all())
    except data_products.ProductError as error:
        LOG.error("Data product files are unusable; admitting only the platform administrator: %s", error)
        return ADMIN_GROUPS


def eligible_group_names(groups: object) -> frozenset[str]:
    """Return admitted role memberships; malformed claims fail closed."""
    if not isinstance(groups, (list, tuple, set)) or any(not isinstance(v, str) for v in groups):
        return frozenset()
    return frozenset(groups).intersection(approved_groups())


CHECKPOINT_ROLES = ("owner", "developer")
CHECKPOINT_ENVIRONMENT = "dev"


def checkpoint_buckets(groups: object, products=None) -> tuple[str, ...]:
    """The dev buckets whose checkpoint keys a user's server receives: products where a group is owner or developer.

    Never a uat or prod bucket; malformed claims give none.
    """
    if not isinstance(groups, (list, tuple, set)) or any(not isinstance(v, str) for v in groups):
        return ()
    products = data_products.load_all() if products is None else products
    member = frozenset(groups)
    return tuple(sorted(
        product.environment(CHECKPOINT_ENVIRONMENT).bucket
        for product in products
        if any(product.group(role) in member for role in CHECKPOINT_ROLES)
    ))


STARROCKS_USERNAME = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")


def starrocks_username(oauth_user) -> str | None:
    """The user's StarRocks user name: the Keycloak ``preferred_username`` (AC-18).

    JupyterHub names users by their Keycloak ID (``sub``); StarRocks users are named
    after the Keycloak username, as the reconciler creates them. Malformed values give none.
    """
    name = oauth_user.get("preferred_username") if isinstance(oauth_user, dict) else None
    return name if isinstance(name, str) and STARROCKS_USERNAME.fullmatch(name) else None


def starrocks_ca_volume(host_path: str, hub_copy: Path) -> dict:
    """The read-only StarRocks CA mount for a user server (AC-22), or none.

    The CA is optional (StarRocks may be off); without it lakehouse_starrocks.connect() says
    the CA is missing. ``hub_copy`` is the Hub's own read-only mount of the same file.
    """
    host = Path(host_path) if host_path else None
    if host is None or not host.is_absolute() or host.name != hub_copy.name or hub_copy.is_symlink() or not hub_copy.is_file():
        return {}
    return {str(host): {"bind": str(hub_copy), "mode": "ro"}}


def checkpoint_key_volumes(buckets, host_dir: str, staged_dir: Path) -> dict[str, dict[str, str]]:
    """Read-only mounts of the staged keys; a missing or unsafe file fails the spawn."""
    host = Path(host_dir)
    if not host.is_absolute() or host.name != "checkpoint-keys":
        raise RuntimeError("The checkpoint key host folder is not configured safely.")
    volumes = {}
    for bucket in buckets:
        staged = staged_dir / bucket
        if staged.is_symlink() or not staged.is_file():
            raise RuntimeError(f"The checkpoint key for {bucket} is missing; run the product bootstrap.")
        volumes[str(host / bucket)] = {"bind": f"/run/secrets/lakehouse-checkpoints/{bucket}", "mode": "ro"}
    return volumes


LINEAGE_SOURCE = "spark_lineage"


def _member_products(groups: object, products) -> list:
    """Products where one of the user's groups is owner or developer; malformed claims give none."""
    if not isinstance(groups, (list, tuple, set)) or any(not isinstance(v, str) for v in groups):
        return []
    products = data_products.load_all() if products is None else products
    member = frozenset(groups)
    return [product for product in products if any(product.group(role) in member for role in CHECKPOINT_ROLES)]


def lineage_key_names(groups: object, products=None) -> tuple[str, ...]:
    """Dev lineage write keys a user's server receives (``<product>-dev``), as the dev checkpoint keys (OL-1).

    Intent 20261202-spark-openlineage-capture. Never a uat or prod key.
    """
    return tuple(sorted(f"{product.name}-{CHECKPOINT_ENVIRONMENT}" for product in _member_products(groups, products)))


def lineage_reader_names(groups: object, products=None) -> tuple[str, ...]:
    """Lineage reader keys (one per product): owner or developer of a product granted ``spark_lineage: read`` (OL-8)."""
    return tuple(sorted(
        product.name for product in _member_products(groups, products)
        if any(product.platform_source_level(LINEAGE_SOURCE, role) == "read" for role in data_products.ROLES)
    ))


def lineage_key_volumes(names, host_dir: str, staged_dir: Path, folder: str, target: str) -> dict[str, dict[str, str]]:
    """Read-only mounts of staged lineage keys. Unlike checkpoint keys, a missing key only means no
    lineage for that product: it never fails the spawn (OL-13)."""
    host = Path(host_dir) if host_dir else None
    if host is None or not host.is_absolute() or host.name != folder:
        return {}
    volumes = {}
    for name in names:
        staged = staged_dir / name
        if staged.is_symlink() or not staged.is_file():
            continue
        volumes[str(host / name)] = {"bind": f"{target}/{name}", "mode": "ro"}
    return volumes


def persistent_home_volume(subject: str) -> str:
    """Use a stable, collision-resistant Docker volume name without exposing sub."""
    if not isinstance(subject, str) or not subject.strip():
        raise ValueError("A stable OIDC subject is required for the user home.")
    digest = hashlib.sha256(subject.encode("utf-8")).hexdigest()[:32]
    return f"lakehouse-jupyter-home-{digest}"


async def attach_data_network(
    docker_call: Callable[..., Awaitable[object]], container_id: str, network_name: str
) -> None:
    """Await the second network attachment before returning to Hub readiness polling."""
    if not container_id or not network_name:
        raise ValueError("Container and network identifiers are required.")
    await docker_call("connect_container_to_network", container_id, network_name)


async def cleanup_partial_server(stop: Callable[..., Awaitable[object]]) -> bool:
    """Stop/remove a partial server while keeping its separately named home volume."""
    try:
        await stop(now=True)
        return True
    except Exception:
        return False
