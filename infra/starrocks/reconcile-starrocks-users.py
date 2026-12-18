#!/usr/bin/env python3
"""Synchronize StarRocks LDAP-login users and role grants with Keycloak product groups.

Every Keycloak user in a product group gets a StarRocks user holding exactly the
managed roles of its groups as default roles. Each such person (not the writers) also
gets an agent login, '<name>'@'<agent subnet pattern>' IDENTIFIED WITH
authentication_oauth2, with the same roles: the LibreChat agent's StarRocks MCP
server connects from that subnet and the person signs in through Keycloak, so the
agent sees only what the person may see. Users on other hosts are left alone. People log in with their username and
LDAP password (`authentication_ldap_simple`, over TLS); each product's writer user
logs in with its Keycloak access token (`authentication_jwt`), as the platform's
materialized-view deployer does. Platform admins also get the built-in admin roles.
A user on the wrong login method is switched in place, keeping its grants and the
materialized views it owns. Managed users who left every
product group are dropped. Root, built-in users, and native-password users are
never changed. If Keycloak cannot be read, or returns no product-group members,
nothing is applied.

Metabase's service users, 'srv-<product>-bi[-uat]'@'<BI subnet pattern>' with a
native password and only their bi_<product>_<env> role, are reconciled on the BI host:
grants always, creation only with --create-bi (start-metabase, which has the password
files), password changes only with --rotate-bi <product>. BI users of a removed product
are dropped; other users on that host are left alone.

OpenMetadata's ingestion users, 'srv-openmetadata' and 'srv-openmetadata-lineage' on the
OpenMetadata ingestion subnet (intent 20261217-openmetadata, BR-9), follow the same rules:
grants always, creation only with --create-openmetadata (start-openmetadata).

With --bind-pattern-only it only re-applies the LDAP bind pattern that an FE
restart resets, so password logins recover even while the user sync is refused.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import starrocks_common as sr  # noqa: E402

REALM = "lakehouse"
# People log in with their LDAP password (the FE binds as uid=<user>,ou=people);
# product writers with their Keycloak token. Either is switched in place when wrong.
LDAP_PLUGIN = "AUTHENTICATION_LDAP_SIMPLE"
JWT_PLUGIN = "AUTHENTICATION_JWT"
MANAGED_PLUGINS = frozenset({LDAP_PLUGIN, JWT_PLUGIN})
OAUTH2_PLUGIN = "AUTHENTICATION_OAUTH2"
AGENT_PLUGINS = frozenset({OAUTH2_PLUGIN})
# Metabase's service users log in with a native password (BR-10).
NATIVE_PLUGIN = "MYSQL_NATIVE_PASSWORD"
BI_PLUGINS = frozenset({NATIVE_PLUGIN})
BI_USER_NAME = re.compile(r"^srv-[a-z][a-z0-9]{1,19}-bi(?:-[a-z]+)?$")
GRANTABLE_ROLES = frozenset(sr.MANAGED_ROLES) | frozenset(sr.PLATFORM_ADMIN_BUILTINS)


@dataclass(frozen=True)
class UserState:
    name: str
    plugin: str
    roles: frozenset[str]


@dataclass
class UserPlan:
    create: list[tuple[str, frozenset[str]]] = field(default_factory=list)
    grant: list[tuple[str, str]] = field(default_factory=list)
    revoke: list[tuple[str, str]] = field(default_factory=list)
    defaults: list[str] = field(default_factory=list)
    drop: list[str] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)
    switch: list[str] = field(default_factory=list)
    token_users: frozenset[str] = frozenset()
    # "%" for people's and writers' users; the agent subnet pattern for agent logins.
    host: str = "%"
    agent: bool = False

    def plugin_for(self, name: str) -> str:
        if self.agent:
            return OAUTH2_PLUGIN
        return JWT_PLUGIN if name in self.token_users else LDAP_PLUGIN

    def is_empty(self) -> bool:
        return not (self.create or self.switch or self.grant or self.revoke or self.defaults or self.drop)


@dataclass
class BiPlan:
    """Changes to Metabase's StarRocks users on the BI host (BR-10)."""

    create: list[sr.BiUser] = field(default_factory=list)
    rotate: list[sr.BiUser] = field(default_factory=list)
    grant: list[tuple[str, str]] = field(default_factory=list)
    revoke: list[tuple[str, str]] = field(default_factory=list)
    defaults: list[str] = field(default_factory=list)
    drop: list[str] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)
    # Desired users that don't exist and won't be created now (scheduled mode, or no password file).
    waiting: list[str] = field(default_factory=list)

    def is_empty(self) -> bool:
        return not (self.create or self.rotate or self.grant or self.revoke or self.defaults or self.drop)


# ---- Pure planning ----

def desired_users(memberships: dict[str, set[str]]) -> dict[str, frozenset[str]]:
    """Keycloak username -> StarRocks roles, for users in at least one product group (SR-13, SR-14)."""
    desired: dict[str, frozenset[str]] = {}
    for username, groups in memberships.items():
        if username.startswith(sr.SERVICE_ACCOUNT_PREFIX):
            continue
        roles = {sr.GROUP_ROLES[group] for group in groups if group in sr.GROUP_ROLES}
        if not roles:
            continue
        if sr.PLATFORM_ADMIN_GROUP in groups:
            roles |= set(sr.PLATFORM_ADMIN_BUILTINS)
        desired[username] = frozenset(roles)
    return desired


def agent_desired(desired: dict[str, frozenset[str]], token_users: frozenset[str]) -> dict[str, frozenset[str]]:
    """The people who get an agent login: every desired user except the product writers."""
    return {name: roles for name, roles in desired.items() if name not in token_users}


def plan_users(current: dict[str, UserState], desired: dict[str, frozenset[str]], token_users: frozenset[str] = frozenset(),
               agent_host: str | None = None) -> UserPlan:
    """Changes that make managed users match the desired users and login methods (SR-14, SR-16, BR-3).

    ``token_users`` (the product writers) log in with a Keycloak token; everyone else with LDAP.
    With ``agent_host``, ``current`` holds the users on that host and the plan is for agent
    logins (OAuth2 only; a user there with another login method is a conflict).
    """
    plan = UserPlan(token_users=frozenset(token_users), host=agent_host or "%", agent=agent_host is not None)
    managed = AGENT_PLUGINS if plan.agent else MANAGED_PLUGINS
    for name in sorted(desired):
        roles = desired[name]
        state = current.get(name)
        if state is None:
            plan.create.append((name, roles))
            plan.grant += [(name, role) for role in sorted(roles)]
            plan.defaults.append(name)
            continue
        if state.plugin not in managed:
            plan.conflicts.append(name)
            continue
        if state.plugin != plan.plugin_for(name):
            plan.switch.append(name)
        missing = sorted(roles - state.roles)
        extra = sorted((state.roles & GRANTABLE_ROLES) - roles)
        plan.grant += [(name, role) for role in missing]
        plan.revoke += [(name, role) for role in extra]
        if missing or extra:
            plan.defaults.append(name)
    plan.drop = sorted(name for name, state in current.items() if state.plugin in managed and name not in desired)
    return plan


def plan_bi_users(current: dict[str, UserState], users: tuple[sr.BiUser, ...], available: frozenset[str] = frozenset(),
                  create: bool = False, rotate: frozenset[str] = frozenset()) -> BiPlan:
    """Changes that make the BI users on the BI host match ``users`` (BR-10.3, BR-10.4, BR-10.5).

    ``current`` holds the users on the BI host. ``available`` names the users whose password
    file exists. Users are created only with ``create`` (start-metabase); passwords change
    only for the products in ``rotate``. Each user holds exactly its own BI role.
    """
    plan = BiPlan()
    wanted = {user.name for user in users}
    for user in sorted(users, key=lambda u: u.name):
        state = current.get(user.name)
        if state is None:
            if create and user.name in available:
                plan.create.append(user)
                plan.grant.append((user.name, user.role))
                plan.defaults.append(user.name)
            else:
                plan.waiting.append(user.name)
            continue
        if state.plugin not in BI_PLUGINS:
            plan.conflicts.append(user.name)
            continue
        if user.product in rotate and user.name in available:
            plan.rotate.append(user)
        missing = [user.role] if user.role not in state.roles else []
        extra = sorted((state.roles & GRANTABLE_ROLES) - {user.role})
        plan.grant += [(user.name, role) for role in missing]
        plan.revoke += [(user.name, role) for role in extra]
        if missing or extra:
            plan.defaults.append(user.name)
    # A product or environment that is gone: its BI user goes too. Other users on the host are left alone.
    plan.drop = sorted(
        name for name, state in current.items()
        if state.plugin in BI_PLUGINS and BI_USER_NAME.match(name) and name not in wanted
    )
    return plan


def native_password_hash(password: str) -> str:
    """The mysql_native_password hash, so the SQL never carries the password itself."""
    return "*" + hashlib.sha1(hashlib.sha1(password.encode("utf-8")).digest()).hexdigest().upper()


def render_bi_plan(plan: BiPlan, host: str, passwords: dict[str, str] | None = None) -> list[tuple[str, str]]:
    """(SQL, operation) in apply order. Without ``passwords`` (dry run) the hash is a placeholder."""
    statements: list[tuple[str, str]] = []

    def who(name: str) -> str:
        return sr.user_identity(name, host)

    def identified(name: str) -> str:
        value = native_password_hash(passwords[name]) if passwords is not None else "<hash of the password file>"
        return f"IDENTIFIED BY PASSWORD {sr.quote_literal(value)}"

    for user in plan.create:
        statements.append((f"CREATE USER IF NOT EXISTS {who(user.name)} {identified(user.name)};", f"create BI user {user.name}"))
    for user in plan.rotate:
        statements.append((f"ALTER USER {who(user.name)} {identified(user.name)};", f"rotate the password of BI user {user.name}"))
    for name, role in plan.grant:
        statements.append((f"GRANT {sr.quote_identifier(role)} TO USER {who(name)};", f"grant {role} to BI user {name}"))
    for name, role in plan.revoke:
        statements.append((f"REVOKE {sr.quote_identifier(role)} FROM USER {who(name)};", f"revoke {role} from BI user {name}"))
    for name in plan.defaults:
        statements.append((f"SET DEFAULT ROLE ALL TO {who(name)};", f"default roles of BI user {name}"))
    for name in plan.drop:
        statements.append((f"DROP USER {who(name)};", f"drop BI user {name}"))
    return statements


def bi_passwords(users: tuple[sr.BiUser, ...], credentials: Path) -> dict[str, str]:
    """The BI passwords whose files exist (BR-10.5: the scheduled reconciler has none)."""
    passwords: dict[str, str] = {}
    for user in users:
        path = credentials / user.password_file
        if path.exists():
            passwords[user.name] = sr.read_secret(path)
    return passwords


def render_plan(plan: UserPlan) -> list[tuple[str, str]]:
    """(SQL, operation) in apply order: create, switch, grant, revoke, default roles, drop."""
    statements: list[tuple[str, str]] = []
    kind = "agent login" if plan.agent else "user"

    def who(name: str) -> str:
        return sr.user_identity(name, plan.host)

    def label(name: str) -> str:
        return f"agent login {name}" if plan.agent else name

    for name, _roles in plan.create:
        statements.append((f"CREATE USER IF NOT EXISTS {who(name)} {login_clause(plan.plugin_for(name))};", f"create {kind} {name}"))
    for name in plan.switch:
        # ALTER keeps the user's grants and the objects it owns (materialized views).
        target = "token" if plan.plugin_for(name) == JWT_PLUGIN else "LDAP"
        statements.append((f"ALTER USER {who(name)} {login_clause(plan.plugin_for(name))};", f"switch {name} to {target} login"))
    for name, role in plan.grant:
        statements.append((f"GRANT {sr.quote_identifier(role)} TO USER {who(name)};", f"grant {role} to {label(name)}"))
    for name, role in plan.revoke:
        statements.append((f"REVOKE {sr.quote_identifier(role)} FROM USER {who(name)};", f"revoke {role} from {label(name)}"))
    for name in plan.defaults:
        statements.append((f"SET DEFAULT ROLE ALL TO {who(name)};", f"default roles of {label(name)}"))
    for name in plan.drop:
        statements.append((f"DROP USER {who(name)};", f"drop {kind} {name}"))
    return statements


def login_clause(plugin: str) -> str:
    """``IDENTIFIED WITH ...`` for a login method: LDAP, or a Keycloak token checked against the realm keys."""
    if plugin == OAUTH2_PLUGIN:
        # No AS clause: the FE-wide oauth2_* settings in fe.conf apply (fe-entrypoint.sh).
        return "IDENTIFIED WITH authentication_oauth2"
    if plugin == JWT_PLUGIN:
        settings = {"jwks_url": sr.JWT_JWKS_URL, "principal_field": "preferred_username", "required_issuer": sr.JWT_ISSUER}
        return f"IDENTIFIED WITH authentication_jwt AS {sr.quote_literal(json.dumps(settings, sort_keys=True))}"
    return "IDENTIFIED WITH authentication_ldap_simple"


def token_users() -> frozenset[str]:
    """The product writers' usernames: they log in with tokens."""
    return frozenset(product.writer_user.username for product in sr.PRODUCTS)


# ---- Keycloak ----

class KeycloakError(Exception):
    pass


def _http(url: str, token: str | None = None, data: bytes | None = None) -> object:
    request = urllib.request.Request(url, data=data, headers={"Authorization": f"Bearer {token}"} if token else {})
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return json.load(response)
    except (urllib.error.URLError, OSError, ValueError) as error:
        raise KeycloakError("Keycloak request failed") from error


# Product groups that are gone from Keycloak (a product being removed); their roles
# are no longer required to exist.
MISSING_GROUPS: set[str] = set()


def read_keycloak_memberships(base_url: str, admin_password: str) -> dict[str, set[str]]:
    form = urllib.parse.urlencode({"grant_type": "password", "client_id": "admin-cli", "username": "admin", "password": admin_password}).encode()
    token = _http(f"{base_url}/realms/master/protocol/openid-connect/token", data=form).get("access_token")  # type: ignore[union-attr]
    if not token:
        raise KeycloakError("Keycloak admin login failed")
    memberships: dict[str, set[str]] = {}
    for group in sr.GROUP_ROLES:
        found = _http(f"{base_url}/admin/realms/{REALM}/groups?" + urllib.parse.urlencode({"search": group, "exact": "true"}), token)
        matches = [item for item in found or [] if item.get("name") == group]  # type: ignore[union-attr]
        if not matches and group != sr.PLATFORM_ADMIN_GROUP:
            # A product being removed: its groups are gone, so its members lose its roles.
            print(f"Keycloak group {group} is missing; treating it as empty.")
            MISSING_GROUPS.add(group)
            continue
        if len(matches) != 1:
            raise KeycloakError(f"Keycloak group {group} not found")
        first = 0
        while True:
            page = _http(f"{base_url}/admin/realms/{REALM}/groups/{matches[0]['id']}/members?first={first}&max=500", token)
            for user in page or []:  # type: ignore[union-attr]
                if user.get("username") and user.get("enabled", True):
                    memberships.setdefault(user["username"], set()).add(group)
            if len(page or []) < 500:  # type: ignore[arg-type]
                break
            first += 500
    return memberships


# ---- StarRocks ----

def _identity(text: str) -> tuple[str, str]:
    # 'name'@'host' -> (name, host); user names cannot contain @.
    name, _, host = text.partition("@")
    return name.strip().strip("'`\""), (host.strip().strip("'`\"") or "%")


def read_starrocks_users(runner: sr.SqlRunner, host: str = "%", managed: frozenset[str] = MANAGED_PLUGINS) -> dict[str, UserState]:
    """Users on ``host`` by name, with their roles when their login method is in ``managed``."""
    rows = runner.query("SHOW ALL AUTHENTICATION;", "list users")
    users: dict[str, UserState] = {}
    for row in rows:
        name, user_host = _identity(row.get("UserIdentity", ""))
        plugin = (row.get("AuthPlugin") or "").strip().upper()
        if not name or name == "root" or user_host != host:
            continue
        roles: frozenset[str] = frozenset()
        if plugin in managed:
            grants = runner.query(f"SHOW GRANTS FOR {sr.user_identity(name, host)};", f"read grants of {name}@{host}")
            roles = frozenset(role for grant in grants for role in parse_user_roles(grant.get("Grants", "")))
        users[name] = UserState(name, plugin, roles)
    return users


def missing_managed_roles(runner: sr.SqlRunner) -> list[str]:
    rows = runner.query("SHOW ROLES;", "list roles")
    present = {row.get("Name") or row.get("RoleName") or "" for row in rows}
    retired = {sr.GROUP_ROLES[group] for group in MISSING_GROUPS}
    return [role for role in sr.MANAGED_ROLES if role not in present and role not in retired]


_ROLE_GRANT = re.compile(r"^GRANT\s+((?:'[^']+'\s*,\s*)*'[^']+')\s+TO\s+(?:USER\s+)?'", re.I)


def parse_user_roles(statement: str) -> set[str]:
    """Role names from a role-grant line such as GRANT 'r1', 'r2' TO 'user'@'%'; privilege grants yield nothing."""
    match = _ROLE_GRANT.match(statement.strip())
    return set(re.findall(r"'([^']+)'", match.group(1))) if match else set()


def ensure_bind_pattern(transport: str, root_password_file: Path, dry_run: bool = False) -> int:
    """Re-apply the LDAP bind pattern if the FE lost it; needs no Keycloak and no product files."""
    try:
        runner = sr.root_runner(transport, root_password_file)
        if dry_run:
            rows = runner.query("ADMIN SHOW FRONTEND CONFIG LIKE 'authentication_ldap_simple_bind_dn_pattern';", "read LDAP bind pattern")
            state = "already-set" if rows and rows[0].get("Value") == sr.LDAP_BIND_DN_PATTERN else "would be set"
        else:
            state = sr.ensure_ldap_login(runner)
    except sr.StarRocksError as error:
        print(f"ERROR: StarRocks LDAP bind pattern check failed: {error}", file=sys.stderr)
        return 1
    if state == "set":
        print("StarRocks LDAP bind pattern was missing (FE restart) and is set again.")
    else:
        print(f"StarRocks LDAP bind pattern: {state}.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--transport", choices=("docker", "network"), default="docker")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--keycloak-url", default="http://127.0.0.1:8080")
    parser.add_argument("--keycloak-admin-password-file", type=Path, default=sr.CREDENTIALS / "keycloak-admin-password")
    parser.add_argument("--root-password-file", type=Path, default=sr.CREDENTIALS / "starrocks-root-password")
    parser.add_argument("--bind-pattern-only", action="store_true", help="only re-apply the LDAP bind pattern after an FE restart")
    parser.add_argument("--create-bi", action="store_true", help="create missing Metabase BI users from their password files (start-metabase)")
    parser.add_argument("--create-openmetadata", action="store_true",
                        help="create missing OpenMetadata ingestion users from their password files (start-openmetadata)")
    parser.add_argument("--rotate-bi", action="append", default=[], metavar="PRODUCT",
                        help="set the BI users' passwords of PRODUCT from their files again (repeatable)")
    parser.add_argument("--credentials-dir", type=Path, default=sr.CREDENTIALS)
    args = parser.parse_args(argv)
    if not sr.starrocks_enabled():
        print("NOTICE: StarRocks is disabled (STARROCKS_ENABLED=false); skipping the StarRocks user reconcile.")
        return 0
    if args.bind_pattern_only:
        return ensure_bind_pattern(args.transport, args.root_password_file, args.dry_run)
    try:
        sr.require_products()
    except sr.StarRocksError as error:
        print(f"ERROR: StarRocks user reconcile refused: {error}", file=sys.stderr)
        return 1
    try:
        memberships = read_keycloak_memberships(args.keycloak_url, sr.read_secret(args.keycloak_admin_password_file))
    except (KeycloakError, sr.StarRocksError) as error:
        print(f"ERROR: StarRocks user reconcile aborted, nothing changed: {error}.", file=sys.stderr)
        return 1
    desired = desired_users(memberships)
    try:
        agent_host = sr.agent_host()
        bi_host = sr.bi_host()
        unknown = sorted(set(args.rotate_bi) - {user.product for user in sr.BI_USERS})
        if unknown:
            raise sr.StarRocksError("--rotate-bi names no product with BI users: " + ", ".join(unknown))
        passwords = bi_passwords(sr.BI_USERS, args.credentials_dir) if (args.create_bi or args.rotate_bi) else {}
        om_host = sr.openmetadata_host()
        om_passwords = bi_passwords(sr.OPENMETADATA_USERS, args.credentials_dir) if args.create_openmetadata else {}
    except sr.StarRocksError as error:
        print(f"ERROR: StarRocks user reconcile refused: {error}", file=sys.stderr)
        return 1
    if not desired:
        print("ERROR: Keycloak returned no product-group members; refusing to change StarRocks users.", file=sys.stderr)
        return 1
    try:
        runner = sr.root_runner(args.transport, args.root_password_file)
        missing = missing_managed_roles(runner)
        if missing:
            # The scheduled reconciler can run before the product bootstrap creates
            # the roles; creating users then would leave them without grants.
            print("ERROR: StarRocks roles are not bootstrapped yet (" + ", ".join(missing)
                  + "); run infra/starrocks/bootstrap-starrocks.py first. Nothing changed.", file=sys.stderr)
            return 1
        if not args.dry_run and sr.ensure_ldap_login(runner) == "set":
            print("StarRocks LDAP bind pattern was missing (FE restart) and is set again.")
        writers = token_users()
        plan = plan_users(read_starrocks_users(runner), desired, writers)
        if not args.dry_run:
            for sql, operation in render_plan(plan):
                runner.execute(sql, operation)
        agents = plan_users(read_starrocks_users(runner, agent_host, AGENT_PLUGINS), agent_desired(desired, writers), agent_host=agent_host)
        for sql, operation in render_plan(agents):
            if args.dry_run:
                print(f"would run: {sql}")
            else:
                runner.execute(sql, operation)
        bi = plan_bi_users(read_starrocks_users(runner, bi_host, BI_PLUGINS), sr.BI_USERS, frozenset(passwords),
                           create=args.create_bi, rotate=frozenset(args.rotate_bi))
        for sql, operation in render_bi_plan(bi, bi_host, None if args.dry_run else passwords):
            if args.dry_run:
                print(f"would run: {sql}")
            else:
                runner.execute(sql, operation)
        om = plan_bi_users(read_starrocks_users(runner, om_host, BI_PLUGINS), sr.OPENMETADATA_USERS, frozenset(om_passwords),
                           create=args.create_openmetadata)
        om.drop = []  # only reset removes them (the module may just be stopped)
        for sql, operation in render_bi_plan(om, om_host, None if args.dry_run else om_passwords):
            if args.dry_run:
                print(f"would run: {sql}")
            else:
                runner.execute(sql, operation.replace("BI user", "OpenMetadata user"))
    except sr.StarRocksError as error:
        print(f"ERROR: StarRocks user reconcile failed: {error}", file=sys.stderr)
        return 1
    for name in plan.conflicts:
        print(f"WARNING: StarRocks user {name} exists with an unmanaged login method; left unchanged.")
    for name in agents.conflicts:
        print(f"WARNING: StarRocks user {name}@{agent_host} exists without an OAuth2 login; no agent login for {name}.")
    for name in bi.conflicts:
        print(f"WARNING: StarRocks user {name}@{bi_host} exists without a native password login; left unchanged.")
    rotated = {user.product for user in bi.rotate}
    for product in sorted(set(args.rotate_bi) - rotated):
        print(f"WARNING: no BI password of {product} was rotated (user or password file missing).")
    suffix = " (dry run; nothing changed)" if args.dry_run else ""
    print(
        f"StarRocks users reconciled{suffix}: {len(desired)} desired; created {[n for n, _ in plan.create]}; switched login {plan.switch}; "
        f"{len(plan.grant)} grant(s), {len(plan.revoke)} revoke(s); dropped {plan.drop}. "
        f"Agent logins ({agent_host}): created {[n for n, _ in agents.create]}; "
        f"{len(agents.grant)} grant(s), {len(agents.revoke)} revoke(s); dropped {agents.drop}. "
        f"BI users ({bi_host}): created {[u.name for u in bi.create]}; rotated {[u.name for u in bi.rotate]}; "
        f"{len(bi.grant)} grant(s), {len(bi.revoke)} revoke(s); dropped {bi.drop}; not created {bi.waiting}. "
        f"OpenMetadata users ({om_host}): created {[u.name for u in om.create]}; {len(om.grant)} grant(s), {len(om.revoke)} revoke(s)"
        f"{'; not created ' + str(om.waiting) if args.create_openmetadata and om.waiting else ''}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
