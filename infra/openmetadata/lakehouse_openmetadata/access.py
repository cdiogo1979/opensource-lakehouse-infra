"""Access sync (C4; BR-3 to BR-5): Keycloak groups and product files -> OpenMetadata.

Runs as ``lakehouse-sync-bot`` (admin flag, trial T-3): it creates users, domains, teams, value
roles and tags, sets admin flags, narrows OpenMetadata's default rules and assigns assets. Every
entity it creates carries ``MANAGED`` at the start of its description; nothing without it is
ever changed or removed (BR-3.5). Users are never deleted.
"""

from __future__ import annotations

import json
import logging
import urllib.parse
import urllib.request

from . import access_model as model
from .om_client import OpenMetadata, quote_fqn

LOGGER = logging.getLogger("lakehouse_openmetadata.access")
REALM = "lakehouse"
PROTECTED_USERS = frozenset({"admin", "ingestion-bot", "lakehouse-sync-bot"})


# Keycloak --------------------------------------------------------------------------------
class Keycloak:
    """Reads groups and their enabled members with the ``openmetadata-sync`` service account."""

    def __init__(self, base_url: str, client_id: str, secret: str, timeout: float = 30.0) -> None:
        self.base = base_url.rstrip("/")
        self.timeout = timeout
        form = urllib.parse.urlencode({"grant_type": "client_credentials", "client_id": client_id, "client_secret": secret}).encode()
        request = urllib.request.Request(f"{self.base}/realms/{REALM}/protocol/openid-connect/token", form,
                                         {"Content-Type": "application/x-www-form-urlencoded"}, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                self._token = json.load(response)["access_token"]
        except Exception:
            raise RuntimeError("Keycloak service-account login failed (openmetadata-sync)") from None

    def __repr__(self) -> str:
        return f"Keycloak({self.base!r}, <token>)"

    def _get(self, path: str, **query) -> object:
        url = f"{self.base}/admin/realms/{REALM}{path}" + ("?" + urllib.parse.urlencode(query) if query else "")
        request = urllib.request.Request(url, headers={"Authorization": f"Bearer {self._token}"})
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                return json.load(response)
        except Exception:
            raise RuntimeError(f"Keycloak read failed: {path.split('?')[0]}") from None

    def members(self, group_names: set[str]) -> dict[str, list[model.Person]]:
        """Enabled members of each named top-level group; a missing group has no members."""
        found: dict[str, list[model.Person]] = {name: [] for name in group_names}
        groups = self._get("/groups", briefRepresentation="true", max="1000")
        for group in groups:  # type: ignore[union-attr]
            name = group.get("name")
            if name not in group_names:
                continue
            first = 0
            while True:
                page = self._get(f"/groups/{group['id']}/members", first=str(first), max="200", briefRepresentation="false")
                for user in page:  # type: ignore[union-attr]
                    if user.get("enabled") and not user.get("username", "").startswith("service-account-"):
                        display = " ".join(filter(None, (user.get("firstName"), user.get("lastName")))) or user["username"]
                        found[name].append(model.Person(user["username"], user.get("email"), display))
                if len(page) < 200:  # type: ignore[arg-type]
                    break
                first += 200
        return found


# OpenMetadata state ---------------------------------------------------------------------------
def _managed(entity: dict) -> bool:
    return (entity.get("description") or "").startswith(model.MANAGED)


def current_access(om: OpenMetadata) -> tuple[model.AccessModel, dict[str, dict], dict[str, dict]]:
    """The platform-managed part of OpenMetadata: (model, users by name, managed teams by name)."""
    users = {u["name"]: u for u in om.list_all("/v1/users", fields="teams", isBot="false")}
    teams = {t["name"]: t for t in om.list_all("/v1/teams", fields="users,parents,defaultRoles") if _managed(t)}
    domains = {d["name"] for d in om.list_all("/v1/domains") if _managed(d)}
    role_teams = {name: t for name, t in teams.items() if t.get("teamType") == "Group"}
    current = model.AccessModel(
        domains=frozenset(domains),
        teams={name: frozenset(u["name"] for u in t.get("users") or []) for name, t in role_teams.items()},
        parents={name: ((t.get("parents") or [{}])[0].get("name", "")) for name, t in role_teams.items()},
        owner_teams={},
        value_grants=(),
        admins=frozenset(name for name, u in users.items() if u.get("isAdmin") and name not in PROTECTED_USERS),
        users={name: model.Person(name, u.get("email"), u.get("displayName", "")) for name, u in users.items()},
    )
    return current, users, teams


# Apply ------------------------------------------------------------------------------------------
class AccessSync:
    def __init__(self, om: OpenMetadata, products, members: dict[str, list[model.Person]]) -> None:
        self.om = om
        self.products = sorted(products, key=lambda p: p.name)
        self.desired = model.desired_access(self.products, members)
        self.report: dict[str, object] = {}

    def run(self) -> dict[str, object]:
        self.ensure_classifications()
        self.narrow_default_rules()
        current, users, teams = current_access(self.om)
        changes = model.plan_access(self.desired, current)
        self.apply(changes, users, teams)
        team_ids = self.ensure_teams_and_roles()
        self.report["assets"] = self.assign_assets(team_ids)
        self.report["changes"] = len(changes)
        self.report["skipped_people"] = list(self.desired.skipped)
        return self.report

    # Tags -----------------------------------------------------------------------------------
    def ensure_classifications(self) -> None:
        tags = {model.ENVIRONMENT_CLASSIFICATION: list(model.ENVIRONMENTS),
                model.PRODUCT_CLASSIFICATION: [p.name for p in self.products],
                model.KIND_CLASSIFICATION: ["MaterializedView"]}
        for classification, names in tags.items():
            self.om.put("/v1/classifications", {"name": classification, "mutuallyExclusive": classification != model.KIND_CLASSIFICATION,
                                                "description": f"{model.MANAGED}: {classification}."})
            existing = {t["name"]: t for t in self.om.list_all("/v1/tags", parent=classification)}
            for name in names:
                if name not in existing:
                    self.om.put("/v1/tags", {"classification": classification, "name": name, "description": f"{model.MANAGED}: {name}."})
            for name, tag in existing.items():
                if name not in names and classification == model.PRODUCT_CLASSIFICATION and _managed(tag):
                    self.om.delete(f"/v1/tags/{tag['id']}", hardDelete="true")

    def narrow_default_rules(self) -> None:
        """OpenMetadata's default rules, narrowed so nobody sees values or edits by default (BR-4)."""
        for (policy_name, rule_name), operations in model.DEFAULT_RULES.items():
            policy = self.om.get(f"/v1/policies/name/{policy_name}")
            rules = policy["rules"]  # type: ignore[index]
            index = next((i for i, r in enumerate(rules) if r["name"] == rule_name), None)
            if index is None:
                raise RuntimeError(f"OpenMetadata rule {rule_name} is missing")
            if sorted(rules[index]["operations"]) != sorted(operations):
                self.om.patch(f"/v1/policies/{policy['id']}", [{"op": "replace", "path": f"/rules/{index}/operations", "value": list(operations)}])  # type: ignore[index]

    # Users, domains, teams, admins ---------------------------------------------------------------
    def apply(self, changes: list[model.Change], users: dict[str, dict], teams: dict[str, dict]) -> None:
        for change in changes:
            if change.kind == "user" and change.action == "create":
                person = self.desired.users[change.name]
                users[change.name] = self.om.put("/v1/users", {"name": person.username, "email": person.email,
                                                               "displayName": person.display_name or person.username})  # type: ignore[assignment]
            elif change.kind == "domain" and change.action == "create":
                self.om.put("/v1/domains", {"name": change.name, "domainType": "Source-aligned",
                                            "description": f"{model.MANAGED}: data product {change.name}."})
            elif change.kind == "admin":
                user = users.get(change.name)
                if user is not None:
                    self.om.patch(f"/v1/users/{user['id']}", [{"op": "replace", "path": "/isAdmin", "value": change.action == "add"}])
            elif change.kind == "team" and change.action == "delete":
                team = teams.get(change.name)
                if team is not None:
                    self.om.delete(f"/v1/teams/{team['id']}", hardDelete="true", recursive="true")
            elif change.kind == "domain" and change.action == "delete":
                domain = self.om.get_or_none(f"/v1/domains/name/{quote_fqn(change.name)}")
                if domain is not None and _managed(domain):
                    self.om.delete(f"/v1/domains/{domain['id']}", hardDelete="true", recursive="true")
        # Product teams (Department) left over once their role teams are gone.
        for name, team in teams.items():
            if team.get("teamType") == "Department" and name not in self.desired.domains:
                self.om.delete(f"/v1/teams/{team['id']}", hardDelete="true", recursive="true")
        # Value and editor policies and roles of products or environments no longer described.
        wanted = {g.name for g in self.desired.value_grants} | {model.editor_role(p) for p in self.desired.domains}
        for kind in ("roles", "policies"):
            for item in self.om.list_all(f"/v1/{kind}"):
                if _managed(item) and ("-values-" in item["name"] or item["name"].endswith("-editor")) and item["name"] not in wanted:
                    self.om.delete(f"/v1/{kind}/{item['id']}", hardDelete="true")
        self.report["users_created"] = sum(1 for c in changes if c.kind == "user")

    def ensure_teams_and_roles(self) -> dict[str, str]:
        """Product and role teams with their members and value roles; returns team ids by name."""
        users = {u["name"]: u["id"] for u in self.om.list_all("/v1/users", isBot="false")}
        role_ids: dict[str, list[str]] = {}
        for grant in self.desired.value_grants:
            policy = self.om.put("/v1/policies", {
                "name": grant.name, "description": f"{model.MANAGED}: data values of {grant.product} in {grant.environment}.",
                "rules": [{"name": "values", "effect": "allow", "operations": list(model.VALUE_OPERATIONS),
                           "resources": ["table"], "condition": model.value_condition(grant)}]})
            role = self.om.put("/v1/roles", {"name": grant.name, "description": f"{model.MANAGED}: data values of {grant.product} in {grant.environment}.",
                                             "policies": [policy["fullyQualifiedName"]]})  # type: ignore[index]
            for team in grant.teams:
                role_ids.setdefault(team, []).append(role["id"])  # type: ignore[index]
        for product in sorted(self.desired.domains):
            name = model.editor_role(product)
            policy = self.om.put("/v1/policies", {
                "name": name, "description": f"{model.MANAGED}: edit the assets of {product}.",
                "rules": [{"name": "edit", "effect": "allow", "operations": list(model.OWNER_EDIT_OPERATIONS),
                           "resources": list(model.EDIT_RESOURCES), "condition": model.editor_condition(product)}]})
            role = self.om.put("/v1/roles", {"name": name, "description": f"{model.MANAGED}: edit the assets of {product}.",
                                             "policies": [policy["fullyQualifiedName"]]})  # type: ignore[index]
            for team in model.editor_teams(product):
                role_ids.setdefault(team, []).append(role["id"])  # type: ignore[index]
        ids: dict[str, str] = {}
        for product in sorted(self.desired.domains):
            parent = self.om.put("/v1/teams", {"name": product, "teamType": "Department", "domains": [product],
                                               "description": f"{model.MANAGED}: data product {product}."})
            ids[product] = parent["id"]  # type: ignore[index]
        for team, members in sorted(self.desired.teams.items()):
            parent_name = self.desired.parents[team]
            body = {"name": team, "teamType": "Group", "parents": [ids[parent_name]], "domains": [parent_name],
                    "users": sorted(users[m] for m in members if m in users),
                    "defaultRoles": sorted(role_ids.get(team, [])),
                    "description": f"{model.MANAGED}: {team.removeprefix(parent_name + '-')} role of {parent_name}."}
            created = self.om.put("/v1/teams", body)
            ids[team] = created["id"]  # type: ignore[index]
            current = self.om.get(f"/v1/teams/{created['id']}", fields="users,defaultRoles")  # type: ignore[index]
            ops = []
            if sorted(u["id"] for u in current.get("users") or []) != body["users"]:  # type: ignore[union-attr]
                ops.append({"op": "add", "path": "/users", "value": [{"id": i, "type": "user"} for i in body["users"]]})
            if sorted(r["id"] for r in current.get("defaultRoles") or []) != body["defaultRoles"]:  # type: ignore[union-attr]
                ops.append({"op": "add", "path": "/defaultRoles", "value": [{"id": i, "type": "role"} for i in body["defaultRoles"]]})
            self.om.patch(f"/v1/teams/{created['id']}", ops)  # type: ignore[index]
        return ids

    # Assets ---------------------------------------------------------------------------------------
    def assign_assets(self, team_ids: dict[str, str]) -> dict[str, int]:
        domain_ids = {p: self.om.get(f"/v1/domains/name/{quote_fqn(p)}")["id"] for p in self.desired.domains}  # type: ignore[index]
        platform_teams = frozenset(team_ids.values())
        counts = {"assigned": 0, "unchanged": 0, "unassigned": 0}

        def owners(product: str) -> dict[str, str]:
            return {name: team_ids[name] for name in self.desired.owner_teams[product]}

        def handle(kind: str, entity: dict, target: model.AssetTarget | None) -> None:
            if target is None or target.product not in domain_ids:
                counts["unassigned"] += 1
                return
            ops = model.asset_patch(entity, target, domain_ids[target.product], owners(target.product), platform_teams)
            if ops:
                self.om.patch(f"/v1/{kind}/{entity['id']}", ops)
                counts["assigned"] += 1
            else:
                counts["unchanged"] += 1

        fields = "owners,tags,domains"
        for environment in model.ENVIRONMENTS:
            for table in self.om.list_all("/v1/tables", service=f"starrocks_{environment}", fields=fields):
                parts = table["fullyQualifiedName"].split(".")
                target = model.table_target(self.products, environment, parts[1], parts[2]) if len(parts) >= 4 else None
                handle("tables", table, target)
        for dashboard in self.om.list_all("/v1/dashboards", service="metabase", fields=fields + ",charts"):
            project = dashboard.get("project")
            target = model.AssetTarget(project) if project in domain_ids else None
            handle("dashboards", dashboard, target)
            for chart in dashboard.get("charts") or []:
                if target is not None:
                    full = self.om.get(f"/v1/charts/{chart['id']}", fields=fields)
                    handle("charts", full, target)  # type: ignore[arg-type]
        for pipeline in self.om.list_all("/v1/pipelines", service="airflow", fields=fields):
            handle("pipelines", pipeline, model.pipeline_target(self.products, pipeline["name"]))
        return counts
