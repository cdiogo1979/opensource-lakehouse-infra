"""AccessSync against a fake OpenMetadata that behaves like 2.1.1 did in the trial.

Covered (intent 20261218-openmetadata-data-products): today's state migrates (access groups
under Organization without a domain, Department teams gone, data products in the domains the
product files name, old domains deleted after the moves); a second run changes nothing;
hand-made domains, data products and child teams are left alone; a removed product's data
product and empty domain go; the dry run writes nothing.

Fake behaviour taken from the trial (trial-results.md): moving a data product moves its
assets; an asset joins a data product or changes domain only if the domains then match;
deleting a domain deletes its data products and clears its assets' domain.
"""

from __future__ import annotations

import copy
import itertools
from dataclasses import replace

from om_strategies import APPROVAL_WORKFLOW, ROOT, access_model as am, dp

from lakehouse_openmetadata.access import AccessSync
from lakehouse_openmetadata.om_client import OpenMetadataError

P = am.Person
KINDS = ("users", "teams", "domains", "dataProducts", "policies", "roles", "classifications", "tags",
         "tables", "databaseSchemas", "databases", "dashboards", "charts", "pipelines", "glossaries", "glossaryTerms")
ASSET_KINDS = ("tables", "databaseSchemas", "dashboards", "charts", "pipelines")
REF_TYPES = {"users": "user", "teams": "team", "domains": "domain", "dataProducts": "dataProduct", "roles": "role", "glossaries": "glossary"}


RESOURCES = [{"name": n, "operations": ["ViewAll", "ViewBasic", *extra]} for n, extra in (
    ("all", ["ViewSampleData"]), ("table", ["ViewSampleData", "ViewDataProfile"]), ("topic", ["ViewSampleData"]),
    ("domain", []), ("dataProduct", []), ("glossary", []), ("dashboard", []), ("bot", []), ("databaseService", []),
    ("query", []), ("entityProfile", []))]


# OpenMetadata 2.1.1's built-in relation types (trial T-3) and field types (unit 1, read live 2026-12-21).
BUILT_IN_RELATIONS = [{"name": n, "displayName": n, "description": f"Built-in {n}.", "inverseRelation": inv, "cardinality": "MANY_TO_MANY",
                       "isSystemDefined": True} for n, inv in (("relatedTo", None), ("synonym", None), ("antonym", None),
                       ("broader", "narrower"), ("narrower", "broader"), ("partOf", "hasPart"), ("hasPart", "partOf"),
                       ("calculatedFrom", "usedToCalculate"), ("usedToCalculate", "calculatedFrom"), ("seeAlso", None))]
FIELD_TYPES = {"enum": "type-enum", "string": "type-string", "markdown": "type-markdown", "table-cp": "type-table-cp"}


class FakeOpenMetadata:
    def __init__(self) -> None:
        self.ids = (f"id-{n}" for n in itertools.count())
        self.store: dict[str, dict[str, dict]] = {kind: {} for kind in KINDS}
        self.writes: list[tuple[str, str]] = []
        self.relation_setting = {"config_type": "glossaryTermRelationSettings", "config_value": {"relationTypes": copy.deepcopy(BUILT_IN_RELATIONS)}}
        self.entity_types = {"glossaryTerm": {"id": "type-glossaryTerm", "name": "glossaryTerm", "customProperties": []}}
        self.workflows = {"GlossaryTermApprovalWorkflow": copy.deepcopy(APPROVAL_WORKFLOW)}
        self.add("classifications", {"name": "Certification", "description": "Certification.", "mutuallyExclusive": True, "provider": "system"})
        for level in ("Bronze", "Silver", "Gold"):
            self.add("tags", {"name": level, "classification": "Certification", "description": f"{level}.", "provider": "system"})
        self.add("teams", {"name": "Organization", "teamType": "Organization"})
        for policy, rule in am.DEFAULT_RULES:
            existing = self.find("policies", policy) or self.add("policies", {"name": policy, "rules": []})
            existing["rules"].append({"name": rule, "operations": ["ViewAll"]})

    # Store helpers ----------------------------------------------------------------------------
    def add(self, kind: str, entity: dict) -> dict:
        entity = {"id": next(self.ids), "fullyQualifiedName": entity["name"], **entity}
        self.store[kind][entity["id"]] = entity
        return entity

    def find(self, kind: str, name: str) -> dict | None:
        return next((e for e in self.store[kind].values() if e["name"] == name), None)

    def ref(self, kind: str, key: str, by: str = "id") -> dict:
        entity = self.store[kind][key] if by == "id" else self.find(kind, key)
        return {"id": entity["id"], "name": entity["name"], "type": REF_TYPES[kind]}

    def locate(self, entity_id: str) -> tuple[str, dict]:
        return next((kind, self.store[kind][entity_id]) for kind in KINDS if entity_id in self.store[kind])

    def asset(self, kind: str, name: str, **extra) -> dict:
        return self.add(kind, {"name": name.split(".")[-1], "fullyQualifiedName": name, "domains": [], "owners": [], "tags": [],
                               "dataProducts": [], **extra})

    def data_product_domain(self, name: str) -> str:
        return self.find("dataProducts", name)["domains"][0]["name"]

    def _fail(self, method: str, path: str) -> None:
        raise OpenMetadataError(method, path, 400)

    # API ----------------------------------------------------------------------------------------
    def list_all(self, path: str, **query) -> list[dict]:
        kind = path.split("/")[2]
        items = list(self.store[kind].values())
        if kind == "users" and query.get("isBot") == "false":
            items = [u for u in items if not u.get("isBot")]
        if kind in ("tables", "databaseSchemas", "databases") and "service" in query:
            items = [t for t in items if t["fullyQualifiedName"].startswith(query["service"] + ".")]
        if kind in ("dashboards", "pipelines") and "service" in query:
            items = [t for t in items if t.get("service") == query["service"]]
        if kind == "tags":
            items = [t for t in items if t["classification"] == query.get("parent")]
        items = copy.deepcopy(items)
        if kind == "teams" and "children" in query.get("fields", ""):
            for team in items:
                team["children"] = [{"name": t["name"]} for t in self.store["teams"].values()
                                    if any(p["id"] == team["id"] for p in t.get("parents") or [])]
        return items

    def get(self, path: str, **query) -> dict:
        if path == "/v1/metadata/types" and query.get("category") == "field":
            return {"data": [{"id": i, "name": n, "category": "field"} for n, i in FIELD_TYPES.items()]}
        found = self.get_or_none(path, **query)
        if found is None:
            raise OpenMetadataError("GET", path, 404)
        return found

    def get_or_none(self, path: str, **query) -> dict | None:
        parts = path.split("/")
        kind = parts[2]
        if path == "/v1/system/settings/glossaryTermRelationSettings":
            return copy.deepcopy(self.relation_setting)
        if path.startswith("/v1/governance/workflowDefinitions/name/"):
            found = self.workflows.get(parts[-1])
            return copy.deepcopy(found) if found else None
        if path.startswith("/v1/metadata/types/name/"):
            found = self.entity_types.get(parts[-1])
            return copy.deepcopy(found) if found else None
        if path == "/v1/policies/resources":
            return {"data": copy.deepcopy(RESOURCES)}
        if path == "/v1/glossaryTerms":
            rows = [t for t in self.store["glossaryTerms"].values() if t["glossary"] == query["glossary"]]
            return {"data": rows[:int(query.get("limit", 10))], "paging": {"total": len(rows)}}
        if parts[3] == "name" and parts[-1] == "assets":
            members = [(k, e) for k in ASSET_KINDS for e in self.store[k].values() if any(d["name"] == parts[4] for d in e["dataProducts"])]
            rows = [{"id": e["id"], "type": REF_TYPES.get(k, k[:-1])} for k, e in members]
            offset, limit = int(query.get("offset", 0)), int(query.get("limit", 10))
            return {"data": rows[offset:offset + limit], "paging": {"total": len(rows)}}
        entity = self.find(kind, parts[4]) if parts[3] == "name" else self.store[kind].get(parts[3])
        return copy.deepcopy(entity) if entity else None

    def put(self, path: str, body: dict) -> dict:
        kind = path.split("/")[2]
        self.writes.append(("PUT", kind))
        body = copy.deepcopy(body)
        if path == "/v1/governance/workflowDefinitions":  # create or replace, by name
            assert set(body) <= {"name", "displayName", "description", "trigger", "nodes", "edges", "config"}
            have = self.workflows[body["name"]]
            have.update(body, version=round(have["version"] + 0.1, 1), updatedBy="lakehouse-sync-bot")
            return copy.deepcopy(have)
        if path == "/v1/system/settings":
            assert body["config_type"] == "glossaryTermRelationSettings"
            names = [t["name"] for t in body["config_value"]["relationTypes"]]
            assert len(names) == len(set(names)) and all(t["name"] in names for t in BUILT_IN_RELATIONS)
            # As OpenMetadata 2.1.1: the cardinality's bound is stored as sourceMax or targetMax.
            for entry in body["config_value"]["relationTypes"]:
                bound = {"MANY_TO_ONE": "sourceMax", "ONE_TO_MANY": "targetMax"}.get(entry.get("cardinality"))
                if bound:
                    entry[bound] = 1
            self.relation_setting = body
            return copy.deepcopy(body)
        if path.startswith("/v1/metadata/types/"):  # add or update one custom property
            entity_type = next(t for t in self.entity_types.values() if t["id"] == path.split("/")[-1])
            type_name = next(n for n, i in FIELD_TYPES.items() if i == body["propertyType"]["id"])
            prop = {**body, "propertyType": {**body["propertyType"], "name": type_name}}
            config = (prop.get("customPropertyConfig") or {}).get("config")
            if isinstance(config, dict) and "values" in config:  # OpenMetadata keeps enum values sorted
                config["values"] = sorted(config["values"])
            entity_type["customProperties"] = [p for p in entity_type["customProperties"] if p["name"] != body["name"]] + [prop]
            return copy.deepcopy(entity_type)
        if kind == "teams":
            body["parents"] = [self.ref("teams", i) for i in body.get("parents", [])]
            body["users"] = [self.ref("users", i) for i in body.get("users", [])]
            body["defaultRoles"] = [self.ref("roles", i) for i in body.get("defaultRoles", [])]
            body["domains"] = [self.ref("domains", n, "name") for n in body.get("domains", [])]
        if kind in ("domains", "dataProducts", "glossaries"):
            body["owners"] = [{**o, "name": self.locate(o["id"])[1]["name"]} for o in body.get("owners", [])]
        if kind == "glossaries" and "domains" in body:
            body["domains"] = [self.ref("domains", n, "name") for n in body["domains"]]
        if kind == "dataProducts" and "domains" in body:
            body["domains"] = [self.ref("domains", n, "name") for n in body["domains"]]
        if kind == "roles":
            body["policies"] = [{"name": n} for n in body.get("policies", [])]
        existing = self.find(kind, body["name"]) if kind != "tags" else next(
            (t for t in self.store["tags"].values() if (t["name"], t["classification"]) == (body["name"], body["classification"])), None)
        if existing is None:
            return copy.deepcopy(self.add(kind, body))
        body.pop("domains", None) if kind == "dataProducts" else None
        if existing.get("description"):  # 2.1.1: PUT keeps a non-empty description (Build and Test)
            body.pop("description", None)
        if kind == "glossaries":
            body.pop("domains", None)
        if kind in ("domains", "dataProducts"):  # 2.1.1 ignores displayName changes here (Build and Test)
            body.pop("displayName", None)
        existing.update({k: v for k, v in body.items() if k not in ("owners",) or not existing.get("owners")})
        return copy.deepcopy(existing)

    def patch(self, path: str, operations: list[dict]) -> None:
        if not operations:
            return
        kind, entity_id = path.split("/")[2:4]
        self.writes.append(("PATCH", kind))
        entity = self.store[kind][entity_id]
        for op in operations:
            field = op["path"].split("/")[1]
            if kind == "policies":
                index = int(op["path"].split("/")[2])
                entity["rules"][index]["operations"] = op["value"]
                continue
            if kind in ("domains", "dataProducts") and field == "displayName":
                continue  # 2.1.1 answers 200 and keeps the old one (Build and Test)
            value = [] if op["op"] == "remove" else op["value"]
            if field in ("domains", "owners", "parents", "users", "defaultRoles"):
                value = [self.ref(self.locate(v["id"])[0], v["id"]) for v in value]
            if kind in ASSET_KINDS and field == "domains":
                if any(self.data_product_domain(d["name"]) != (value[0]["name"] if value else None) for d in entity["dataProducts"]):
                    self._fail("PATCH", path)  # Data Product Domain Validation
            if kind == "dataProducts" and field == "domains":  # the assets follow (trial T-2)
                for asset_kind in ASSET_KINDS:
                    for asset in self.store[asset_kind].values():
                        if any(d["name"] == entity["name"] for d in asset["dataProducts"]):
                            asset["domains"] = copy.deepcopy(value)
            entity[field] = value

    def delete(self, path: str, **query) -> None:
        kind, entity_id = path.split("/")[2:4]
        self.writes.append(("DELETE", kind))
        if kind == "glossaries" and any(t["glossary"] == entity_id for t in self.store["glossaryTerms"].values()):
            self._fail("DELETE", path)  # not recursive: a glossary with terms stays
        entity = self.store[kind].pop(entity_id)
        if kind == "domains":  # keeps its glossaries, without the domain (trial G-1)
            for glossary in self.store["glossaries"].values():
                glossary["domains"] = [d for d in glossary.get("domains") or [] if d["name"] != entity["name"]]
        if kind == "domains":  # deletes its data products, clears its assets' domain (trial T-3)
            for product in [d for d in self.store["dataProducts"].values() if d["domains"][0]["name"] == entity["name"]]:
                self.delete(f"/v1/dataProducts/{product['id']}")
            for asset_kind in ASSET_KINDS:
                for asset in self.store[asset_kind].values():
                    asset["domains"] = [d for d in asset["domains"] if d["name"] != entity["name"]]
        if kind == "dataProducts":
            for asset_kind in ASSET_KINDS:
                for asset in self.store[asset_kind].values():
                    asset["dataProducts"] = [d for d in asset["dataProducts"] if d["name"] != entity["name"]]

    def request(self, method: str, path: str, body: dict, **_) -> dict:
        _, _, _, name, _, action = path.split("/")
        self.writes.append((method, "dataProducts/assets"))
        domain = self.data_product_domain(name)
        failed = 0
        for row in body["assets"]:
            asset = self.locate(row["id"])[1]
            if action == "add":
                if [d["name"] for d in asset["domains"]] != [domain]:
                    failed += 1
                    continue
                asset["dataProducts"].append({"name": name})
            else:
                asset["dataProducts"] = [d for d in asset["dataProducts"] if d["name"] != name]
        return {"status": "success" if not failed else "failure", "numberOfRowsFailed": failed}


MEMBERS = {"role-default-owner": [P("olga", "olga@example.test")], "role-audit-owner": [P("olga", "olga@example.test")],
           am.PLATFORM_ADMIN_GROUP: [P("admin1", "admin1@example.test")]}


def products(*, today: bool = False):
    items = dp.load_all(ROOT / "data-products")
    return [replace(p, domain_text=None) for p in items] if today else items


def platform(om: FakeOpenMetadata) -> FakeOpenMetadata:
    for env in ("prod", "uat"):
        suffix = "" if env == "prod" else "uat"
        for product in ("default", "audit"):
            catalog = f"lakehouse{'' if env == 'prod' else '_uat'}"
            om.asset("tables", f"starrocks_{env}.{catalog}.{product}_lh{suffix}.orders")
            om.asset("tables", f"starrocks_{env}.default_catalog.{product}_lh{suffix}.mv_orders")
            om.asset("databaseSchemas", f"starrocks_{env}.{catalog}.{product}_lh{suffix}")
            om.asset("databaseSchemas", f"starrocks_{env}.default_catalog.{product}_lh{suffix}")
        om.asset("tables", f"starrocks_{env}.lakehouse.someone_else.t1")
        om.asset("databaseSchemas", f"starrocks_{env}.lakehouse.someone_else")
        om.asset("databases", f"starrocks_{env}.default_catalog")
    om.asset("pipelines", "default-main-load", service="airflow")
    om.asset("pipelines", "platform-openmetadata_sync", service="airflow")
    return om


def todays_state() -> FakeOpenMetadata:
    """What the platform made before this intent: Department teams and per-product domains."""
    om = platform(FakeOpenMetadata())
    AccessSync(om, products(today=True), MEMBERS).run()  # the new code with today's files...
    for product in ("default", "audit"):  # ...then the old team shape: groups under a Department with the domain
        department = om.add("teams", {"name": product, "teamType": "Department", "description": f"{am.MANAGED}: data product {product}.",
                                      "domains": [om.ref("domains", product, "name")]})
        for role in am.PERSON_ROLES:
            team = om.find("teams", f"{product}-{role}")
            team["parents"] = [om.ref("teams", department["id"])]
            team["domains"] = [om.ref("domains", product, "name")]
    return om


def test_todays_state_migrates_to_access_groups_and_data_products():
    om = todays_state()
    report = AccessSync(om, products(), MEMBERS).run()

    teams = {t["name"]: t for t in om.store["teams"].values()}
    assert "default" not in teams and "audit" not in teams and report["department_teams_removed"] == 2
    for name in ("default-owner", "default-developer", "default-analyst", "audit-owner"):
        assert [p["name"] for p in teams[name]["parents"]] == ["Organization"] and teams[name]["domains"] == []

    domains = {d["name"]: d for d in om.store["domains"].values()}
    assert set(domains) == {"sales-supply-chain", "platform-observability"}
    assert domains["sales-supply-chain"]["displayName"] == "Sales & Supply Chain"
    assert [o["name"] for o in domains["platform-observability"]["owners"]] == ["admin1"]

    data_products = {d["name"]: d for d in om.store["dataProducts"].values()}
    assert {n: d["domains"][0]["name"] for n, d in data_products.items()} == {"default": "sales-supply-chain", "audit": "platform-observability"}
    assert [o["name"] for o in data_products["default"]["owners"]] == ["default-owner"]

    tables = {t["fullyQualifiedName"]: t for t in om.store["tables"].values()}
    orders = tables["starrocks_prod.lakehouse.default_lh.orders"]
    assert [d["name"] for d in orders["domains"]] == ["sales-supply-chain"] and orders["dataProducts"] == [{"name": "default"}]
    assert tables["starrocks_uat.default_catalog.audit_lhuat.mv_orders"]["dataProducts"] == [{"name": "audit"}]
    assert tables["starrocks_prod.lakehouse.someone_else.t1"]["dataProducts"] == []
    pipelines = {p["name"]: p for p in om.store["pipelines"].values()}
    assert pipelines["default-main-load"]["dataProducts"] == [{"name": "default"}]
    assert report["assets"]["conflicts"] == 0 and report["assets"]["data_product_refused"] == 0

    again = AccessSync(om, products(), MEMBERS).run()
    assert again["catalog_changes"] == 0 and again["department_teams_removed"] == 0
    assert again["assets"]["assigned"] == 0 and again["assets"]["data_product_added"] == again["assets"]["data_product_removed"] == 0
    assert again["catalog_notes"] == []


def test_hand_made_domain_data_product_and_child_team_are_left_alone():
    om = platform(FakeOpenMetadata())
    om.add("domains", {"name": "platform-observability", "displayName": "Platform Observability (people)", "description": "made by Ana", "owners": []})
    sales = om.add("domains", {"name": "sales-supply-chain", "description": f"{am.MANAGED}: x", "owners": []})
    om.add("dataProducts", {"name": "default", "description": "made by Bo", "domains": [om.ref("domains", sales["id"])], "owners": []})
    department = om.add("teams", {"name": "legacy", "teamType": "Department", "description": f"{am.MANAGED}: data product legacy."})
    om.add("teams", {"name": "people-team", "teamType": "Group", "parents": [om.ref("teams", department["id"])], "description": "made by Ana"})

    report = AccessSync(om, products(), MEMBERS).run()
    hand = om.find("domains", "platform-observability")
    assert hand["description"] == "made by Ana" and hand["displayName"] == "Platform Observability (people)"
    assert om.find("dataProducts", "default")["description"] == "made by Bo"
    assert om.find("teams", "legacy") and om.find("teams", "people-team")
    notes = report["catalog_notes"]
    assert "domain platform-observability: hand-made, used as is" in notes
    assert "data product default: exists and is not managed (left alone)" in notes
    assert "team legacy: kept, it still has child teams" in notes
    assert om.find("dataProducts", "audit")["domains"][0]["name"] == "platform-observability"


def test_removed_product_loses_its_data_product_and_empty_domain():
    om = platform(FakeOpenMetadata())
    AccessSync(om, products(), MEMBERS).run()
    remaining = [p for p in products() if p.name != "audit"]
    AccessSync(om, remaining, MEMBERS).run()
    assert om.find("dataProducts", "audit") is None and om.find("domains", "platform-observability") is None
    assert om.find("teams", "audit-owner") is None
    assert om.find("dataProducts", "default")["domains"][0]["name"] == "sales-supply-chain"


def test_moving_a_product_to_a_shared_domain():
    om = platform(FakeOpenMetadata())
    AccessSync(om, products(), MEMBERS).run()
    moved = [replace(p, domain_text="Sales & Supply Chain") if p.name == "audit" else p for p in products()]
    report = AccessSync(om, moved, MEMBERS).run()
    assert om.find("domains", "platform-observability") is None
    assert om.find("dataProducts", "audit")["domains"][0]["name"] == "sales-supply-chain"
    table = next(t for t in om.store["tables"].values() if t["fullyQualifiedName"] == "starrocks_prod.lakehouse.audit_lh.orders")
    assert [d["name"] for d in table["domains"]] == ["sales-supply-chain"] and table["dataProducts"] == [{"name": "audit"}]
    assert om.find("domains", "sales-supply-chain")["description"] == f"{am.MANAGED}: domain of the data products audit, default."
    assert report["assets"]["conflicts"] == 0


def test_a_new_domain_spelling_is_reported_and_the_run_stays_quiet():
    om = platform(FakeOpenMetadata())
    AccessSync(om, products(), MEMBERS).run()
    respelled = [replace(p, domain_text="Platform observability") if p.name == "audit" else p for p in products()]
    report = AccessSync(om, respelled, MEMBERS).run()
    assert report["catalog_changes"] == 0
    assert any(n.startswith("domain platform-observability: display name stays 'Platform Observability'") for n in report["catalog_notes"])
    plan = AccessSync(om, respelled, MEMBERS, dry_run=True).run()
    assert plan["catalog_changes"] == [] and plan["catalog_notes"] == ["display domain platform-observability (Platform Observability -> Platform observability)"]


def test_dry_run_writes_nothing_and_lists_the_plan():
    om = todays_state()
    before = len(om.writes)
    plan = AccessSync(om, products(), MEMBERS, dry_run=True).run()
    assert len(om.writes) == before
    assert "create domain platform-observability" in plan["catalog_changes"]
    assert "move data product audit (platform-observability)" in plan["catalog_changes"]
    assert "delete domain audit" in plan["catalog_changes"]
    assert plan["department_teams_to_remove"] == ["audit", "default"]


def test_everyone_reads_all_metadata_but_not_data_values():
    om = platform(FakeOpenMetadata())
    assert AccessSync(om, products(), MEMBERS, dry_run=True).run()["read_all_missing"] is True
    AccessSync(om, products(), MEMBERS).run()
    policy = om.find("policies", am.READ_ALL)
    assert policy["rules"][0]["operations"] == ["ViewAll"]
    assert policy["rules"][0]["resources"] == ["dashboard", "dataProduct", "domain", "glossary"]
    organization = om.find("teams", "Organization")
    assert sorted(r["name"] for r in organization["defaultRoles"]) == [am.GLOSSARY_OWNER, am.READ_ALL, am.TABLE_READ]
    AccessSync(om, products(), MEMBERS).run()
    assert sorted(r["name"] for r in om.find("teams", "Organization")["defaultRoles"]) == [am.GLOSSARY_OWNER, am.READ_ALL, am.TABLE_READ]
    assert AccessSync(om, products(), MEMBERS, dry_run=True).run()["read_all_missing"] is False


GLOSSARY_MEMBERS = {**MEMBERS, "role-audit-owner": [P("ana", "ana@example.test")]}


def test_each_domain_gets_a_glossary_its_owners_manage():
    om = platform(FakeOpenMetadata())
    plan = AccessSync(om, products(), GLOSSARY_MEMBERS, dry_run=True).run()
    assert plan["glossary_changes"] == ["create glossary platform-observability", "create glossary sales-supply-chain"]
    assert plan["glossary_role_missing"] is True
    report = AccessSync(om, products(), GLOSSARY_MEMBERS).run()
    assert report["glossary_changes"] == 2
    sales = om.find("glossaries", "sales-supply-chain")
    assert sales["displayName"] == "Sales & Supply Chain" and [d["name"] for d in sales["domains"]] == ["sales-supply-chain"]
    assert [o["name"] for o in sales["owners"]] == ["olga"]
    assert sales["description"] == am.glossary_description("Sales & Supply Chain")
    rules = om.find("policies", am.GLOSSARY_OWNER)["rules"]
    assert {r["resources"][0]: (r["operations"], r["condition"]) for r in rules} == {
        "glossary": (["Create", "EditAll"], "isOwner()"), "glossaryTerm": (["Create", "EditAll", "Delete"], "isOwner()")}
    assert AccessSync(om, products(), GLOSSARY_MEMBERS).run()["glossary_changes"] == 0
    quiet = AccessSync(om, products(), GLOSSARY_MEMBERS, dry_run=True).run()
    assert quiet["glossary_changes"] == [] and quiet["glossary_role_missing"] is False


def test_a_shared_domain_glossary_is_owned_by_all_its_owners_and_keeps_terms():
    om = platform(FakeOpenMetadata())
    AccessSync(om, products(), GLOSSARY_MEMBERS).run()
    glossary = om.find("glossaries", "platform-observability")
    om.add("glossaryTerms", {"name": "Statement", "glossary": glossary["id"]})
    shared = [replace(p, domain_text="Sales & Supply Chain") if p.name == "audit" else p for p in products()]
    report = AccessSync(om, shared, GLOSSARY_MEMBERS).run()
    assert sorted(o["name"] for o in om.find("glossaries", "sales-supply-chain")["owners"]) == ["ana", "olga"]
    kept = om.find("glossaries", "platform-observability")
    assert kept is not None and kept["domains"] == []
    assert "glossary platform-observability: kept, it has 1 terms" in report["catalog_notes"]


def test_an_unused_glossary_without_terms_is_deleted_and_a_hand_made_one_is_left_alone():
    om = platform(FakeOpenMetadata())
    om.add("glossaries", {"name": "sales-supply-chain", "description": "made by Bo", "owners": [], "domains": []})
    report = AccessSync(om, products(), GLOSSARY_MEMBERS).run()
    assert om.find("glossaries", "sales-supply-chain")["description"] == "made by Bo"
    assert "glossary sales-supply-chain: exists and is not managed (left alone)" in report["catalog_notes"]
    remaining = [p for p in products() if p.name != "audit"]
    AccessSync(om, remaining, GLOSSARY_MEMBERS).run()
    assert om.find("glossaries", "platform-observability") is None


def test_schemas_join_their_products_domain_and_data_product_but_databases_do_not():
    om = platform(FakeOpenMetadata())
    AccessSync(om, products(), MEMBERS).run()
    schemas = {s["fullyQualifiedName"]: s for s in om.store["databaseSchemas"].values()}
    namespace, mvs = schemas["starrocks_prod.lakehouse.default_lh"], schemas["starrocks_uat.default_catalog.default_lhuat"]
    assert [d["name"] for d in namespace["domains"]] == ["sales-supply-chain"] and namespace["dataProducts"] == [{"name": "default"}]
    assert {t["tagFQN"] for t in mvs["tags"]} == {"LakehouseProduct.default", "LakehouseEnvironment.uat", am.MV_TAG}
    assert [o["name"] for o in namespace["owners"]] == ["default-owner"]
    assert schemas["starrocks_prod.lakehouse.someone_else"]["domains"] == []
    assert all(d["domains"] == [] for d in om.store["databases"].values())
    assert "databaseSchema" in om.find("policies", "default-editor")["rules"][0]["resources"]


def test_everyone_reads_tables_but_values_stay_with_the_value_roles():
    om = platform(FakeOpenMetadata())
    assert AccessSync(om, products(), MEMBERS, dry_run=True).run()["table_read_missing"] is True
    AccessSync(om, products(), MEMBERS).run()
    allow, deny = om.find("policies", am.TABLE_READ)["rules"]
    assert (allow["effect"], allow["operations"], allow["resources"]) == ("allow", ["ViewAll"], ["table"])
    assert (deny["effect"], deny["operations"], deny["resources"]) == ("deny", list(am.VALUE_OPERATIONS), ["table"])
    roles = {r["name"] for r in om.store["roles"].values() if "-values-" in r["name"]}
    assert roles and all(f"hasAnyRole('{name}')" in deny["condition"] for name in roles)
    assert deny["condition"].startswith("!isBotUser() && !(")
    assert AccessSync(om, products(), MEMBERS, dry_run=True).run()["table_read_missing"] is False
    # One product fewer: its grants leave the condition.
    AccessSync(om, [p for p in products() if p.name != "audit"], MEMBERS).run()
    assert "audit-values" not in om.find("policies", am.TABLE_READ)["rules"][1]["condition"]


def test_audit_prod_analysts_and_developers_get_different_value_roles():
    """Analysts read audit's prod MVs only; developers also read the raw tables (product file)."""
    grants = {g.name: g for g in am.desired_access(products(), MEMBERS).value_grants}
    assert len(grants) == len(am.desired_access(products(), MEMBERS).value_grants)
    assert grants["audit-values-prod-mvs"].teams == frozenset({"audit-analyst"})
    assert not grants["audit-values-prod-mvs"].tables
    assert "audit-analyst" not in grants["audit-values-prod"].teams
    om = platform(FakeOpenMetadata())
    AccessSync(om, products(), MEMBERS).run()
    analyst = om.find("teams", "audit-analyst")
    assert [r["name"] for r in analyst["defaultRoles"]] == ["audit-values-prod-mvs"]
    deny = om.find("policies", am.TABLE_READ)["rules"][1]["condition"]
    assert "&& !matchAnyTag('LakehouseAssetKind.MaterializedView') && hasAnyRole('audit-values-prod-mvs')" not in deny
