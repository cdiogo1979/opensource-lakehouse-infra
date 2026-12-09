"""Sync planning (BR-2, BR-7, BR-8, pure): desired state against what Metabase reports -> actions.

Only managed objects produce actions (PBT-03): the derived groups, "All Users" on managed
connections and collections, the collections the sync owns, fields of the models, and the
metric cards recorded in the sync state. Planning again after applying gives nothing (PBT-04).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

from .access import AccessMatrix
from .mapping import DesiredField, DesiredTable, Skip

QUERY = "query-builder-and-native"
NO_QUERY = "no"


# ---- Groups ----

def missing_groups(access: AccessMatrix, existing: dict[str, int]) -> list[str]:
    return [group.name for group in access.groups if group.name not in existing]


# ---- Data permissions (BR-2.1) ----

def desired_data_permissions(access: AccessMatrix, group_ids: dict[str, int], database_ids: dict[str, int],
                             all_users: int) -> dict[int, dict[int, str]]:
    """group id -> database id -> create-queries, for managed groups and All Users on managed connections."""
    desired: dict[int, dict[int, str]] = {all_users: {db: NO_QUERY for db in database_ids.values()}}
    for group in access.groups:
        if group.name not in group_ids:
            continue
        desired[group_ids[group.name]] = {db: QUERY if name in group.connections else NO_QUERY for name, db in database_ids.items()}
    return desired


def data_permissions_patch(graph: dict, desired: dict[int, dict[int, str]]) -> dict[str, dict[str, dict]]:
    groups = graph.get("groups") or {}
    patch: dict[str, dict[str, dict]] = {}
    for group_id, databases in desired.items():
        current = groups.get(str(group_id)) or {}
        for database_id, level in databases.items():
            entry = current.get(str(database_id)) or {}
            # Metabase leaves defaults out of the graph: a missing create-queries is "no".
            if entry.get("create-queries", NO_QUERY) != level or entry.get("view-data") != "unrestricted":
                patch.setdefault(str(group_id), {})[str(database_id)] = {"view-data": "unrestricted", "create-queries": level}
    return patch


# ---- Collections (BR-2.2) ----

@dataclass(frozen=True)
class CollectionSpec:
    key: str           # state key: product:<p> or metrics:<p> (<env>)
    name: str
    parent: str | None  # parent's key


def desired_collections(access: AccessMatrix) -> list[CollectionSpec]:
    specs: list[CollectionSpec] = []
    for product in dict.fromkeys(connection.product for connection in access.connections):
        specs.append(CollectionSpec(f"product:{product}", product, None))
        for connection in access.connections:
            if connection.product == product:
                specs.append(CollectionSpec(f"metrics:{connection.name}", f"{connection.environment} metrics", f"product:{product}"))
    return specs


def resolve_collection(spec: CollectionSpec, known: dict[str, int], collections: list[dict]) -> int | None:
    """The collection's ID: the recorded one if it still exists, else one with the same name and
    parent (adopted, so a lost state file doesn't duplicate collections), else None (create it)."""
    live = {c["id"]: c for c in collections if isinstance(c.get("id"), int) and not c.get("archived")}
    if known.get(spec.key) in live:
        return known[spec.key]
    parent_id = known.get(spec.parent) if spec.parent else None
    if spec.parent and parent_id is None:
        return None
    location = f"/{parent_id}/" if parent_id else "/"
    match = next((c["id"] for c in live.values() if c.get("name") == spec.name and c.get("location", "/") == location), None)
    return match


def desired_collection_permissions(access: AccessMatrix, group_ids: dict[str, int], all_users: int,
                                   collection_ids: dict[str, int]) -> dict[int, dict[int, str]]:
    """Product collections: write for the product's groups. Metrics collections: read for the groups
    that may query the connection. Every other managed group and All Users: none."""
    managed = {group.name: group for group in access.groups if group.name in group_ids}
    desired: dict[int, dict[int, str]] = {all_users: {}}
    for name in managed:
        desired[group_ids[name]] = {}
    for key, collection_id in collection_ids.items():
        kind, _, target = key.partition(":")
        desired[all_users][collection_id] = "none"
        for name, group in managed.items():
            if kind == "product":
                level = "write" if group.product == target else "none"
            else:
                level = "read" if target in group.connections else "none"
            desired[group_ids[name]][collection_id] = level
    return desired


def collection_permissions_patch(graph: dict, desired: dict[int, dict[int, str]]) -> dict[str, dict[str, str]]:
    groups = graph.get("groups") or {}
    patch: dict[str, dict[str, str]] = {}
    for group_id, collections in desired.items():
        current = groups.get(str(group_id)) or {}
        for collection_id, level in collections.items():
            # Metabase leaves "none" out of the graph: a missing entry is "none".
            if current.get(str(collection_id), "none") != level:
                patch.setdefault(str(group_id), {})[str(collection_id)] = level
    return patch


# ---- Table and field metadata (BR-5) ----

@dataclass
class MetadataPlan:
    tables: list[tuple[int, dict]] = field(default_factory=list)
    fields: list[tuple[int, dict]] = field(default_factory=list)   # foreign keys last
    skips: list[Skip] = field(default_factory=list)
    columns: dict[str, dict[str, int]] = field(default_factory=dict)  # table -> column -> field id
    table_ids: dict[str, int] = field(default_factory=dict)

    def is_empty(self) -> bool:
        return not (self.tables or self.fields)


def index_metadata(metadata: dict, schema: str) -> tuple[dict[str, int], dict[str, dict[str, dict]]]:
    tables = [t for t in metadata.get("tables") or [] if (t.get("schema") or "") == schema and t.get("active", True)]
    return {t["name"]: t["id"] for t in tables}, {t["name"]: {f["name"]: f for f in t.get("fields") or []} for t in tables}


def missing_from_metadata(metadata: dict, schema: str, tables: list[DesiredTable], fields: list[DesiredField]) -> bool:
    table_ids, columns = index_metadata(metadata, schema)
    return any(t.table not in table_ids for t in tables) or any(f.column not in columns.get(f.table, {}) for f in fields)


def plan_metadata(metadata: dict, schema: str, tables: list[DesiredTable], fields: list[DesiredField]) -> MetadataPlan:
    plan = MetadataPlan()
    table_ids, columns = index_metadata(metadata, schema)
    plan.table_ids = table_ids
    plan.columns = {name: {column: f["id"] for column, f in found.items()} for name, found in columns.items()}
    by_id = {t["id"]: t for t in metadata.get("tables") or []}
    for desired in tables:
        if desired.table not in table_ids:
            plan.skips.append(Skip(desired.table, f"table not found in Metabase (schema {schema}); synced later"))
            continue
        if (by_id[table_ids[desired.table]].get("description") or "") != desired.description:
            plan.tables.append((table_ids[desired.table], {"description": desired.description or None}))
    keys: list[tuple[int, dict]] = []
    for desired in fields:
        current = columns.get(desired.table, {}).get(desired.column)
        if current is None:
            if desired.table in table_ids:
                plan.skips.append(Skip(f"{desired.table}.{desired.column}", "column not found in Metabase"))
            continue
        body: dict[str, Any] = {}
        if (current.get("display_name") or "") != desired.display_name:
            body["display_name"] = desired.display_name
        if (current.get("description") or "") != desired.description:
            body["description"] = desired.description or None
        if current.get("visibility_type") != desired.visibility:
            body["visibility_type"] = desired.visibility
        target_id = None
        if desired.fk_target is not None:
            target_id = plan.columns.get(desired.fk_target[0], {}).get(desired.fk_target[1])
            if target_id is None:
                plan.skips.append(Skip(f"{desired.table}.{desired.column}", "foreign key target not found in Metabase"))
        if desired.semantic_type == "type/PK" and current.get("semantic_type") != "type/PK":
            body["semantic_type"] = "type/PK"
        if desired.semantic_type == "type/FK" and target_id is not None and (
                current.get("semantic_type") != "type/FK" or current.get("fk_target_field_id") != target_id):
            keys.append((current["id"], {"semantic_type": "type/FK", "fk_target_field_id": target_id}))
        if body:
            plan.fields.append((current["id"], body))
    plan.fields += keys  # FK targets last (BR-8.4)
    return plan


# ---- Metric cards (BR-7) ----

def card_body(name: str, description: str, database_id: int, table_id: int, aggregation: Any, collection_id: int) -> dict:
    return {
        "name": name,
        "description": description or None,
        "type": "metric",
        "display": "scalar",
        "collection_id": collection_id,
        "visualization_settings": {},
        "dataset_query": {"database": database_id, "type": "query", "query": {"source-table": table_id, "aggregation": [aggregation]}},
    }


def fingerprint(body: dict) -> str:
    """What the sync last sent: Metabase may normalise the stored query, so changes are judged
    against this, not against what Metabase returns."""
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


@dataclass
class MetricPlan:
    create: list[str] = field(default_factory=list)
    update: list[tuple[str, int]] = field(default_factory=list)
    archive: list[tuple[str, int]] = field(default_factory=list)
    forget: list[str] = field(default_factory=list)

    def is_empty(self) -> bool:
        return not (self.create or self.update or self.archive or self.forget)


def plan_metrics(desired: dict[str, str], known: dict[str, dict], live_cards: set[int], archive_allowed: bool) -> MetricPlan:
    """``desired``: metric key -> fingerprint. ``known``: metric key -> {"id", "fingerprint"} from the
    state. A card that has gone is recreated; cards the state doesn't know are never touched.
    Without ``archive_allowed`` (a model file is invalid or the copy failed) nothing is archived."""
    plan = MetricPlan()
    for key in sorted(desired):
        record = known.get(key)
        if record is None or record.get("id") not in live_cards:
            plan.create.append(key)
        elif record.get("fingerprint") != desired[key]:
            plan.update.append((key, record["id"]))
    for key in sorted(set(known) - set(desired)):
        if known[key].get("id") not in live_cards:
            plan.forget.append(key)
        elif archive_allowed:
            plan.archive.append((key, known[key]["id"]))
    return plan
