"""Access model, pure part (BR-3, BR-4): product files and Keycloak groups -> OpenMetadata.

Per product: a domain and a team ``<product>`` (Department) with role teams
``<product>-owner``, ``-developer`` and ``-analyst`` (Groups). Writers are service identities
and get no team. Owners and developers edit their product's assets; a role team sees data
values (sample rows and profiles) of an environment only when the product file gives that
role access there (tables and views by ``access``, MVs by ``materialized_views``). Nothing
else widens it (PBT-03).

Nothing here does I/O; ``access.py`` reads Keycloak and OpenMetadata and applies the plan.
"""

from __future__ import annotations

from dataclasses import dataclass

ENVIRONMENTS = ("prod", "uat")
PERSON_ROLES = ("owner", "developer", "analyst")
EDIT_ROLES = ("owner", "developer")
# OpenMetadata 2.1's entity rule "Multiple Users or Single Team Ownership" allows one owning team,
# so the owner team owns the assets and the other edit roles edit through ``<product>-editor``.
OWNER_ROLE = "owner"
EDITOR_ROLES = tuple(r for r in EDIT_ROLES if r != OWNER_ROLE)
EDIT_RESOURCES = ("table", "dashboard", "chart", "pipeline")
PLATFORM_ADMIN_GROUP = "role-platform-admin"
ENVIRONMENT_CLASSIFICATION = "LakehouseEnvironment"
# Policy conditions see tags, not domains reliably (``hasDomain()`` lets assets without a domain
# through, trial T-7), so each asset also carries its product and, for MVs, its kind.
PRODUCT_CLASSIFICATION = "LakehouseProduct"
KIND_CLASSIFICATION = "LakehouseAssetKind"
MV_TAG = f"{KIND_CLASSIFICATION}.MaterializedView"
MANAGED_CLASSIFICATIONS = (ENVIRONMENT_CLASSIFICATION, PRODUCT_CLASSIFICATION, KIND_CLASSIFICATION)
VALUE_OPERATIONS = ("ViewSampleData", "ViewDataProfile")
# What everyone may do on any asset once the default rules are narrowed (trial T-7).
VIEW_OPERATIONS = ("ViewBasic", "ViewUsage", "ViewTests", "ViewQueries", "ViewCustomFields", "ViewProfilerGlobalConfiguration")
OWNER_EDIT_OPERATIONS = ("EditDescription", "EditTags", "EditOwners", "EditGlossaryTerms")
# (policy, rule) -> the operations the platform sets on OpenMetadata's default rules (BR-4.1 to BR-4.3).
DEFAULT_RULES = {
    ("OrganizationPolicy", "OrganizationPolicy-ViewAll-Rule"): VIEW_OPERATIONS,
    ("OrganizationPolicy", "OrganizationPolicy-Owner-Rule"): VIEW_OPERATIONS + OWNER_EDIT_OPERATIONS,
    ("DataConsumerPolicy", "DataConsumerPolicy-EditRule"): VIEW_OPERATIONS,
}
# Every entity the platform manages carries this at the start of its description, so the
# sync never removes something a person created (BR-3.5).
MANAGED = "Managed by the lakehouse platform"


@dataclass(frozen=True)
class Person:
    username: str
    email: str | None
    display_name: str = ""


@dataclass(frozen=True)
class ValueGrant:
    """Role ``<product>-values-<env>``: data values of one product's assets in one environment."""

    product: str
    environment: str
    tables: bool  # tables and views (``access``)
    mvs: bool     # materialized views (``materialized_views``)
    teams: frozenset[str]

    @property
    def name(self) -> str:
        return f"{self.product}-values-{self.environment}"


@dataclass(frozen=True)
class AccessModel:
    domains: frozenset[str]
    teams: dict[str, frozenset[str]]          # role team -> usernames
    parents: dict[str, str]                   # role team -> product team
    owner_teams: dict[str, frozenset[str]]    # product -> the team that owns its assets (one: OpenMetadata's rule)
    value_grants: tuple[ValueGrant, ...]
    admins: frozenset[str]
    users: dict[str, Person]                  # every person the model names, by username
    skipped: tuple[str, ...] = ()             # people without an email (BR-3.3)


def team_name(product: str, role: str) -> str:
    return f"{product}-{role}"


def _reads(level: str) -> bool:
    return level not in ("none", "")


def desired_access(products, members: dict[str, list[Person]]) -> AccessModel:
    """The model the product files and Keycloak groups describe (BR-3, BR-4.2, BR-4.3).

    ``members`` maps a Keycloak group name to its enabled members.
    """
    teams: dict[str, frozenset[str]] = {}
    parents: dict[str, str] = {}
    owners: dict[str, frozenset[str]] = {}
    grants: list[ValueGrant] = []
    users: dict[str, Person] = {}
    skipped: set[str] = set()

    def keep(person: Person) -> bool:
        if not person.email:
            skipped.add(person.username)
            return False
        users[person.username] = person
        return True

    for product in sorted(products, key=lambda p: p.name):
        for role in PERSON_ROLES:
            name = team_name(product.name, role)
            people = [p for p in members.get(product.groups[role], []) if keep(p)]
            teams[name] = frozenset(p.username for p in people)
            parents[name] = product.name
        owners[product.name] = frozenset({team_name(product.name, OWNER_ROLE)})
        for env in ENVIRONMENTS:
            table_teams = {team_name(product.name, r) for r in PERSON_ROLES if _reads(product.access[r][env])}
            mv_teams = {team_name(product.name, r) for r in PERSON_ROLES if _reads(product.materialized_views[r][env])}
            for tables, mvs, chosen in ((True, False, table_teams - mv_teams),
                                        (True, True, table_teams & mv_teams),
                                        (False, True, mv_teams - table_teams)):
                if chosen:
                    grants.append(ValueGrant(product.name, env, tables, mvs, frozenset(chosen)))
    admins = frozenset(p.username for p in members.get(PLATFORM_ADMIN_GROUP, []) if keep(p))
    merged = _merge(grants)
    return AccessModel(frozenset(p.name for p in products), teams, parents, owners, merged, admins, users, tuple(sorted(skipped)))


def _merge(grants: list[ValueGrant]) -> tuple[ValueGrant, ...]:
    """One grant per (product, environment, kind); sorted for a stable plan."""
    return tuple(sorted(grants, key=lambda g: (g.product, g.environment, not g.tables, not g.mvs)))


def value_teams(model: AccessModel, product: str, environment: str, *, mv: bool) -> frozenset[str]:
    """The role teams that see data values of one kind of asset (used by tests and status)."""
    found: set[str] = set()
    for grant in model.value_grants:
        if grant.product == product and grant.environment == environment and (grant.mvs if mv else grant.tables):
            found |= grant.teams
    return frozenset(found)


def environment_tag(environment: str) -> str:
    return f"{ENVIRONMENT_CLASSIFICATION}.{environment}"


def product_tag(product: str) -> str:
    return f"{PRODUCT_CLASSIFICATION}.{product}"


def editor_role(product: str) -> str:
    """Role ``<product>-editor``: edit the product's assets without owning them (developers)."""
    return f"{product}-editor"


def editor_condition(product: str) -> str:
    return f"matchAnyTag('{product_tag(product)}')"


def editor_teams(product: str) -> frozenset[str]:
    return frozenset(team_name(product, role) for role in EDITOR_ROLES)


def value_condition(grant: ValueGrant) -> str:
    """The policy condition of a value role (BR-4.3): exactly the grant's product, environment and kinds."""
    base = f"matchAllTags('{environment_tag(grant.environment)}', '{product_tag(grant.product)}'"
    if grant.tables and grant.mvs:
        return base + ")"
    if grant.mvs:
        return base + f", '{MV_TAG}')"
    return base + f") && !matchAnyTag('{MV_TAG}')"


@dataclass(frozen=True)
class AssetTarget:
    """Where an asset belongs (BR-5): product, environment (None for dashboards and pipelines), MV or not."""

    product: str
    environment: str | None = None
    mv: bool = False


def table_target(products, environment: str, database: str, schema: str) -> AssetTarget | None:
    """A StarRocks table's product (BR-5.1): ``<catalog>.<namespace>`` or ``default_catalog.<mv database>``."""
    for product in products:
        for env in product.environments:
            if env.key != environment:
                continue
            if (database, schema) == (env.catalog, env.namespace):
                return AssetTarget(product.name, environment, False)
            if (database, schema) == ("default_catalog", env.mv_database):
                return AssetTarget(product.name, environment, True)
    return None


def pipeline_target(products, dag_id: str) -> AssetTarget | None:
    """A DAG's product (BR-5.3): ``<product>-main-*`` or ``<product>-uat-*``."""
    for product in products:
        if dag_id.startswith((f"{product.name}-main-", f"{product.name}-uat-")):
            return AssetTarget(product.name)
    return None


def desired_tags(target: AssetTarget) -> frozenset[str]:
    tags = {product_tag(target.product)}
    if target.environment:
        tags.add(environment_tag(target.environment))
    if target.mv:
        tags.add(MV_TAG)
    return frozenset(tags)


def asset_patch(current: dict, target: AssetTarget, domain_id: str, owner_ids: dict[str, str],
                platform_team_ids: frozenset[str]) -> list[dict]:
    """JSON patch operations that give an asset its domain, owners and platform tags (BR-5).

    ``current`` holds the asset's ``domains``, ``owners`` and ``tags`` as OpenMetadata returns
    them; ``owner_ids`` maps the owning team names to their ids. Owners set by people are kept:
    the platform sets owners only when there are none or all are platform teams (BR-5.4). Tags of
    other classifications are kept; platform tags are made exactly the desired ones.
    """
    ops: list[dict] = []
    domains = [d.get("id") for d in current.get("domains") or []]
    if domains != [domain_id]:
        ops.append({"op": "add", "path": "/domains", "value": [{"id": domain_id, "type": "domain"}]})
    owners = current.get("owners") or []
    want = sorted(owner_ids.values())
    if all(o.get("type") == "team" and o.get("id") in platform_team_ids for o in owners) and sorted(o.get("id") for o in owners) != want:
        ops.append({"op": "add", "path": "/owners", "value": [{"id": i, "type": "team"} for i in want]})
    tags = current.get("tags") or []
    kept = [t for t in tags if t.get("tagFQN", "").split(".")[0] not in MANAGED_CLASSIFICATIONS]
    have = {t.get("tagFQN") for t in tags if t.get("tagFQN", "").split(".")[0] in MANAGED_CLASSIFICATIONS}
    wanted = desired_tags(target)
    if have != wanted:
        new = [{k: t[k] for k in ("tagFQN", "source", "labelType", "state") if k in t} for t in kept]
        new += [{"tagFQN": fqn, "source": "Classification", "labelType": "Manual", "state": "Confirmed"} for fqn in sorted(wanted)]
        ops.append({"op": "add", "path": "/tags", "value": new})
    return ops


@dataclass(frozen=True)
class Change:
    action: str   # create, add, remove, delete
    kind: str     # user, domain, team, member, admin
    name: str
    detail: str = ""


def plan_access(desired: AccessModel, current: AccessModel) -> list[Change]:
    """Changes that make ``current`` (platform-managed entities only) equal to ``desired``.

    Order: users, domains, teams, members, admins; then removals in reverse. Users are never
    deleted (BR-3.5). Value grants and owner teams are applied by ``access.py`` from
    ``desired`` directly (they are derived, not edited by people).
    """
    changes: list[Change] = []
    for name in sorted(set(desired.users) - set(current.users)):
        changes.append(Change("create", "user", name))
    for name in sorted(desired.domains - current.domains):
        changes.append(Change("create", "domain", name))
    for team in sorted(set(desired.teams) - set(current.teams)):
        changes.append(Change("create", "team", team, desired.parents[team]))
    for team in sorted(desired.teams):
        have = current.teams.get(team, frozenset())
        for user in sorted(desired.teams[team] - have):
            changes.append(Change("add", "member", team, user))
        for user in sorted(have - desired.teams[team]):
            changes.append(Change("remove", "member", team, user))
    for user in sorted(desired.admins - current.admins):
        changes.append(Change("add", "admin", user))
    for user in sorted(current.admins - desired.admins):
        changes.append(Change("remove", "admin", user))
    for team in sorted(set(current.teams) - set(desired.teams)):
        changes.append(Change("delete", "team", team))
    for name in sorted(current.domains - desired.domains):
        changes.append(Change("delete", "domain", name))
    return changes


def apply_plan(current: AccessModel, changes: list[Change], desired: AccessModel) -> AccessModel:
    """The model after ``changes`` (pure; used to check that a plan converges)."""
    users = dict(current.users)
    domains = set(current.domains)
    teams = {name: set(members) for name, members in current.teams.items()}
    parents = dict(current.parents)
    admins = set(current.admins)
    for change in changes:
        if change.kind == "user" and change.action == "create":
            users[change.name] = desired.users[change.name]
        elif change.kind == "domain":
            (domains.add if change.action == "create" else domains.discard)(change.name)
        elif change.kind == "team" and change.action == "create":
            teams.setdefault(change.name, set())
            parents[change.name] = change.detail
        elif change.kind == "team" and change.action == "delete":
            teams.pop(change.name, None)
            parents.pop(change.name, None)
        elif change.kind == "member":
            (teams[change.name].add if change.action == "add" else teams[change.name].discard)(change.detail)
        elif change.kind == "admin":
            (admins.add if change.action == "add" else admins.discard)(change.name)
    return AccessModel(frozenset(domains), {k: frozenset(v) for k, v in teams.items()}, parents,
                       current.owner_teams, current.value_grants, frozenset(admins), users)
