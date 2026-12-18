"""Access model, pure part (BR-3, BR-4): product files and Keycloak groups -> OpenMetadata.

Per product: access groups ``<product>-owner``, ``-developer`` and ``-analyst`` (Group teams
under Organization, no domain: which team works on which product stays outside the platform),
and a data product in the domain the product file names (intent 20261218-openmetadata-data-
products). Writers are service identities and get no team. Owners and developers edit their product's assets; a role team sees data
values (sample rows and profiles) of an environment only when the product file gives that
role access there (tables and views by ``access``, MVs by ``materialized_views``). Nothing
else widens it (PBT-03).

Nothing here does I/O; ``access.py`` reads Keycloak and OpenMetadata and applies the plan.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

ENVIRONMENTS = ("prod", "uat")
PERSON_ROLES = ("owner", "developer", "analyst")
EDIT_ROLES = ("owner", "developer")
# OpenMetadata 2.1's entity rule "Multiple Users or Single Team Ownership" allows one owning team,
# so the owner team owns the assets and the other edit roles edit through ``<product>-editor``.
OWNER_ROLE = "owner"
EDITOR_ROLES = tuple(r for r in EDIT_ROLES if r != OWNER_ROLE)
EDIT_RESOURCES = ("table", "databaseSchema", "dashboard", "chart", "pipeline")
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
# Everyone reads all metadata (role READ_ALL, a default role of Organization): ViewAll on every
# resource except those that hold data values (any resource with a VALUE_OPERATIONS operation,
# such as table) and the ones below: values in other shapes, people's conversations, and admin
# entities that may carry connection details. New resource types are readable by default.
READ_ALL = "lakehouse-read-all"
READ_ALL_EXCLUDED = frozenset({
    "all", "entityProfile", "testCaseResult", "testCaseDimensionResult", "query", "queryCostRecord",
    "auditLog", "auditReport", "conversation", "contextMemory", "agentExecution", "mcpExecution",
    "bot", "user", "role", "policy", "app", "appMarketPlaceDefinition", "ingestionPipeline",
    "eventsubscription", "testConnectionDefinition", "webAnalyticEvent", "entityReportData",
    "notificationTemplate", "workflow", "workflowDefinition", "workflowInstance", "workflowInstanceState",
})


# Tables: everyone gets ViewAll (the UI asks for fields such as ``certification`` that 2.1.1 maps
# to ViewAll), and a deny rule keeps sample rows and profiles to the value roles: deny unless the
# table matches a value role's condition and the user holds that role. Bots are not denied (the
# profiler and sampler). The same users see the same values as with the value roles alone.
TABLE_READ = "lakehouse-table-read"


def table_read_rules(grants) -> list[dict]:
    """The policy of TABLE_READ for the value grants (BR-4.4)."""
    allowed = " || ".join(f"({value_condition(g)} && hasAnyRole('{g.name}'))" for g in sorted(grants, key=lambda g: g.name))
    condition = "!isBotUser()" + (f" && !({allowed})" if allowed else "")
    return [{"name": "tables", "effect": "allow", "operations": ["ViewAll"], "resources": ["table"]},
            {"name": "values", "effect": "deny", "operations": list(VALUE_OPERATIONS), "resources": ["table"], "condition": condition}]


def read_all_resources(resources: list[dict]) -> list[str]:
    """Resource types everyone may ViewAll, from OpenMetadata's ``/v1/policies/resources`` list."""
    return sorted(r["name"] for r in resources
                  if r["name"] not in READ_ALL_EXCLUDED and not r["name"].endswith("Service")
                  and not set(VALUE_OPERATIONS) & set(r.get("operations") or []))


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
    """Role ``<product>-values-<env>[-tables|-mvs]``: data values of one product's assets in one environment.

    One role per kind of grant: tables and MVs, tables only, or MVs only. They used to share
    ``<product>-values-<env>``, so the last policy written won for every team holding the role
    (found 2026-12-18: audit prod analysts and developers both held the MV-only policy).
    """

    product: str
    environment: str
    tables: bool  # tables and views (``access``)
    mvs: bool     # materialized views (``materialized_views``)
    teams: frozenset[str]

    @property
    def name(self) -> str:
        kind = "" if self.tables and self.mvs else "-tables" if self.tables else "-mvs"
        return f"{self.product}-values-{self.environment}{kind}"


@dataclass(frozen=True)
class AccessModel:
    products: frozenset[str]
    teams: dict[str, frozenset[str]]          # role team (access group) -> usernames
    team_products: dict[str, str]             # role team -> its product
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
    team_products: dict[str, str] = {}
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
            team_products[name] = product.name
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
    return AccessModel(frozenset(p.name for p in products), teams, team_products, owners, merged, admins, users, tuple(sorted(skipped)))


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
    kind: str     # user, team, member, admin
    name: str
    detail: str = ""


def plan_access(desired: AccessModel, current: AccessModel) -> list[Change]:
    """Changes that make ``current`` (platform-managed entities only) equal to ``desired``.

    Order: users, teams, members, admins; then removals. Users are never deleted (BR-3.5).
    Domains and data products are planned by ``plan_catalog``. Value grants and owner teams are applied by ``access.py`` from
    ``desired`` directly (they are derived, not edited by people).
    """
    changes: list[Change] = []
    for name in sorted(set(desired.users) - set(current.users)):
        changes.append(Change("create", "user", name))
    for team in sorted(set(desired.teams) - set(current.teams)):
        changes.append(Change("create", "team", team, desired.team_products[team]))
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
    return changes


def apply_plan(current: AccessModel, changes: list[Change], desired: AccessModel) -> AccessModel:
    """The model after ``changes`` (pure; used to check that a plan converges)."""
    users = dict(current.users)
    teams = {name: set(members) for name, members in current.teams.items()}
    team_products = dict(current.team_products)
    admins = set(current.admins)
    for change in changes:
        if change.kind == "user" and change.action == "create":
            users[change.name] = desired.users[change.name]
        elif change.kind == "team" and change.action == "create":
            teams.setdefault(change.name, set())
            team_products[change.name] = change.detail
        elif change.kind == "team" and change.action == "delete":
            teams.pop(change.name, None)
            team_products.pop(change.name, None)
        elif change.kind == "member":
            (teams[change.name].add if change.action == "add" else teams[change.name].discard)(change.detail)
        elif change.kind == "admin":
            (admins.add if change.action == "add" else admins.discard)(change.name)
    return AccessModel(desired.products, {k: frozenset(v) for k, v in teams.items()}, team_products,
                       current.owner_teams, current.value_grants, frozenset(admins), users)


# Domains and data products (intent 20261218-openmetadata-data-products, BR-D2 to BR-D6) ----------
@dataclass(frozen=True)
class DomainSpec:
    """A managed domain: one per distinct domain slug of the product files (BR-D2)."""

    name: str                       # the slug
    display: str
    description: str
    owners: frozenset[str]          # usernames of the platform admins


def domain_description(products: list[str]) -> str:
    return f"{MANAGED}: domain of the data products {', '.join(sorted(products))}."


@dataclass(frozen=True)
class DataProductSpec:
    """A managed data product: one per product file (BR-D3)."""

    name: str
    domain: str
    description: str
    owner_team: str


@dataclass(frozen=True)
class Catalog:
    """Domains and data products, desired or as OpenMetadata holds them.

    For the current catalog, ``managed`` names the entities the platform made (BR-D6); the
    others are only read, so their names are known and never reused.
    """

    domains: dict[str, DomainSpec]
    data_products: dict[str, DataProductSpec]
    managed_domains: frozenset[str] = frozenset()
    managed_data_products: frozenset[str] = frozenset()


def data_product_description(product) -> str:
    return f"{MANAGED}: {product.description}"


def desired_catalog(products, admins: frozenset[str]) -> Catalog:
    """The domains and data products the product files describe; all of them managed."""
    grouped: dict[str, list] = {}
    for product in products:
        grouped.setdefault(product.domain.name, []).append(product)
    domains = {name: DomainSpec(name, items[0].domain.display, domain_description([p.name for p in items]), frozenset(admins))
               for name, items in grouped.items()}
    data_products = {p.name: DataProductSpec(p.name, p.domain.name, data_product_description(p), team_name(p.name, OWNER_ROLE))
                     for p in products}
    return Catalog(domains, data_products, frozenset(domains), frozenset(data_products))


@dataclass(frozen=True)
class CatalogChange:
    action: str   # writes: create, update, move, delete; notes: use, conflict, keep, display
    kind: str     # domain, data_product
    name: str
    detail: str = ""


CATALOG_WRITES = ("create", "update", "move", "delete")


def plan_catalog(desired: Catalog, current: Catalog) -> list[CatalogChange]:
    """Changes that make OpenMetadata's managed domains and data products match ``desired``.

    Order (BR-D5): domains (create, update; ``use`` a hand-made one), data products (create,
    move, update; ``conflict`` with a hand-made one), then deletes of data products, then of
    domains. A managed domain is deleted only when no data product will be left in it: in 2.1.1
    deleting a domain deletes its data products (trial T-3); one holding a hand-made data
    product is kept (``keep``). Nothing hand-made is ever created over, changed or deleted.
    A managed domain's display name is set at creation; 2.1.1 ignores later changes, so a new
    spelling of the same slug is a ``display`` note, not an update.
    """
    changes: list[CatalogChange] = []
    for name in sorted(desired.domains):
        want = desired.domains[name]
        if name not in current.domains:
            changes.append(CatalogChange("create", "domain", name))
        elif name not in current.managed_domains:
            changes.append(CatalogChange("use", "domain", name))
        else:
            have = current.domains[name]
            if (have.description, have.owners) != (want.description, want.owners):
                changes.append(CatalogChange("update", "domain", name))
            if have.display != want.display:
                # 2.1.1 ignores displayName changes on domains, by PUT and by PATCH (Build and Test).
                changes.append(CatalogChange("display", "domain", name, f"{have.display} -> {want.display}"))
    for name in sorted(desired.data_products):
        want = desired.data_products[name]
        have = current.data_products.get(name)
        if have is None:
            changes.append(CatalogChange("create", "data_product", name, want.domain))
        elif name not in current.managed_data_products:
            changes.append(CatalogChange("conflict", "data_product", name, have.domain))
        else:
            if have.domain != want.domain:
                changes.append(CatalogChange("move", "data_product", name, want.domain))
            if (have.description, have.owner_team) != (want.description, want.owner_team):
                changes.append(CatalogChange("update", "data_product", name))
    for name in sorted(current.managed_data_products - set(desired.data_products)):
        changes.append(CatalogChange("delete", "data_product", name))
    # Where every data product will be once the changes above are applied.
    after = {name: spec.domain for name, spec in current.data_products.items() if name not in current.managed_data_products}
    after.update({name: spec.domain for name, spec in desired.data_products.items() if name not in after})
    for name in sorted(current.managed_domains - set(desired.domains)):
        holders = sorted(dp for dp, domain in after.items() if domain == name)
        if holders:
            changes.append(CatalogChange("keep", "domain", name, ", ".join(holders)))
        else:
            changes.append(CatalogChange("delete", "domain", name))
    return changes


def apply_catalog(current: Catalog, changes: list[CatalogChange], desired: Catalog) -> Catalog:
    """The catalog after ``changes`` (pure; used to check that a plan converges)."""
    domains = dict(current.domains)
    data_products = dict(current.data_products)
    managed_domains = set(current.managed_domains)
    managed_data_products = set(current.managed_data_products)
    for change in changes:
        if change.kind == "domain":
            if change.action == "create":
                domains[change.name] = desired.domains[change.name]
                managed_domains.add(change.name)
            elif change.action == "update":
                domains[change.name] = replace(desired.domains[change.name], display=domains[change.name].display)
                managed_domains.add(change.name)
            elif change.action == "delete":
                if change.name in managed_domains:
                    domains.pop(change.name, None)
                    managed_domains.discard(change.name)
                    # 2.1.1 deletes the domain's data products with it (trial T-3).
                    for name in [n for n, spec in data_products.items() if spec.domain == change.name]:
                        data_products.pop(name)
                        managed_data_products.discard(name)
        elif change.kind == "data_product":
            if change.action in ("create", "update", "move"):
                if change.action == "create" or change.name in managed_data_products:
                    data_products[change.name] = desired.data_products[change.name] if change.action != "move" else \
                        DataProductSpec(change.name, change.detail, data_products[change.name].description, data_products[change.name].owner_team)
                    managed_data_products.add(change.name)
            elif change.action == "delete" and change.name in managed_data_products:
                data_products.pop(change.name, None)
                managed_data_products.discard(change.name)
    return Catalog(domains, data_products, frozenset(managed_domains), frozenset(managed_data_products))


def data_product_asset_changes(current: set[str], wanted: set[str]) -> tuple[list[str], list[str]]:
    """Asset ids to add to and to remove from a managed data product, so it holds ``wanted`` (BR-D3.4)."""
    return sorted(wanted - current), sorted(current - wanted)


# Domain glossaries (BR-D11) -----------------------------------------------------------------------
GLOSSARY_OWNER = "lakehouse-glossary-owner"
# Owners edit their glossary and manage its terms; they cannot delete the glossary (trial G-2).
# ``Create`` on the glossary: the UI shows "Add term" only with Create on the glossary itself, as
# it treats a type-level conditionalAllow on glossaryTerm as no (resourceLevelConditionalAllow
# "strict" in the 2.1.1 UI; found when an owner could not add a term).
GLOSSARY_OWNER_RULES = (
    {"name": "glossary", "effect": "allow", "operations": ["Create", "EditAll"], "resources": ["glossary"], "condition": "isOwner()"},
    {"name": "terms", "effect": "allow", "operations": ["Create", "EditAll", "Delete"], "resources": ["glossaryTerm"], "condition": "isOwner()"},
)


@dataclass(frozen=True)
class GlossarySpec:
    """A managed glossary: one per domain the product files use (BR-D11)."""

    name: str              # the domain slug
    display: str           # the domain's display text, set at creation
    description: str
    owners: frozenset[str]  # usernames: the owner access groups of the domain's products


def glossary_description(display: str) -> str:
    return f"{MANAGED}: glossary of the domain {display}."


def desired_glossaries(products, teams: dict[str, frozenset[str]]) -> dict[str, GlossarySpec]:
    """One glossary per domain, owned by the members of its products' owner groups (users: one owning team only)."""
    grouped: dict[str, list] = {}
    for product in products:
        grouped.setdefault(product.domain.name, []).append(product)
    return {name: GlossarySpec(name, items[0].domain.display, glossary_description(items[0].domain.display),
                               frozenset().union(*(teams.get(team_name(p.name, OWNER_ROLE), frozenset()) for p in items)))
            for name, items in grouped.items()}


def plan_glossaries(desired: dict[str, GlossarySpec], current: dict[str, GlossarySpec], managed: frozenset[str],
                    terms: dict[str, int]) -> list[CatalogChange]:
    """Create, update, or delete managed glossaries; never touch a hand-made one or lose terms (BR-D11, G-1)."""
    changes: list[CatalogChange] = []
    for name in sorted(desired):
        want, have = desired[name], current.get(name)
        if have is None:
            changes.append(CatalogChange("create", "glossary", name))
        elif name not in managed:
            changes.append(CatalogChange("conflict", "glossary", name))
        elif (have.description, have.owners) != (want.description, want.owners):
            changes.append(CatalogChange("update", "glossary", name))
    for name in sorted(managed - set(desired)):
        if terms.get(name, 0):
            changes.append(CatalogChange("keep", "glossary", name, f"{terms[name]} terms"))
        else:
            changes.append(CatalogChange("delete", "glossary", name))
    return changes
