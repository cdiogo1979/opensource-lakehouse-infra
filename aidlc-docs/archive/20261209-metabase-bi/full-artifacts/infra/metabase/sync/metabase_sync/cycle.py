"""One sync cycle (BR-8.4 order) and the sync state (BR-7.2, BR-8.6, BR-9).

  1. groups; 2. collections and permissions; 3. memberships; 4. schema re-sync and wait;
  5. table metadata; 6. field metadata (foreign keys last); 7. metrics.
"""

from __future__ import annotations

import json
import os
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from semantic_models_mcp.catalog import load_catalog
from semantic_models_mcp.fetch import ModelStore
from semantic_models_mcp.models import load_models
from semantic_models_mcp.rewrite import rewrite_value

from . import access as access_module
from . import mapping, membership, metric_compiler, planner
from .apply import Recorder
from .keycloak_groups import KeycloakError
from .metabase_api import MetabaseApi, MetabaseUnreachable

ALL_USERS = "All Users"
SCHEMA_WAIT_SECONDS = 120


# ---- State ----

def load_state(path: Path) -> dict:
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    state.setdefault("cards", {})
    state.setdefault("collections", {})
    return state


def save_state(path: Path, state: dict) -> None:
    """Atomic: a temporary file renamed over the old one (BR-8.6)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=".state.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(state, stream, indent=2, sort_keys=True)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


# ---- Model copies ----

class ModelCopies:
    """The products' semantic_models/ per environment branch, kept across cycles."""

    def __init__(self, cache_dir: Path) -> None:
        self.cache_dir = cache_dir
        self.store: ModelStore | None = None
        self.sources_key: tuple | None = None
        self.sources: dict[tuple[str, str], Any] = {}

    def refresh(self, sources: list) -> None:
        key = tuple((s.key, s.url, s.branch) for s in sources)
        if key != self.sources_key:
            self.store, self.sources_key = ModelStore(sources, self.cache_dir), key
        self.sources = {(s.product, s.environment): s for s in sources}
        self.store.refresh_all()

    def copy(self, product: str, environment: str) -> tuple[list[tuple[str, str, dict]], list[tuple[str, str]], str | None]:
        """(models rewritten to the environment, invalid files, error). An unloaded copy falls back
        to the last good checkout on disk, so a failed fetch keeps the last models."""
        source = self.sources.get((product, environment))
        if source is None or self.store is None:
            return [], [], "the product has no repository"
        state = next(s for s in self.store.states(environment) if s.source.product == product)
        models, invalid, error = state.models, state.invalid, state.last_error
        if not state.loaded:
            checkout = self.cache_dir / product / environment
            if not (checkout / "semantic_models").is_dir():
                return [], [], error or "models not fetched yet"
            models, invalid = load_models(product, checkout)
        rewritten = [(m.name, m.path, rewrite_value(m.document, source.mapping)) for m in models]
        return rewritten, invalid, error


# ---- The cycle ----

def _iso(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp, timezone.utc).isoformat(timespec="seconds")


def run_cycle(api: MetabaseApi, keycloak, data_products, products_dir: Path, copies: ModelCopies, state_file: Path,
              sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.time) -> dict:
    started = clock()
    record = Recorder()
    state = load_state(state_file)
    aborted = False
    try:
        products = data_products.load_all(products_dir)
        matrix = access_module.derive(products)
        _cycle(api, keycloak, products_dir, data_products, matrix, copies, state, record, sleep, clock)
    except MetabaseUnreachable as error:
        record.errors.append(str(error))
        aborted = True
    except data_products.ProductError as error:
        record.errors.append(f"the data product files are invalid: {error}")
        aborted = True
    state["last_cycle"] = {
        "started": _iso(started), "finished": _iso(clock()), "result": record.result(aborted),
        "connections": record.counts, "skips": record.skips, "skipped_total": record.skipped_total, "errors": record.errors,
    }
    save_state(state_file, state)
    return state["last_cycle"]


def _cycle(api, keycloak, products_dir, data_products, matrix, copies, state, record: Recorder, sleep, clock) -> None:
    databases = {db["name"]: db["id"] for db in api.databases() if db.get("engine") == "starrocks"}
    connections = [c for c in matrix.connections if c.name in databases]
    for missing in sorted({c.name for c in matrix.connections} - set(databases)):
        record.errors.append(f"{missing}: connection missing; run scripts/lakehouse.sh start-metabase")
    database_ids = {c.name: databases[c.name] for c in connections}

    # 1. Groups
    group_ids = api.groups()
    for name in planner.missing_groups(matrix, group_ids):
        ok, created = record.attempt("groups", api.create_group, name, counter="created")
        if ok:
            group_ids[name] = created
    if ALL_USERS not in group_ids:
        record.errors.append("groups: Metabase's All Users group is missing")
        return

    # 2. Collections and permissions
    collection_ids = _collections(api, matrix, state, record)
    graph = api.data_graph()
    patch = planner.data_permissions_patch(graph, planner.desired_data_permissions(matrix, group_ids, database_ids, group_ids[ALL_USERS]))
    if patch:
        record.attempt("permissions", api.put_data_graph, graph["revision"], patch, counter="updated")
    graph = api.collection_graph()
    patch = planner.collection_permissions_patch(
        graph, planner.desired_collection_permissions(matrix, group_ids, group_ids[ALL_USERS], collection_ids))
    if patch:
        record.attempt("permissions", api.put_collection_graph, graph["revision"], patch, counter="updated")

    # 3. Memberships
    _memberships(api, keycloak, matrix, group_ids, record)

    # 4-7. Models, per connection
    copies.refresh(list(load_catalog(products_dir, data_products).sources))
    deadline = clock() + SCHEMA_WAIT_SECONDS
    for connection in connections:
        _models(api, connection, database_ids[connection.name], collection_ids.get(f"metrics:{connection.name}"), copies, state,
                record, sleep, clock, deadline)


def _collections(api, matrix, state, record: Recorder) -> dict[str, int]:
    known: dict[str, int] = state["collections"]
    existing = api.collections()
    ids: dict[str, int] = {}
    for spec in planner.desired_collections(matrix):
        lookup = {**known, **ids}
        found = planner.resolve_collection(spec, lookup, existing)
        if found is None:
            parent = ids.get(spec.parent) if spec.parent else None
            if spec.parent and parent is None:
                continue  # the parent failed; tried again next cycle
            ok, found = record.attempt("collections", api.create_collection, spec.name, parent, counter="created")
            if not ok:
                continue
        ids[spec.key] = found
    state["collections"] = {**known, **ids}
    return ids


def _memberships(api, keycloak, matrix, group_ids, record: Recorder) -> None:
    wanted = [group.keycloak_group for group in matrix.groups] + [access_module.PLATFORM_ADMIN_GROUP]
    try:
        members = keycloak.memberships(wanted)
    except KeycloakError as error:
        record.errors.append(f"memberships: {error}; memberships unchanged")
        return
    users = [membership.MetabaseUser(u["id"], u.get("email") or "", bool(u.get("is_superuser")), u.get("sso_source") == "ldap")
             for u in api.users()]
    plan = membership.plan(users, members, matrix.groups, group_ids, api.memberships())
    for user_id, group_id in plan.add:
        record.attempt("memberships", api.add_membership, user_id, group_id, counter="created")
    for membership_id, _user, _group in plan.remove:
        record.attempt("memberships", api.remove_membership, membership_id, counter="archived")
    for user_id, value in plan.superuser:
        record.attempt("memberships", api.set_superuser, user_id, value, counter="updated")


def _models(api, connection, database_id: int, collection_id: int | None, copies: ModelCopies, state, record: Recorder,
            sleep, clock, deadline: float) -> None:
    scope = connection.name
    models, invalid, error = copies.copy(connection.product, connection.environment)
    if error:
        record.errors.append(f"{scope}: model copy: {error}")
    record.skip(scope, [mapping.Skip(path, f"invalid model file: {reason}") for path, reason in invalid])
    plan = mapping.map_models(models, connection)
    record.skip(scope, plan.skips)
    if not models:
        return

    # 4. Schema re-sync when a desired table or column is missing, then wait (bounded).
    ok, metadata = record.attempt(scope, api.metadata, database_id)
    if not ok:
        return
    if planner.missing_from_metadata(metadata, connection.database, plan.tables, plan.fields):
        record.attempt(scope, api.sync_schema, database_id)
        while clock() < deadline:
            sleep(5)
            ok, metadata = record.attempt(scope, api.metadata, database_id)
            if not ok:
                return
            if not planner.missing_from_metadata(metadata, connection.database, plan.tables, plan.fields):
                break

    # 5-6. Table and field metadata (FK targets last).
    meta = planner.plan_metadata(metadata, connection.database, plan.tables, plan.fields)
    record.skip(scope, meta.skips)
    for table_id, body in meta.tables:
        record.attempt(scope, api.update_table, table_id, body, counter="updated")
    for field_id, body in meta.fields:
        record.attempt(scope, api.update_field, field_id, body, counter="updated")

    # 7. Metrics.
    if collection_id is None:
        record.errors.append(f"{scope}: metrics collection missing; metrics unchanged")
        return
    bodies: dict[str, dict] = {}
    for spec in plan.metrics:
        table_id = meta.table_ids.get(spec.table)
        if table_id is None:
            record.skip(scope, [mapping.Skip(spec.key, f"table {spec.table} not found in Metabase")])
            continue
        try:
            aggregation = metric_compiler.compile_metric(spec.sql, meta.columns.get(spec.table, {}))
        except metric_compiler.CompileError as problem:
            record.skip(scope, [mapping.Skip(spec.key, f"metric not translatable: {problem}")])
            continue
        bodies[spec.key] = planner.card_body(spec.name, spec.description, database_id, table_id, aggregation, collection_id)
    known: dict[str, dict] = state["cards"].setdefault(scope, {})
    live = api.card_ids()
    archive_allowed = not invalid and not error
    metrics = planner.plan_metrics({key: planner.fingerprint(body) for key, body in bodies.items()}, known, live, archive_allowed)
    for key in metrics.create:
        ok, card_id = record.attempt(scope, api.create_card, bodies[key], counter="created")
        if ok:
            known[key] = {"id": card_id, "fingerprint": planner.fingerprint(bodies[key])}
    for key, card_id in metrics.update:
        ok, _ = record.attempt(scope, api.update_card, card_id, bodies[key], counter="updated")
        if ok:
            known[key] = {"id": card_id, "fingerprint": planner.fingerprint(bodies[key])}
    for key, card_id in metrics.archive:
        ok, _ = record.attempt(scope, api.archive_card, card_id, counter="archived")
        if ok:
            known.pop(key, None)
    for key in metrics.forget:
        known.pop(key, None)
