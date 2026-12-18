"""Task ``grants``: write the live StarRocks access grants to the catalog (BR-G1, BR-G6, BR-G7).

Reads ``sys.grants_to_roles``, ``sys.grants_to_users`` and ``sys.role_edges`` once as
``srv-openmetadata-grants``, then for each environment's product schemas and their tables, views
and MVs in OpenMetadata writes the ``accessGrants`` property where it changed. The product files'
grants come from the StarRocks bootstrap's own model (``role_grants``), imported, not copied.
"""

from __future__ import annotations

import importlib.util
import logging
import os
import sys
import time
from pathlib import Path
from typing import Callable

from . import configs
from . import grants_model as gm
from .om_client import OpenMetadata, OpenMetadataError

LOGGER = logging.getLogger(__name__)
GRANTS_USER = "srv-openmetadata-grants"
ENVIRONMENTS = ("prod", "uat")
ENTITY_TYPES = {"table": "tables", "databaseSchema": "databaseSchemas"}
STARROCKS_DIR = Path(os.environ.get("LAKEHOUSE_STARROCKS_DIR", "/opt/lakehouse/infra/starrocks"))
CONNECT_ATTEMPTS, CONNECT_BACKOFF_SECONDS = 3, 10
DESCRIPTION = ("StarRocks privileges on this object, read daily from StarRocks by the platform (hand-made grants included). "
               "Origin: product (the product files), platform (platform roles and service users), manual (neither).")


class GrantsError(RuntimeError):
    pass


def read_grants(host: str, port: int, password: str, ca: str) -> tuple[list[dict], list[dict], list[dict]]:
    """The three ``sys`` views as dict rows (BR-G1.1)."""
    import pymysql  # in the ingestion image (StarRocks connector)

    connection = None
    for attempt in range(CONNECT_ATTEMPTS):
        try:
            connection = pymysql.connect(host=host, port=port, user=GRANTS_USER, password=password, connect_timeout=30,
                                         read_timeout=300, ssl={"ca": ca, "check_hostname": True})
            break
        except Exception as error:  # never echo the connection arguments; the MySQL error code is safe
            code = error.args[0] if getattr(error, "args", None) and isinstance(error.args[0], int) else "-"
            if attempt + 1 == CONNECT_ATTEMPTS:
                raise GrantsError(f"StarRocks login as {GRANTS_USER} failed ({type(error).__name__} {code})") from None
            time.sleep(CONNECT_BACKOFF_SECONDS)
    views = []
    try:
        with connection.cursor() as cursor:
            for view in ("sys.grants_to_roles", "sys.grants_to_users", "sys.role_edges"):
                cursor.execute(f"SELECT * FROM {view}")
                columns = [d[0].upper() for d in cursor.description]
                views.append([dict(zip(columns, row)) for row in cursor.fetchall()])
    except Exception as error:
        code = error.args[0] if getattr(error, "args", None) and isinstance(error.args[0], int) else "-"
        raise GrantsError(f"reading the StarRocks grant views failed ({type(error).__name__} {code})") from None
    finally:
        connection.close()
    return views[0], views[1], views[2]


def platform_model(products, starrocks_dir: Path = STARROCKS_DIR) -> tuple[frozenset, gm.Grantees]:
    """The product files' grants and the grantee classes, from the StarRocks bootstrap's model."""
    sys.path.insert(0, str(starrocks_dir))
    import starrocks_common as sr  # noqa: E402

    spec = importlib.util.spec_from_file_location("bootstrap_starrocks_for_grants", starrocks_dir / "bootstrap-starrocks.py")
    bootstrap = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = bootstrap  # dataclasses look their module up while the file runs
    spec.loader.exec_module(bootstrap)  # type: ignore[union-attr]
    model = sr.build_model(products)
    desired = frozenset((g.role, g.privilege, g.catalog, g.object) for g in bootstrap.role_grants(model))
    platform_roles = [sr.PLATFORM_ADMIN_ROLE, sr.OPENMETADATA_READER_ROLE, sr.OPENMETADATA_LINEAGE_ROLE, sr.OPENMETADATA_GRANTS_ROLE]
    platform_users = [bootstrap.audit_capture.LOADER_USER, *(u.name for u in model.bi_users), *(u.name for u in model.openmetadata_users)]
    import data_products  # loaded by starrocks_common

    return desired, gm.grantees_of(model.group_roles, [u.role for u in model.bi_users], platform_roles, platform_users, data_products.ROLES)


class GrantsSync:
    """One run: ensure the property, compute every object's rows, patch the changed ones."""

    def __init__(self, om: OpenMetadata, products, read: Callable[[], tuple[list[dict], list[dict], list[dict]]],
                 desired: frozenset, grantees: gm.Grantees) -> None:
        self.om, self.products, self.read = om, products, read
        self.desired, self.grantees = desired, grantees

    def ensure_property(self) -> list[str]:
        """BR-G6.4: add ``accessGrants`` to the table and schema types when missing; never change it."""
        added = []
        field_types = self.om.get("/v1/metadata/types", category="field", limit=100).get("data") or []
        table_cp = next((t for t in field_types if t.get("name") == "table-cp"), None)
        if table_cp is None:
            raise GrantsError("OpenMetadata has no table-cp property type")
        for entity in ENTITY_TYPES:
            entity_type = self.om.get(f"/v1/metadata/types/name/{entity}", fields="customProperties")
            if any(p.get("name") == gm.PROPERTY for p in entity_type.get("customProperties") or []):
                continue
            self.om.put(f"/v1/metadata/types/{entity_type['id']}", {
                "name": gm.PROPERTY, "displayName": gm.PROPERTY_LABEL, "description": DESCRIPTION,
                "propertyType": {"id": table_cp["id"], "type": "type"},
                "customPropertyConfig": {"config": {"columns": list(gm.COLUMNS)}},
            })
            added.append(entity)
        return added

    def objects(self, environment: str) -> list[tuple[str, dict, gm.CatalogObject]]:
        """(collection, entity, object) for the environment's product schemas and their tables (BR-G2)."""
        service = configs.service_name(environment)
        scope = {(catalog, schema) for catalog, schemas in configs.scope(self.products, environment).items() for schema in schemas}
        found = []
        for schema in self.om.list_all("/v1/databaseSchemas", service=service, fields="extension"):
            catalog = schema["fullyQualifiedName"].split(".")[1]
            if (catalog, schema["name"]) in scope:
                found.append(("databaseSchemas", schema, gm.CatalogObject(catalog, schema["name"], None, "schema")))
        for table in self.om.list_all("/v1/tables", service=service, fields="extension"):
            _, catalog, database = table["databaseSchema"]["fullyQualifiedName"].split(".")[:3]
            if (catalog, database) in scope:
                kind = {"MaterializedView": "mv", "View": "view", "SecureView": "view"}.get(table.get("tableType") or "", "table")
                found.append(("tables", table, gm.CatalogObject(catalog, database, table["name"], kind)))
        return found

    def run(self) -> dict:
        role_rows, user_rows, edge_rows = self.read()
        grants, unparsed = gm.parse_grant_rows(role_rows, is_user=False)
        users, unparsed_users = gm.parse_grant_rows(user_rows, is_user=True)
        grants += users + gm.inherited(grants, gm.parse_role_edges(edge_rows))
        unparsed += unparsed_users
        for row in unparsed[:20]:
            LOGGER.warning("Grant row not understood, left out: %s %s on %s", row.get("GRANTEE"), row.get("PRIVILEGE_TYPE"), row.get("OBJECT_TYPE"))
        report = {"property_added": self.ensure_property(), "objects": 0, "changed": 0, "manual_rows": 0,
                  "unparsed": len(unparsed), "failed": []}
        for environment in ENVIRONMENTS:
            found = self.objects(environment)
            all_objects = [obj for _, _, obj in found]
            for collection, entity, obj in found:
                rows = gm.access_rows(obj, grants, self.desired, self.grantees, all_objects)
                report["objects"] += 1
                report["manual_rows"] += sum(1 for r in rows if r.origin == gm.MANUAL)
                current = (entity.get("extension") or {}).get(gm.PROPERTY)
                if not gm.needs_patch(current, rows):
                    continue
                value = gm.to_property(rows)
                operation = ({"op": "add", "path": f"/extension/{gm.PROPERTY}", "value": value} if entity.get("extension")
                             else {"op": "add", "path": "/extension", "value": {gm.PROPERTY: value}})
                try:
                    self.om.patch(f"/v1/{collection}/{entity['id']}", [operation])
                    report["changed"] += 1
                except OpenMetadataError as error:
                    report["failed"].append(f"{entity.get('fullyQualifiedName')} ({error.status})")
        return report

