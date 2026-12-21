"""Access sync (C4; BR-3 to BR-5): Keycloak groups and product files -> OpenMetadata.

Runs as ``lakehouse-sync-bot`` (admin flag, trial T-3): it creates users, access-group teams,
value roles and tags, domains and data products, sets admin flags, narrows OpenMetadata's
default rules and assigns assets. The product scripts run the same sync from the host
(``scripts/operations/openmetadata-product-sync.py``). Every
entity it creates carries ``MANAGED`` at the start of its description; nothing without it is
ever changed or removed (BR-3.5). Users are never deleted.
"""

from __future__ import annotations

import json
import logging
import urllib.parse
import urllib.request
from dataclasses import replace

from . import access_model as model
from . import glossary_setup_model as gsm
from .glossary_setup import GlossarySetup
from .om_client import OpenMetadata, OpenMetadataError, quote_fqn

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
ORGANIZATION = "Organization"
ASSET_TYPES = {"tables": "table", "databaseSchemas": "databaseSchema", "dashboards": "dashboard", "charts": "chart", "pipelines": "pipeline"}
ASSET_BATCH = 100


def _managed(entity: dict) -> bool:
    return (entity.get("description") or "").startswith(model.MANAGED)


def current_access(om: OpenMetadata) -> tuple[model.AccessModel, dict[str, dict], dict[str, dict]]:
    """The platform-managed part of OpenMetadata: (model, users by name, managed teams by name)."""
    users = {u["name"]: u for u in om.list_all("/v1/users", fields="teams", isBot="false")}
    teams = {t["name"]: t for t in om.list_all("/v1/teams", fields="users,parents,defaultRoles,domains") if _managed(t)}
    role_teams = {name: t for name, t in teams.items() if t.get("teamType") == "Group"}
    current = model.AccessModel(
        products=frozenset(),
        teams={name: frozenset(u["name"] for u in t.get("users") or []) for name, t in role_teams.items()},
        team_products={name: name.rsplit("-", 1)[0] for name in role_teams},
        owner_teams={},
        value_grants=(),
        admins=frozenset(name for name, u in users.items() if u.get("isAdmin") and name not in PROTECTED_USERS),
        users={name: model.Person(name, u.get("email"), u.get("displayName", "")) for name, u in users.items()},
    )
    return current, users, teams


def current_catalog(om: OpenMetadata) -> tuple[model.Catalog, dict[str, dict], dict[str, dict]]:
    """Every domain and data product (hand-made ones too, so their names are known), by name."""
    domains = {d["name"]: d for d in om.list_all("/v1/domains", fields="owners")}
    data_products = {d["name"]: d for d in om.list_all("/v1/dataProducts", fields="domains,owners")}
    catalog = model.Catalog(
        domains={name: model.DomainSpec(name, d.get("displayName") or name, d.get("description") or "",
                                        frozenset(o["name"] for o in d.get("owners") or [] if o.get("type") == "user"))
                 for name, d in domains.items()},
        data_products={name: model.DataProductSpec(name, ((d.get("domains") or [{}])[0]).get("name", ""), d.get("description") or "",
                                                   next((o["name"] for o in d.get("owners") or [] if o.get("type") == "team"), ""))
                       for name, d in data_products.items()},
        managed_domains=frozenset(name for name, d in domains.items() if _managed(d)),
        managed_data_products=frozenset(name for name, d in data_products.items() if _managed(d)),
    )
    return catalog, domains, data_products


# Apply ------------------------------------------------------------------------------------------
class AccessSync:
    def __init__(self, om: OpenMetadata, products, members: dict[str, list[model.Person]], *, dry_run: bool = False) -> None:
        self.om = om
        self.products = sorted(products, key=lambda p: p.name)
        self.by_name = {p.name: p for p in self.products}
        self.desired = model.desired_access(self.products, members)
        self.catalog = model.desired_catalog(self.products, self.desired.admins)
        self.dry_run = dry_run
        self.report: dict[str, object] = {}

    def run(self) -> dict[str, object]:
        if self.dry_run:
            return self.plan()
        self.ensure_classifications()
        self.apply_glossary_setup()
        self.narrow_default_rules()
        self.ensure_read_all()
        self.ensure_glossary_owner_role()
        current, users, teams = current_access(self.om)
        changes = model.plan_access(self.desired, current)
        self.apply(changes, users, teams)
        team_ids = self.ensure_teams_and_roles()
        self.ensure_table_read()  # after the value roles it names
        catalog_changes = self.apply_catalog(team_ids)
        self.report["assets"] = self.assign_assets(team_ids)
        self.delete_catalog(catalog_changes)
        self.apply_glossaries()
        self.report["changes"] = len(changes)
        self.report["skipped_people"] = list(self.desired.skipped)
        return self.report

    def plan(self) -> dict[str, object]:
        """What a run would change (``--dry-run`` of the product scripts); writes nothing."""
        current, _, teams = current_access(self.om)
        changes = model.plan_access(self.desired, current)
        catalog, _, _ = current_catalog(self.om)
        catalog_changes = model.plan_catalog(self.catalog, catalog)
        glossary_changes = self.plan_glossaries()
        setup_changes = GlossarySetup(self.om, self.by_name).plan()
        organization_roles = {r["name"] for r in self.om.get(f"/v1/teams/name/{ORGANIZATION}", fields="defaultRoles").get("defaultRoles") or []}  # type: ignore[union-attr]
        def line(c: model.CatalogChange) -> str:
            return f"{c.action} {c.kind.replace('_', ' ')} {c.name}" + (f" ({c.detail})" if c.detail else "")
        return {
            "access_changes": [f"{c.action} {c.kind} {c.name}" + (f" {c.detail}" if c.detail else "") for c in changes],
            "catalog_changes": [line(c) for c in catalog_changes if c.action in model.CATALOG_WRITES],
            "catalog_notes": [line(c) for c in catalog_changes if c.action not in model.CATALOG_WRITES],
            "department_teams_to_remove": sorted(n for n, t in teams.items() if t.get("teamType") == "Department"),
            "glossary_changes": [line(c) for c in glossary_changes if c.action in model.CATALOG_WRITES],
            "glossary_notes": [line(c) for c in glossary_changes if c.action not in model.CATALOG_WRITES],
            "glossary_setup_changes": [gsm.change_line(c) for c in setup_changes if c.action in gsm.SETUP_WRITES],
            "glossary_setup_notes": [gsm.change_line(c) for c in setup_changes if c.action not in gsm.SETUP_WRITES],
            "read_all_missing": model.READ_ALL not in organization_roles,
            "glossary_role_missing": model.GLOSSARY_OWNER not in organization_roles,
            "table_read_missing": model.TABLE_READ not in organization_roles,
        }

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

    def apply_glossary_setup(self) -> None:
        """Relation types, term properties and the column status and layer tags the glossary rules need (FR-14)."""
        changes = GlossarySetup(self.om, self.by_name).apply()
        self.report["glossary_setup_changes"] = sum(1 for c in changes if c.action in gsm.SETUP_WRITES)
        notes = [gsm.change_line(c) for c in changes if c.action not in gsm.SETUP_WRITES]
        self.report["catalog_notes"] = [*self.report.get("catalog_notes", []), *notes]  # type: ignore[misc]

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

    def ensure_read_all(self) -> None:
        """Everyone reads all metadata, not data values: role READ_ALL on Organization (BR-4.3)."""
        resources = model.read_all_resources(self.om.get("/v1/policies/resources")["data"])  # type: ignore[index]
        self._organization_role(model.READ_ALL, f"{model.MANAGED}: everyone reads all metadata; data values stay with the value roles.",
                                [{"name": "read-all", "effect": "allow", "operations": ["ViewAll"], "resources": resources}])

    def ensure_table_read(self) -> None:
        """Everyone reads tables fully; sample rows and profiles stay with the value roles (BR-4.4)."""
        self._organization_role(model.TABLE_READ, f"{model.MANAGED}: everyone reads tables; data values only with the value roles.",
                                model.table_read_rules(self.desired.value_grants))

    def ensure_glossary_owner_role(self) -> None:
        """Glossary owners edit it and manage its terms: role GLOSSARY_OWNER on Organization (BR-D11.3)."""
        self._organization_role(model.GLOSSARY_OWNER, f"{model.MANAGED}: owners of a glossary edit it and manage its terms.",
                                [dict(rule) for rule in model.GLOSSARY_OWNER_RULES])

    def _organization_role(self, name: str, description: str, rules: list[dict]) -> None:
        """A managed policy and role, a default role of Organization (its other default roles are kept)."""
        def shape(items) -> list:
            return [(r.get("name"), r.get("effect"), sorted(r.get("operations") or []), sorted(r.get("resources") or []), r.get("condition"))
                    for r in items]
        policy = self.om.put("/v1/policies", {"name": name, "description": description, "rules": rules})
        if shape(policy.get("rules") or []) != shape(rules):  # type: ignore[union-attr]
            self.om.patch(f"/v1/policies/{policy['id']}", [{"op": "replace", "path": "/rules", "value": rules}])  # type: ignore[index]
        role = self.om.put("/v1/roles", {"name": name, "description": description, "policies": [policy["fullyQualifiedName"]]})  # type: ignore[index]
        organization = self.om.get(f"/v1/teams/name/{ORGANIZATION}", fields="defaultRoles")
        have = [{"id": r["id"], "type": "role"} for r in organization.get("defaultRoles") or []]  # type: ignore[union-attr]
        if role["id"] not in {r["id"] for r in have}:  # type: ignore[index]
            self.om.patch(f"/v1/teams/{organization['id']}", [{"op": "add", "path": "/defaultRoles", "value": [*have, {"id": role["id"], "type": "role"}]}])  # type: ignore[index]

    # Users, teams, admins ---------------------------------------------------------------------
    def apply(self, changes: list[model.Change], users: dict[str, dict], teams: dict[str, dict]) -> None:
        for change in changes:
            if change.kind == "user" and change.action == "create":
                person = self.desired.users[change.name]
                users[change.name] = self.om.put("/v1/users", {"name": person.username, "email": person.email,
                                                               "displayName": person.display_name or person.username})  # type: ignore[assignment]
            elif change.kind == "admin":
                user = users.get(change.name)
                if user is not None:
                    self.om.patch(f"/v1/users/{user['id']}", [{"op": "replace", "path": "/isAdmin", "value": change.action == "add"}])
            elif change.kind == "team" and change.action == "delete":
                team = teams.get(change.name)
                if team is not None:
                    self.om.delete(f"/v1/teams/{team['id']}", hardDelete="true")
        # Value and editor policies and roles of products or environments no longer described.
        wanted = {g.name for g in self.desired.value_grants} | {model.editor_role(p) for p in self.desired.products}
        for kind in ("roles", "policies"):
            for item in self.om.list_all(f"/v1/{kind}"):
                if _managed(item) and ("-values-" in item["name"] or item["name"].endswith("-editor")) and item["name"] not in wanted:
                    self.om.delete(f"/v1/{kind}/{item['id']}", hardDelete="true")
        self.report["users_created"] = sum(1 for c in changes if c.kind == "user")

    def ensure_teams_and_roles(self) -> dict[str, str]:
        """Access groups with their members and roles (BR-D10); returns team ids by name.

        The groups sit directly under Organization with no domain. Department teams the
        platform made before (one per product) are removed once their groups have moved out
        (trial T-6: a Department delete without ``recursive`` leaves former children alone).
        """
        users = {u["name"]: u["id"] for u in self.om.list_all("/v1/users", isBot="false")}
        organization = self.om.get(f"/v1/teams/name/{ORGANIZATION}")["id"]  # type: ignore[index]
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
        for product in sorted(self.desired.products):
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
        for team, members in sorted(self.desired.teams.items()):
            product = self.desired.team_products[team]
            body = {"name": team, "teamType": "Group", "parents": [organization],
                    "users": sorted(users[m] for m in members if m in users),
                    "defaultRoles": sorted(role_ids.get(team, [])),
                    "description": f"{model.MANAGED}: {team.removeprefix(product + '-')} access group of data product {product}."}
            created = self.om.put("/v1/teams", body)
            ids[team] = created["id"]  # type: ignore[index]
            current = self.om.get(f"/v1/teams/{created['id']}", fields="users,defaultRoles,parents,domains")  # type: ignore[index]
            ops = []
            if sorted(u["id"] for u in current.get("users") or []) != body["users"]:  # type: ignore[union-attr]
                ops.append({"op": "add", "path": "/users", "value": [{"id": i, "type": "user"} for i in body["users"]]})
            if sorted(r["id"] for r in current.get("defaultRoles") or []) != body["defaultRoles"]:  # type: ignore[union-attr]
                ops.append({"op": "add", "path": "/defaultRoles", "value": [{"id": i, "type": "role"} for i in body["defaultRoles"]]})
            if [p["id"] for p in current.get("parents") or []] != [organization]:  # type: ignore[union-attr]
                ops.append({"op": "replace", "path": "/parents", "value": [{"id": organization, "type": "team"}]})
            if current.get("domains"):  # type: ignore[union-attr]
                ops.append({"op": "remove", "path": "/domains"})
            self.om.patch(f"/v1/teams/{created['id']}", ops)  # type: ignore[index]
        departments = [t for t in self.om.list_all("/v1/teams", fields="children") if _managed(t) and t.get("teamType") == "Department"]
        removed = 0
        for team in departments:
            if team.get("children"):  # a team someone put under it: leave both, say so
                self.report.setdefault("catalog_notes", []).append(f"team {team['name']}: kept, it still has child teams")  # type: ignore[union-attr]
                continue
            self.om.delete(f"/v1/teams/{team['id']}", hardDelete="true")
            removed += 1
        self.report["department_teams_removed"] = removed
        return ids

    # Domains and data products (BR-D2 to BR-D6) --------------------------------------------------
    def _settle_description(self, kind: str, entity: dict, description: str) -> None:
        """2.1.1 keeps an existing non-empty description on PUT (Build and Test): patch it."""
        if entity.get("description") != description:
            self.om.patch(f"/v1/{kind}/{entity['id']}", [{"op": "add", "path": "/description", "value": description}])

    def apply_catalog(self, team_ids: dict[str, str]) -> list[model.CatalogChange]:
        """Create, update and move; deletes wait until the assets are placed (BR-D5)."""
        current, domains, data_products = current_catalog(self.om)
        changes = model.plan_catalog(self.catalog, current)
        users = {u["name"]: u["id"] for u in self.om.list_all("/v1/users", isBot="false")}
        notes: list[str] = []
        for change in changes:
            if change.kind == "domain" and change.action in ("create", "update"):
                spec = self.catalog.domains[change.name]
                owners = [{"id": users[n], "type": "user"} for n in sorted(spec.owners) if n in users]
                domain = self.om.put("/v1/domains", {"name": spec.name, "displayName": spec.display, "domainType": "Source-aligned",
                                                     "description": spec.description, "owners": owners})
                self._settle_description("domains", domain, spec.description)  # type: ignore[arg-type]
                have = sorted(o["id"] for o in domain.get("owners") or [])  # type: ignore[union-attr]
                if have != sorted(o["id"] for o in owners):
                    self.om.patch(f"/v1/domains/{domain['id']}", [{"op": "add", "path": "/owners", "value": owners}])  # type: ignore[index]
            elif change.kind == "data_product" and change.action in ("create", "update"):
                spec = self.catalog.data_products[change.name]
                owners = [{"id": team_ids[spec.owner_team], "type": "team"}] if spec.owner_team in team_ids else []
                body = {"name": spec.name, "displayName": spec.name, "description": spec.description, "owners": owners}
                if change.action == "create":
                    body["domains"] = [spec.domain]
                item = self.om.put("/v1/dataProducts", body)
                self._settle_description("dataProducts", item, spec.description)  # type: ignore[arg-type]
                if sorted(o["id"] for o in item.get("owners") or []) != sorted(o["id"] for o in owners):  # type: ignore[union-attr]
                    self.om.patch(f"/v1/dataProducts/{item['id']}", [{"op": "add", "path": "/owners", "value": owners}])  # type: ignore[index]
            elif change.kind == "data_product" and change.action == "move":
                # The data product's assets follow it to the new domain (trial T-2).
                domain = self.om.get(f"/v1/domains/name/{quote_fqn(change.detail)}")
                self.om.patch(f"/v1/dataProducts/{data_products[change.name]['id']}",
                              [{"op": "replace", "path": "/domains", "value": [{"id": domain["id"], "type": "domain"}]}])  # type: ignore[index]
            elif change.action == "use":
                notes.append(f"domain {change.name}: hand-made, used as is")
            elif change.action == "conflict":
                notes.append(f"data product {change.name}: exists and is not managed (left alone)")
            elif change.action == "keep":
                notes.append(f"domain {change.name}: kept, it still holds the data products {change.detail}")
            elif change.action == "display":
                notes.append(f"domain {change.name}: display name stays {change.detail.split(' -> ')[0]!r}; "
                             "OpenMetadata 2.1.1 does not change it (the new spelling applies to a new domain)")
        self.report["catalog_changes"] = sum(1 for c in changes if c.action in model.CATALOG_WRITES)
        self.report["catalog_notes"] = [*self.report.get("catalog_notes", []), *notes]  # type: ignore[misc]
        return changes

    def delete_catalog(self, changes: list[model.CatalogChange]) -> None:
        """Data products no product describes (emptied first), then their empty domains."""
        for change in changes:
            if change.action != "delete":
                continue
            if change.kind == "data_product":
                item = self.om.get_or_none(f"/v1/dataProducts/name/{quote_fqn(change.name)}")
                if item is not None and _managed(item):
                    assets = self._data_product_assets(change.name)
                    self._asset_batches(change.name, "remove", [{"id": i, "type": t} for i, t in sorted(assets.items())])
                    self.om.delete(f"/v1/dataProducts/{item['id']}", hardDelete="true")
            elif change.kind == "domain":
                domain = self.om.get_or_none(f"/v1/domains/name/{quote_fqn(change.name)}")
                if domain is not None and _managed(domain):
                    # Deleting a domain deletes its data products (trial T-3): only when none is left.
                    if any(((d.get("domains") or [{}])[0]).get("name") == change.name for d in self.om.list_all("/v1/dataProducts", fields="domains")):
                        self.report.setdefault("catalog_notes", []).append(f"domain {change.name}: kept, a data product is still in it")  # type: ignore[union-attr]
                        continue
                    self.om.delete(f"/v1/domains/{domain['id']}", hardDelete="true")

    # Glossaries (BR-D11) -------------------------------------------------------------------------
    def _glossaries(self) -> tuple[dict[str, model.GlossarySpec], dict[str, dict], dict[str, str], dict[str, int]]:
        """Desired specs (owners limited to users OpenMetadata has), current glossaries, user ids, term counts."""
        users = {u["name"]: u["id"] for u in self.om.list_all("/v1/users", isBot="false")}
        desired = {name: replace(spec, owners=spec.owners & set(users))
                   for name, spec in model.desired_glossaries(self.products, self.desired.teams).items()}
        current = {g["name"]: g for g in self.om.list_all("/v1/glossaries", fields="owners")}
        terms = {name: int(self.om.get("/v1/glossaryTerms", glossary=g["id"], limit=1)["paging"]["total"])  # type: ignore[index]
                 for name, g in current.items() if _managed(g) and name not in desired}
        return desired, current, users, terms

    def plan_glossaries(self, state=None) -> list[model.CatalogChange]:
        desired, current, _, terms = state or self._glossaries()
        specs = {name: model.GlossarySpec(name, g.get("displayName") or name, g.get("description") or "",
                                          frozenset(o["name"] for o in g.get("owners") or [] if o.get("type") == "user"))
                 for name, g in current.items()}
        return model.plan_glossaries(desired, specs, frozenset(n for n, g in current.items() if _managed(g)), terms)

    def apply_glossaries(self) -> None:
        """After the domain steps: deleting a domain keeps its glossary (trial G-1)."""
        state = self._glossaries()
        desired, current, users, _ = state
        changes = self.plan_glossaries(state)
        notes: list[str] = []
        for change in changes:
            if change.action in ("create", "update"):
                spec = desired[change.name]
                owners = [{"id": users[n], "type": "user"} for n in sorted(spec.owners)]
                body: dict[str, object] = {"name": spec.name, "description": spec.description, "owners": owners}
                if change.action == "create":
                    body |= {"displayName": spec.display, "domains": [spec.name]}
                glossary = self.om.put("/v1/glossaries", body)
                self._settle_description("glossaries", glossary, spec.description)  # type: ignore[arg-type]
                if sorted(o["id"] for o in glossary.get("owners") or []) != sorted(o["id"] for o in owners):  # type: ignore[union-attr]
                    self.om.patch(f"/v1/glossaries/{glossary['id']}", [{"op": "add", "path": "/owners", "value": owners}])  # type: ignore[index]
            elif change.action == "delete":
                self.om.delete(f"/v1/glossaries/{current[change.name]['id']}", hardDelete="true")
            elif change.action == "conflict":
                notes.append(f"glossary {change.name}: exists and is not managed (left alone)")
            elif change.action == "keep":
                notes.append(f"glossary {change.name}: kept, it has {change.detail}")
        self.report["glossary_changes"] = sum(1 for c in changes if c.action in model.CATALOG_WRITES)
        self.report["catalog_notes"] = [*self.report.get("catalog_notes", []), *notes]  # type: ignore[misc]

    def _data_product_assets(self, name: str) -> dict[str, str]:
        """The data product's assets, id -> type (``GET .../assets``, offset paging; trial T-1)."""
        found: dict[str, str] = {}
        offset = 0
        while True:
            page = self.om.get(f"/v1/dataProducts/name/{quote_fqn(name)}/assets", limit=ASSET_BATCH, offset=offset)
            rows = page.get("data") or []  # type: ignore[union-attr]
            found.update({row["id"]: row["type"] for row in rows})
            if len(rows) < ASSET_BATCH:
                return found
            offset += ASSET_BATCH

    def _asset_batches(self, name: str, action: str, assets: list[dict]) -> int:
        """Add or remove assets in batches; returns the rows OpenMetadata refused (domain rule)."""
        refused = 0
        for start in range(0, len(assets), ASSET_BATCH):
            body = {"assets": assets[start:start + ASSET_BATCH]}
            result = self.om.request("PUT", f"/v1/dataProducts/{quote_fqn(name)}/assets/{action}", body, expected=(200, 400))
            if not isinstance(result, dict) or "numberOfRowsFailed" not in result:
                raise RuntimeError(f"OpenMetadata refused the {action} of data product {name}'s assets")
            refused += int(result.get("numberOfRowsFailed") or 0)
        return refused

    # Assets ---------------------------------------------------------------------------------------
    def assign_assets(self, team_ids: dict[str, str]) -> dict[str, int]:
        """Domain, owners and tags per asset (BR-5, BR-D4); then each data product's asset list (BR-D3.4)."""
        domain_ids = {name: self.om.get(f"/v1/domains/name/{quote_fqn(name)}")["id"] for name in self.catalog.domains}  # type: ignore[index]
        managed_dps = {d["name"] for d in self.om.list_all("/v1/dataProducts") if _managed(d)}
        platform_teams = frozenset(team_ids.values())
        counts = {"assigned": 0, "unchanged": 0, "unassigned": 0, "conflicts": 0}
        wanted: dict[str, dict[str, str]] = {p.name: {} for p in self.products}

        def owners(product: str) -> dict[str, str]:
            return {name: team_ids[name] for name in self.desired.owner_teams[product] if name in team_ids}

        def handle(kind: str, entity: dict, target: model.AssetTarget | None) -> None:
            if target is None or target.product not in self.by_name:
                counts["unassigned"] += 1
                return
            product = self.by_name[target.product]
            # An asset in another product's data product leaves it before changing domain (trial T-2).
            for held in entity.get("dataProducts") or []:
                if held.get("name") != product.name and held.get("name") in managed_dps:
                    self._asset_batches(held["name"], "remove", [{"id": entity["id"], "type": ASSET_TYPES[kind]}])
            ops = model.asset_patch(entity, target, domain_ids[product.domain.name], owners(target.product), platform_teams)
            if ops:
                try:
                    self.om.patch(f"/v1/{kind}/{entity['id']}", ops)
                except OpenMetadataError as error:
                    if error.status != 400:
                        raise
                    counts["conflicts"] += 1  # e.g. it sits in a hand-made data product of another domain
                    return
                counts["assigned"] += 1
            else:
                counts["unchanged"] += 1
            wanted[product.name][entity["id"]] = ASSET_TYPES[kind]

        fields = "owners,tags,domains,dataProducts"
        for environment in model.ENVIRONMENTS:
            # A schema is a product's namespace or MV database (BR-5.1). Databases are StarRocks
            # catalogs shared by every product, so they get no domain or data product.
            for schema in self.om.list_all("/v1/databaseSchemas", service=f"starrocks_{environment}", fields=fields):
                parts = schema["fullyQualifiedName"].split(".")
                handle("databaseSchemas", schema, model.table_target(self.products, environment, parts[1], parts[2]) if len(parts) == 3 else None)
            for table in self.om.list_all("/v1/tables", service=f"starrocks_{environment}", fields=fields):
                parts = table["fullyQualifiedName"].split(".")
                target = model.table_target(self.products, environment, parts[1], parts[2]) if len(parts) >= 4 else None
                handle("tables", table, target)
        for dashboard in self.om.list_all("/v1/dashboards", service="metabase", fields=fields + ",charts"):
            project = dashboard.get("project")
            target = model.AssetTarget(project) if project in self.by_name else None
            handle("dashboards", dashboard, target)
            for chart in dashboard.get("charts") or []:
                if target is not None:
                    full = self.om.get(f"/v1/charts/{chart['id']}", fields=fields)
                    handle("charts", full, target)  # type: ignore[arg-type]
        for pipeline in self.om.list_all("/v1/pipelines", service="airflow", fields=fields):
            handle("pipelines", pipeline, model.pipeline_target(self.products, pipeline["name"]))

        added = removed = refused = 0
        for name in sorted(n for n in wanted if n in managed_dps):
            have = self._data_product_assets(name)
            add, remove = model.data_product_asset_changes(set(have), set(wanted[name]))
            refused += self._asset_batches(name, "remove", [{"id": i, "type": have[i]} for i in remove])
            refused += self._asset_batches(name, "add", [{"id": i, "type": wanted[name][i]} for i in add])
            added, removed = added + len(add), removed + len(remove)
        counts.update({"data_product_added": added, "data_product_removed": removed, "data_product_refused": refused})
        return counts
