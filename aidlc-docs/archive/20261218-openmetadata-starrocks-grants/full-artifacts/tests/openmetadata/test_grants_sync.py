"""Task ``grants`` against a fake OpenMetadata (BR-G2, BR-G6, BR-G7)."""

from __future__ import annotations

import copy

import pytest

from om_strategies import ROOT, dp

from lakehouse_openmetadata import grants, grants_model as gm
from lakehouse_openmetadata.om_client import OpenMetadataError

from test_grants_model import ALL_PRIVILEGES, DESIRED, GRANTEES, expand, sys_row  # noqa: F401

PRODUCTS = [dp.load_product(ROOT / "data-products/default.yaml"), dp.load_product(ROOT / "data-products/audit.yaml")]


class FakeOM:
    def __init__(self) -> None:
        self.types = {"table": {"id": "t-table", "customProperties": []}, "databaseSchema": {"id": "t-schema", "customProperties": []}}
        self.entities: dict[str, dict] = {}
        self.writes: list[tuple[str, str]] = []
        self.refuse: set[str] = set()
        for env, catalog, namespace in (("prod", "lakehouse", "default_lh"), ("uat", "lakehouse_uat", "default_lhuat")):
            service = f"starrocks_{env}"
            self._add("databaseSchemas", f"{service}.{catalog}.{namespace}", namespace, service)
            self._add("databaseSchemas", f"{service}.default_catalog.{namespace}", namespace, service)
            self._add("databaseSchemas", f"{service}.{catalog}.other_lh", "other_lh", service)  # not a product schema
            for name in ("tpch_nation", "tpch_region"):
                self._add("tables", f"{service}.{catalog}.{namespace}.{name}", name, service, schema=f"{service}.{catalog}.{namespace}", tableType="Iceberg")
            self._add("tables", f"{service}.default_catalog.{namespace}.mv_a", "mv_a", service, schema=f"{service}.default_catalog.{namespace}",
                      tableType="MaterializedView")

    def _add(self, collection, fqn, name, service, schema=None, **extra):
        entity = {"id": f"{collection}:{fqn}", "fullyQualifiedName": fqn, "name": name, "service": service, **extra}
        if schema:
            entity["databaseSchema"] = {"fullyQualifiedName": schema}
        self.entities[entity["id"]] = entity

    def get(self, path, **query):
        if path == "/v1/metadata/types":
            return {"data": [{"id": "cp-1", "name": "table-cp"}, {"id": "cp-2", "name": "markdown"}]}
        if path.startswith("/v1/metadata/types/name/"):
            return copy.deepcopy(self.types[path.rsplit("/", 1)[1]])
        raise AssertionError(path)

    def put(self, path, body):
        entity = next(t for t in self.types.values() if path.endswith(t["id"]))
        assert body["propertyType"] == {"id": "cp-1", "type": "type"} and body["customPropertyConfig"]["config"]["columns"] == list(gm.COLUMNS)
        entity["customProperties"].append(body)
        self.writes.append(("type", body["name"]))

    def list_all(self, path, **query):
        collection = path.rsplit("/", 1)[1]
        return [copy.deepcopy(e) for e in self.entities.values() if e["id"].startswith(collection + ":") and e["service"] == query["service"]]

    def patch(self, path, operations):
        entity = self.entities[path.rsplit("/", 1)[1]]
        if entity["fullyQualifiedName"] in self.refuse:
            raise OpenMetadataError("PATCH", path, 403)
        (op,) = operations
        if op["path"] == "/extension":
            entity["extension"] = op["value"]
        else:
            entity.setdefault("extension", {})[op["path"].rsplit("/", 1)[1]] = op["value"]
        self.writes.append(("patch", entity["fullyQualifiedName"]))

    def value(self, fqn):
        entity = next(e for e in self.entities.values() if e["fullyQualifiedName"] == fqn)
        return gm.from_property((entity.get("extension") or {}).get(gm.PROPERTY))


def objects():
    out = []
    for catalog, namespace in (("lakehouse", "default_lh"), ("lakehouse_uat", "default_lhuat")):
        out += [gm.CatalogObject(catalog, namespace, None, "schema"), gm.CatalogObject("default_catalog", namespace, None, "schema")]
        out += [gm.CatalogObject(catalog, namespace, n, "table") for n in ("tpch_nation", "tpch_region")]
        out.append(gm.CatalogObject("default_catalog", namespace, "mv_a", "mv"))
    return out


def reader(extra=(), users=(), edges=()):
    rows = expand(DESIRED, objects()) + list(extra)
    return lambda: (rows, list(users), list(edges))


def test_first_run_adds_the_property_and_writes_every_product_object():
    om = FakeOM()
    report = grants.GrantsSync(om, PRODUCTS, reader(), DESIRED, GRANTEES).run()
    assert report["property_added"] == ["table", "databaseSchema"] and report["failed"] == []
    assert report["objects"] == 10 and report["changed"] == 10 and report["manual_rows"] == 0
    assert not om.value("starrocks_prod.lakehouse.other_lh")  # not a product schema: untouched
    nation = om.value("starrocks_prod.lakehouse.default_lh.tpch_nation")
    assert ("role_default_analyst", "SELECT", "product") in {(r.grantee, r.privileges, r.origin) for r in nation}
    mv = om.value("starrocks_prod.default_catalog.default_lh.mv_a")
    assert any(r.grantee == "role_default_analyst" and r.privileges == "SELECT" for r in mv)
    # UAT: the analyst reads no UAT tables in the default product file.
    assert not any(r.grantee == "role_default_analyst" for r in om.value("starrocks_uat.lakehouse_uat.default_lhuat.tpch_nation"))


def test_a_second_run_writes_nothing():
    om = FakeOM()
    grants.GrantsSync(om, PRODUCTS, reader(), DESIRED, GRANTEES).run()
    om.writes.clear()
    report = grants.GrantsSync(om, PRODUCTS, reader(), DESIRED, GRANTEES).run()
    assert om.writes == [] and report["changed"] == 0 and report["property_added"] == []


def test_a_hand_made_grant_appears_as_manual_and_goes_when_revoked():
    om = FakeOM()
    adhoc = sys_row("adhoc_role", "lakehouse", "default_lh", "tpch_nation", "TABLE", "SELECT")
    report = grants.GrantsSync(om, PRODUCTS, reader([adhoc]), DESIRED, GRANTEES).run()
    assert report["manual_rows"] == 2  # the table and its schema
    assert ("adhoc_role", "manual") in {(r.grantee, r.origin) for r in om.value("starrocks_prod.lakehouse.default_lh.tpch_nation")}
    assert ("adhoc_role", "SELECT (1 of 2 tables)") in {(r.grantee, r.privileges) for r in om.value("starrocks_prod.lakehouse.default_lh")}
    om.writes.clear()
    grants.GrantsSync(om, PRODUCTS, reader(), DESIRED, GRANTEES).run()
    assert set(om.writes) == {("patch", "starrocks_prod.lakehouse.default_lh.tpch_nation"), ("patch", "starrocks_prod.lakehouse.default_lh")}
    assert not any(r.grantee == "adhoc_role" for r in om.value("starrocks_prod.lakehouse.default_lh.tpch_nation"))


def test_a_refused_write_is_reported_and_the_rest_continue():
    om = FakeOM()
    om.refuse.add("starrocks_prod.lakehouse.default_lh.tpch_region")
    report = grants.GrantsSync(om, PRODUCTS, reader(), DESIRED, GRANTEES).run()
    assert report["failed"] == ["starrocks_prod.lakehouse.default_lh.tpch_region (403)"] and report["changed"] == 9


def test_a_failed_read_changes_nothing():
    om = FakeOM()

    def broken():
        raise grants.GrantsError("reading the StarRocks grant views failed (OperationalError 2003)")

    with pytest.raises(grants.GrantsError):
        grants.GrantsSync(om, PRODUCTS, broken, DESIRED, GRANTEES).run()
    assert om.writes == []


def test_unparsed_rows_are_counted_not_shown():
    om = FakeOM()
    odd = {"GRANTEE": "x", "OBJECT_CATALOG": "lakehouse", "OBJECT_DATABASE": "default_lh", "OBJECT_NAME": None,
           "OBJECT_TYPE": "TABLE", "PRIVILEGE_TYPE": "SELECT", "IS_GRANTABLE": "NO"}
    report = grants.GrantsSync(om, PRODUCTS, reader([odd]), DESIRED, GRANTEES).run()
    assert report["unparsed"] == 1 and report["manual_rows"] == 0


def test_platform_model_matches_the_bootstrap():
    desired, grantees = grants.platform_model(PRODUCTS, ROOT / "infra/starrocks")
    assert desired == DESIRED
    assert grantees.labels == GRANTEES.labels and grantees.product_roles == GRANTEES.product_roles
    assert "srv-auditloader" in grantees.platform_users and "openmetadata_grants" in grantees.platform_roles


def test_status_counts_the_property_and_its_manual_rows():
    import importlib.util

    spec = importlib.util.spec_from_file_location("openmetadata_status_for_grants", ROOT / "scripts/operations/openmetadata-status.py")
    status = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(status)
    value = gm.to_property([gm.AccessRow(2, "adhoc_role", "", "SELECT", "manual", "no"), gm.AccessRow(0, "r", "", "SELECT", "product", "no")])
    line = status.access_grants_line([{"extension": {gm.PROPERTY: value}}, {"extension": {}}, {}])
    assert line == "  Access grants: on 1 schemas and tables; 1 manual row(s) (grants not made by the platform)"
    assert "not written yet" in status.access_grants_line([{}])
