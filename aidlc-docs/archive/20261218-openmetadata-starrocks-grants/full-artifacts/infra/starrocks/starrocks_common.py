"""Shared StarRocks model, SQL quoting, and transports for the lakehouse bootstraps.

The access model mirrors the Polaris product matrix. SQL always travels over
stdin and client output is captured, never echoed, so passwords, the catalog
secret, and grant details stay out of terminal output and process arguments.
"""

from __future__ import annotations

import ipaddress
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

ROOT = Path(__file__).resolve().parents[2]
CREDENTIALS = ROOT / ".runtime" / "credentials"
FE_CONTAINER = "lakehouse-local-starrocks-fe-1"
FE_HOST = "starrocks-fe"
QUERY_PORT = 9030
# Mounted into the scheduled reconciler; the StarRocks CA that signs the FE certificate.
STARROCKS_CA = "/run/certs/starrocks-ca.crt"


# The product model lives next to this package (infra/products on the host,
# /opt/lakehouse/products in the reconciler image).
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "products"))
import data_products  # noqa: E402


@dataclass(frozen=True)
class Environment:
    name: str
    catalog: str
    namespace: str
    bucket: str
    mv_database: str


@dataclass(frozen=True)
class RoleScope:
    """One managed role's access in one shared catalog and its MV database.

    ``database`` None means catalog-wide (the platform administrator).
    """

    role: str
    catalog: str
    database: str | None
    level: str
    mv_database: str
    mv_level: str


@dataclass(frozen=True)
class Model:
    environments: tuple[Environment, ...]  # the default product's, for the smoke check
    group_roles: dict[str, str]
    managed_roles: tuple[str, ...]
    scopes: tuple[RoleScope, ...]
    mv_databases: tuple[str, ...]
    # Roles that read the StarRocks audit log staging table (platform_sources.starrocks_audit: read).
    audit_readers: tuple[str, ...] = ()
    # Roles that read each audit catalog, by catalog name (platform_sources.<catalog>: read):
    # polaris_audit, airflow_audit (audit_catalogs.SPECS).
    catalog_readers: dict[str, tuple[str, ...]] = field(default_factory=dict)
    # Metabase's service users, one per product and BI environment (BR-10).
    bi_users: tuple["BiUser", ...] = ()
    # OpenMetadata's ingestion users (intent 20261217-openmetadata, BR-9) and the single tables a
    # role reads (role -> (catalog, "namespace.table") pairs), for the lineage reader.
    openmetadata_users: tuple["BiUser", ...] = ()
    table_readers: dict[str, tuple[tuple[str, str], ...]] = field(default_factory=dict)


@dataclass(frozen=True)
class BiUser:
    """A Metabase connection's StarRocks login: one product, one environment, read only (BR-10)."""

    name: str
    product: str
    environment: str
    role: str
    catalog: str
    database: str

    @property
    def password_file(self) -> str:
        return f"starrocks-{self.name.removeprefix('srv-')}-password"


# Metabase connects to the prod and UAT copies of each product, never dev.
BI_ENVIRONMENTS = ("prod", "uat")


def bi_role(product: str, environment: str) -> str:
    """bi_<product>_<env>: underscores, like the product roles."""
    return f"bi_{product}_{environment}"


def bi_user_name(product: str, environment: str) -> str:
    return f"srv-{product}-bi" if environment == "prod" else f"srv-{product}-bi-{environment}"


def bi_users_of(products: list) -> tuple[BiUser, ...]:
    return tuple(
        BiUser(bi_user_name(product.name, env.key), product.name, env.key, bi_role(product.name, env.key), env.catalog, env.namespace)
        for product in products
        for env in product.environments
        if env.key in BI_ENVIRONMENTS
    )


# OpenMetadata (BR-9): one reader of every product's prod and UAT namespaces and MV databases
# (metadata, profiles, sample rows), and one reader of the audit product's two gold lineage tables.
OPENMETADATA_READER_ROLE = "openmetadata_reader"
OPENMETADATA_LINEAGE_ROLE = "openmetadata_lineage"
OPENMETADATA_USER = "srv-openmetadata"
OPENMETADATA_LINEAGE_USER = "srv-openmetadata-lineage"
# Live access grants for the catalog (intent 20261218-openmetadata-starrocks-grants, BR-G1): read
# only the grant views, nothing else.
OPENMETADATA_GRANTS_ROLE = "openmetadata_grants"
OPENMETADATA_GRANTS_USER = "srv-openmetadata-grants"
GRANT_VIEWS = ("sys.grants_to_roles", "sys.grants_to_users", "sys.role_edges")
OPENMETADATA_ENVIRONMENTS = ("prod", "uat")
AUDIT_PRODUCT = "audit"
LINEAGE_GOLD_TABLES = ("lineage_table_latest", "lineage_column_latest")


def openmetadata_users_of(products: list) -> tuple[BiUser, ...]:
    users = [BiUser(OPENMETADATA_USER, "openmetadata", "prod", OPENMETADATA_READER_ROLE, "", "")]
    if any(product.name == AUDIT_PRODUCT for product in products):
        users.append(BiUser(OPENMETADATA_LINEAGE_USER, "openmetadata", "prod", OPENMETADATA_LINEAGE_ROLE, "", ""))
    users.append(BiUser(OPENMETADATA_GRANTS_USER, "openmetadata", "prod", OPENMETADATA_GRANTS_ROLE, "", ""))
    return tuple(users)


def lineage_tables_of(products: list) -> tuple[tuple[str, str], ...]:
    for product in products:
        if product.name == AUDIT_PRODUCT:
            env = next(e for e in product.environments if e.key == "prod")
            return tuple((env.catalog, f"{env.namespace}.{table}") for table in LINEAGE_GOLD_TABLES)
    return ()


PLATFORM_ADMIN_GROUP = data_products.PLATFORM_ADMIN_GROUP
# The platform sources served by a JDBC audit catalog of the same name (audit_catalogs.SPECS).
AUDIT_CATALOG_SOURCES = ("polaris_audit", "airflow_audit")
PLATFORM_ADMIN_ROLE = "role_platform_admin"
PLATFORM_ADMIN_BUILTINS = ("user_admin", "db_admin", "cluster_admin")
SERVICE_ACCOUNT_PREFIX = "service-account-"
# Product writers log in with their Keycloak access token instead of a password, so the
# platform's materialized-view deployer never handles one (mv-promotion). The FE fetches
# the realm keys over the core network; tokens carry the public issuer.
JWT_JWKS_URL = os.environ.get("STARROCKS_JWT_JWKS_URL", "http://keycloak:8080/realms/lakehouse/protocol/openid-connect/certs")
JWT_ISSUER = os.environ.get("KEYCLOAK_ISSUER", "http://keycloak.localhost:8080/realms/lakehouse")
LEVELS = ("none", "read", "write", "manage")
INTERNAL_CATALOG = "default_catalog"


def environments_of(product) -> tuple[Environment, ...]:
    return tuple(Environment(e.key, e.catalog, e.namespace, e.bucket, e.mv_database) for e in product.environments)


def build_model(products: list) -> Model:
    """Roles and scopes for every product (BR-3); the platform administrator manages every catalog."""
    group_roles = {group: data_products.starrocks_role(group) for product in products for group in product.group_names()}
    group_roles[PLATFORM_ADMIN_GROUP] = PLATFORM_ADMIN_ROLE
    scopes = [
        RoleScope(
            data_products.starrocks_role(product.groups[role]), env.catalog, env.namespace,
            product.access[role][env.key], env.mv_database, product.materialized_views[role][env.key],
        )
        for product in products
        for role in data_products.ROLES
        for env in product.environments
    ]
    mv_databases = tuple(env.mv_database for product in products for env in product.environments)
    for catalog in data_products.SHARED_CATALOGS.values():
        scopes.append(RoleScope(PLATFORM_ADMIN_ROLE, catalog, None, "manage", "", "none"))
    for database in mv_databases:
        scopes.append(RoleScope(PLATFORM_ADMIN_ROLE, INTERNAL_CATALOG, None, "none", database, "manage"))
    bi_users = bi_users_of(products)
    # A BI role reads one environment's namespace and nothing else (no MVs: a connection
    # sees one catalog, and the product's MVs live in the internal catalog).
    scopes += [RoleScope(user.role, user.catalog, user.database, "read", "", "none") for user in bi_users]
    scopes += [
        RoleScope(OPENMETADATA_READER_ROLE, env.catalog, env.namespace, "read", env.mv_database, "read")
        for product in products
        for env in product.environments
        if env.key in OPENMETADATA_ENVIRONMENTS
    ]
    openmetadata_users = openmetadata_users_of(products)
    lineage_tables = lineage_tables_of(products)
    default = next((product for product in products if product.protected), None)
    audit_readers = tuple(
        data_products.starrocks_role(product.groups[role])
        for product in products
        for role in data_products.ROLES
        if product.platform_source_level("starrocks_audit", role) == "read"
    )
    catalog_readers = {
        source: tuple(
            data_products.starrocks_role(product.groups[role])
            for product in products
            for role in data_products.ROLES
            if product.platform_source_level(source, role) == "read"
        )
        for source in AUDIT_CATALOG_SOURCES
    }
    return Model(
        environments=environments_of(default) if default else (),
        group_roles=group_roles,
        managed_roles=tuple(dict.fromkeys([*group_roles.values(), *(user.role for user in bi_users),
                                           *(user.role for user in openmetadata_users)])),
        scopes=tuple(scopes),
        mv_databases=mv_databases,
        audit_readers=audit_readers,
        catalog_readers=catalog_readers,
        bi_users=bi_users,
        openmetadata_users=openmetadata_users,
        table_readers={
            **({OPENMETADATA_LINEAGE_ROLE: lineage_tables} if lineage_tables else {}),
            OPENMETADATA_GRANTS_ROLE: tuple((INTERNAL_CATALOG, view) for view in GRANT_VIEWS),
        },
    )


try:
    PRODUCTS = data_products.load_all()
    PRODUCT_ERROR: Exception | None = None
except data_products.ProductError as error:
    PRODUCTS, PRODUCT_ERROR = [], error
MODEL = build_model(PRODUCTS)
ENVIRONMENTS = MODEL.environments
# Keycloak group -> StarRocks role (underscores).
GROUP_ROLES = MODEL.group_roles
MANAGED_ROLES = MODEL.managed_roles
BI_USERS = MODEL.bi_users
OPENMETADATA_USERS = MODEL.openmetadata_users


class StarRocksError(Exception):
    """A safe failure: names an operation or object, never SQL output or secrets."""


# StarRocks binds to LDAP as the user logging in. ${USER} is StarRocks' own
# placeholder; fe.conf would expand it as an environment variable (and the FE
# would refuse to start), so it is a runtime setting: set by the runtime
# bootstrap at every start and re-applied by every user reconcile, because an
# FE restart resets it.
LDAP_BIND_DN_PATTERN = "uid=${USER},ou=people,dc=lakehouse,dc=local"


def ensure_ldap_login(runner: "SqlRunner") -> str:
    """Set the LDAP bind pattern for password logins if the FE lost it."""
    rows = runner.query("ADMIN SHOW FRONTEND CONFIG LIKE 'authentication_ldap_simple_bind_dn_pattern';", "read LDAP bind pattern")
    if rows and rows[0].get("Value") == LDAP_BIND_DN_PATTERN:
        return "already-set"
    runner.execute(
        f"ADMIN SET FRONTEND CONFIG ('authentication_ldap_simple_bind_dn_pattern' = {quote_literal(LDAP_BIND_DN_PATTERN)});",
        "set LDAP bind pattern",
    )
    return "set"


def require_products() -> None:
    """Refuse to change anything while a product file is invalid (BR-6, flow E)."""
    if PRODUCT_ERROR is not None:
        raise StarRocksError(f"The data product files are invalid: {PRODUCT_ERROR}")


def starrocks_enabled(env_file: Path = ROOT / ".env") -> bool:
    """STARROCKS_ENABLED from the environment, then .env; enabled unless 'false'."""
    value = os.environ.get("STARROCKS_ENABLED")
    if value is None and env_file.is_file():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            key, separator, text = line.partition("=")
            if separator and key.strip() == "STARROCKS_ENABLED":
                value = text.strip()
    return (value or "true").strip().lower() != "false"


DEFAULT_AGENT_SUBNET = "10.250.250.0/24"
DEFAULT_BI_SUBNET = "10.250.251.0/24"


def env_setting(name: str, default: str, env_file: Path = ROOT / ".env") -> str:
    """A setting from the environment, then .env, else ``default``."""
    value = os.environ.get(name)
    if value is None and env_file.is_file():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            key, separator, text = line.partition("=")
            if separator and key.strip() == name:
                value = text.strip().strip("'\"")
    return value or default


def subnet_host_pattern(subnet: str, setting: str = "STARROCKS_AGENT_SUBNET") -> str:
    """The StarRocks host pattern of a subnet: 10.250.250.0/24 -> 10.250.250.%.

    Only /8, /16 and /24 map to a ``%`` pattern exactly, so other prefixes are refused.
    ``setting`` names the variable in the error messages.
    """
    match = re.fullmatch(r"(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})/(\d{1,2})", subnet.strip())
    if not match or any(int(part) > 255 for part in match.groups()[:4]):
        raise StarRocksError(f"{setting} is not an IPv4 subnet: {subnet!r}")
    octets, prefix = [int(part) for part in match.groups()[:4]], int(match.group(5))
    if prefix not in (8, 16, 24):
        raise StarRocksError(f"{setting} must be a /8, /16 or /24 subnet")
    kept = prefix // 8
    if any(octets[kept:]):
        raise StarRocksError(f"{setting} has host bits set: {subnet!r}")
    return ".".join(str(octet) for octet in octets[:kept]) + ".%"


def agent_host_pattern(subnet: str) -> str:
    """The host pattern of the LibreChat agent subnet."""
    return subnet_host_pattern(subnet, "STARROCKS_AGENT_SUBNET")


def agent_host() -> str:
    return agent_host_pattern(env_setting("STARROCKS_AGENT_SUBNET", DEFAULT_AGENT_SUBNET))


def bi_host_pattern(bi_subnet: str, agent_subnet: str) -> str:
    """The host pattern of the Metabase subnet, refused when it overlaps the agent subnet (BR-10.6).

    Overlapping patterns would let one service's login match the other's host.
    """
    pattern = subnet_host_pattern(bi_subnet, "STARROCKS_BI_SUBNET")
    agent = subnet_host_pattern(agent_subnet, "STARROCKS_AGENT_SUBNET")
    if ipaddress.ip_network(bi_subnet.strip()).overlaps(ipaddress.ip_network(agent_subnet.strip())):
        raise StarRocksError(f"STARROCKS_BI_SUBNET overlaps STARROCKS_AGENT_SUBNET ({pattern} and {agent})")
    return pattern


DEFAULT_OPENMETADATA_SUBNET = "10.250.252.0/24"


def openmetadata_host() -> str:
    """The host pattern of OpenMetadata's ingestion subnet, refused when it overlaps the agent or BI subnet."""
    subnet = env_setting("OPENMETADATA_INGEST_SUBNET", DEFAULT_OPENMETADATA_SUBNET)
    pattern = subnet_host_pattern(subnet, "OPENMETADATA_INGEST_SUBNET")
    for setting, default in (("STARROCKS_AGENT_SUBNET", DEFAULT_AGENT_SUBNET), ("STARROCKS_BI_SUBNET", DEFAULT_BI_SUBNET)):
        other = env_setting(setting, default)
        if ipaddress.ip_network(subnet.strip()).overlaps(ipaddress.ip_network(other.strip())):
            raise StarRocksError(f"OPENMETADATA_INGEST_SUBNET overlaps {setting}")
    return pattern


def bi_host() -> str:
    return bi_host_pattern(
        env_setting("STARROCKS_BI_SUBNET", DEFAULT_BI_SUBNET), env_setting("STARROCKS_AGENT_SUBNET", DEFAULT_AGENT_SUBNET)
    )


def read_secret(path: Path) -> str:
    if path.is_symlink() or not path.is_file():
        raise StarRocksError(f"Protected file is unavailable: {path.name}")
    value = path.read_text(encoding="utf-8").strip()
    if not value:
        raise StarRocksError(f"Protected file is empty: {path.name}")
    return value


def quote_identifier(name: str) -> str:
    if not name or any(ch in name for ch in "\x00\r\n"):
        raise StarRocksError("Invalid SQL identifier.")
    return "`" + name.replace("`", "``") + "`"


def quote_literal(value: str) -> str:
    if "\x00" in value:
        raise StarRocksError("Invalid SQL literal.")
    escaped = value.replace("\\", "\\\\").replace("'", "\\'").replace("\n", "\\n").replace("\r", "\\r")
    return "'" + escaped + "'"


# Catalog properties as CREATE CATALOG renders them and SHOW CREATE CATALOG prints them.
def render_catalog_properties(properties: dict[str, str]) -> str:
    pairs = ",\n".join(f"  {quote_literal(key)} = {quote_literal(value)}" for key, value in properties.items())
    return f"PROPERTIES (\n{pairs}\n)"


_QUOTED = r"""('(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*")"""
_PAIR = re.compile(_QUOTED + r"\s*=\s*" + _QUOTED, re.S)
_UNESCAPE = {"\\\\": "\\", "\\'": "'", '\\"': '"', "\\n": "\n", "\\r": "\r", "\\t": "\t", "\\0": "\x00"}


def _unquote(text: str) -> str:
    return re.sub(r"\\.", lambda m: _UNESCAPE.get(m.group(0), m.group(0)[1]), text[1:-1])


def parse_catalog_properties(ddl: str) -> dict[str, str]:
    """Properties from a CREATE (EXTERNAL) CATALOG statement, as rendered or as SHOW CREATE prints it."""
    start = ddl.upper().find("PROPERTIES")
    if start < 0:
        return {}
    return {_unquote(key): _unquote(value) for key, value in _PAIR.findall(ddl[start:])}


def user_identity(name: str, host: str = "%") -> str:
    return f"{quote_literal(name)}@{quote_literal(host)}"


_BATCH_ESCAPES = {"\\t": "\t", "\\n": "\n", "\\\\": "\\", "\\0": "\x00"}


def parse_batch_output(text: str) -> list[dict[str, str]]:
    """Parse `mysql --batch` output (header row, tab separated, backslash escaped)."""
    lines = [line for line in text.split("\n") if line != ""]
    if not lines:
        return []
    unescape = lambda field: re.sub(r"\\[tn\\0]", lambda m: _BATCH_ESCAPES[m.group(0)], field)
    header = [unescape(field) for field in lines[0].split("\t")]
    return [dict(zip(header, (unescape(field) for field in line.split("\t")))) for line in lines[1:]]


class SqlRunner(Protocol):
    def query(self, sql: str, operation: str) -> list[dict[str, str]]: ...

    def execute(self, sql: str, operation: str) -> None: ...


class _ClientRunner:
    """Runs a MySQL-protocol client with SQL on stdin and the password in MYSQL_PWD."""

    def __init__(self, password: str | None) -> None:
        self.password = password

    def _command(self) -> list[str]:
        raise NotImplementedError

    def _run(self, sql: str, operation: str) -> str:
        env = dict(os.environ)
        env.pop("MYSQL_PWD", None)
        if self.password:
            env["MYSQL_PWD"] = self.password
        try:
            result = subprocess.run(self._command(), input=sql, capture_output=True, text=True, env=env, timeout=120)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise StarRocksError(f"StarRocks client unavailable during: {operation}") from error
        if result.returncode != 0:
            raise StarRocksError(f"StarRocks statement failed during: {operation}")
        return result.stdout

    def query(self, sql: str, operation: str) -> list[dict[str, str]]:
        return parse_batch_output(self._run(sql, operation))

    def execute(self, sql: str, operation: str) -> None:
        self._run(sql, operation)


class DockerExecRunner(_ClientRunner):
    """Host transport: the FE image's bundled mysql client through `docker exec`."""

    def __init__(self, password: str | None, container: str = FE_CONTAINER) -> None:
        super().__init__(password)
        self.container = container

    def _command(self) -> list[str]:
        # `-e MYSQL_PWD` copies the value from this process's environment, so it
        # never appears in the command line.
        command = ["docker", "exec", "-i"]
        if self.password:
            command += ["-e", "MYSQL_PWD"]
        return command + [self.container, "mysql", "--batch", "-h127.0.0.1", f"-P{QUERY_PORT}", "-uroot"]


class NetworkRunner(_ClientRunner):
    """In-container transport: a local mysql/mariadb client to the FE over the network."""

    def __init__(self, password: str | None, host: str = FE_HOST, port: int = QUERY_PORT) -> None:
        super().__init__(password)
        self.host, self.port = host, port

    def _command(self) -> list[str]:
        # The reconciler image ships the MariaDB client, whose 11.x line turns TLS
        # on by default; the StarRocks query port on the internal network is plain.
        # The FE refuses plain-text connections (ssl_force_secure_transport); verify its certificate.
        return ["mysql", "--batch", "--ssl", f"--ssl-ca={STARROCKS_CA}", "--ssl-verify-server-cert", f"-h{self.host}", f"-P{self.port}", "-uroot"]


def make_runner(transport: str, password: str | None) -> SqlRunner:
    if transport == "docker":
        return DockerExecRunner(password)
    if transport == "network":
        return NetworkRunner(password)
    raise StarRocksError(f"Unknown transport: {transport}")


def root_runner(transport: str, password_file: Path, timeout_seconds: int = 0) -> SqlRunner:
    """A runner authenticated as root with the protected password, waiting for the FE."""
    runner = make_runner(transport, read_secret(password_file))
    deadline = time.monotonic() + timeout_seconds
    while True:
        try:
            runner.query("SELECT 1;", "root login")
            return runner
        except StarRocksError:
            if time.monotonic() >= deadline:
                raise StarRocksError("StarRocks root login failed; is StarRocks running and bootstrapped?") from None
            time.sleep(3)
