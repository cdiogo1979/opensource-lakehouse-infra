"""Sync planning (BR-2, BR-7, BR-8): managed objects only (PBT-03), and planning converges (PBT-04)."""

from hypothesis import given, strategies as st

from sync_strategies import access, mapping, planner, products

ALL_USERS = 1


def stored_data(entry):
    """What Metabase keeps: it leaves the default create-queries ("no") out of the graph."""
    return {key: value for key, value in entry.items() if not (key == "create-queries" and value == "no")}


def stored_collections(entries):
    """What Metabase keeps: it leaves "none" out of the collection graph."""
    return {key: value for key, value in entries.items() if value != "none"}


def matrix_and_ids(items):
    matrix = access.derive(items)
    group_ids = {group.name: 100 + i for i, group in enumerate(matrix.groups)}
    database_ids = {c.name: 10 + i for i, c in enumerate(matrix.connections)}
    return matrix, group_ids, database_ids


@given(products, st.dictionaries(st.sampled_from(["1", "100", "101", "999"]),
                                 st.dictionaries(st.sampled_from(["10", "11", "12", "77"]),
                                                 st.fixed_dictionaries({"create-queries": st.sampled_from(["no", planner.QUERY]),
                                                                        "view-data": st.sampled_from(["unrestricted", "legacy-no-self-service"])}))))
def test_data_permissions_touch_managed_entries_only_and_converge(items, groups):
    matrix, group_ids, database_ids = matrix_and_ids(items)
    desired = planner.desired_data_permissions(matrix, group_ids, database_ids, ALL_USERS)
    graph = {"revision": 1, "groups": groups}
    patch = planner.data_permissions_patch(graph, desired)
    managed_groups = {str(ALL_USERS)} | {str(i) for i in group_ids.values()}
    assert set(patch) <= managed_groups
    assert all(set(entries) <= {str(i) for i in database_ids.values()} for entries in patch.values())
    for group in matrix.groups:  # a group may query exactly its connections
        for name, db in database_ids.items():
            assert desired[group_ids[group.name]][db] == (planner.QUERY if name in group.connections else "no")
    assert all(level == "no" for level in desired[ALL_USERS].values())
    after = {g: dict(e) for g, e in groups.items()}
    for g, entries in patch.items():
        after.setdefault(g, {}).update({db: stored_data(entry) for db, entry in entries.items()})
    assert planner.data_permissions_patch({"revision": 2, "groups": after}, desired) == {}


@given(products)
def test_collection_permissions_follow_access_and_converge(items):
    matrix, group_ids, _ = matrix_and_ids(items)
    specs = planner.desired_collections(matrix)
    collection_ids = {spec.key: 500 + i for i, spec in enumerate(specs)}
    desired = planner.desired_collection_permissions(matrix, group_ids, ALL_USERS, collection_ids)
    assert all(level == "none" for level in desired[ALL_USERS].values())
    for group in matrix.groups:
        for key, cid in collection_ids.items():
            kind, _, target = key.partition(":")
            level = desired[group_ids[group.name]][cid]
            if kind == "product":
                assert level == ("write" if target == group.product else "none")
            else:
                assert level == ("read" if target in group.connections else "none")
    graph = {"revision": 1, "groups": {"1": {"root": "none", "999": "write"}}}
    patch = planner.collection_permissions_patch(graph, desired)
    assert "999" not in {c for entries in patch.values() for c in entries}
    for g, entries in patch.items():
        current = {**graph["groups"].get(g, {}), **entries}
        graph["groups"][g] = stored_collections(current)
    assert planner.collection_permissions_patch(graph, desired) == {}


def test_collections_are_resolved_from_state_then_adopted_by_name():
    spec = planner.CollectionSpec("metrics:default (prod)", "prod metrics", "product:default")
    collections = [{"id": 7, "name": "prod metrics", "location": "/5/"}, {"id": 8, "name": "prod metrics", "location": "/"}]
    assert planner.resolve_collection(spec, {"metrics:default (prod)": 7}, collections) == 7
    assert planner.resolve_collection(spec, {"product:default": 5}, collections) == 7
    assert planner.resolve_collection(spec, {"product:default": 6}, collections) is None
    assert planner.resolve_collection(spec, {"metrics:default (prod)": 9, "product:default": 5}, collections) == 7


def test_metadata_plan_updates_changed_fields_with_foreign_keys_last():
    metadata = {"tables": [
        {"id": 1, "name": "orders", "schema": "default_lh", "description": None,
         "fields": [{"id": 11, "name": "o_key", "display_name": "O Key", "semantic_type": None, "visibility_type": "normal"}]},
        {"id": 2, "name": "lines", "schema": "default_lh", "description": "Lines",
         "fields": [{"id": 21, "name": "l_key", "display_name": "Order", "description": None, "semantic_type": None, "visibility_type": "normal"},
                    {"id": 22, "name": "l_note", "display_name": "Note", "description": None, "visibility_type": "normal"}]},
        {"id": 3, "name": "orders", "schema": "other_lh", "fields": []},
    ]}
    tables = [mapping.DesiredTable("orders", "Orders."), mapping.DesiredTable("lines", "Lines"), mapping.DesiredTable("gone", "")]
    fields = [mapping.DesiredField("orders", "o_key", "Order key", "", "type/PK", None, "normal"),
              mapping.DesiredField("lines", "l_key", "Order", "", "type/FK", ("orders", "o_key"), "normal"),
              mapping.DesiredField("lines", "l_note", "Note", "", None, None, "details-only"),
              mapping.DesiredField("lines", "l_missing", "Missing", "", None, None, "normal")]
    plan = planner.plan_metadata(metadata, "default_lh", tables, fields)
    assert plan.tables == [(1, {"description": "Orders."})]
    assert plan.fields == [(11, {"display_name": "Order key", "semantic_type": "type/PK"}), (22, {"visibility_type": "details-only"}),
                           (21, {"semantic_type": "type/FK", "fk_target_field_id": 11})]
    assert {s.key for s in plan.skips} == {"gone", "lines.l_missing"}
    assert plan.columns["orders"] == {"o_key": 11}


@given(st.dictionaries(st.sampled_from(["a", "b", "c", "d"]), st.sampled_from(["f1", "f2"])),
       # The state maps each card to one metric: card IDs are unique.
       st.lists(st.tuples(st.sampled_from(["a", "b", "c", "d", "e"]), st.integers(1, 6), st.sampled_from(["f1", "f2"])),
                unique_by=(lambda t: t[0], lambda t: t[1])).map(lambda rows: {k: {"id": i, "fingerprint": f} for k, i, f in rows}),
       st.sets(st.integers(1, 6)), st.booleans())
def test_metric_plan_converges_and_never_touches_unknown_cards(desired, known, live, archive_allowed):
    plan = planner.plan_metrics(desired, known, live, archive_allowed)
    known_ids = {record["id"] for record in known.values()}
    assert {card for _, card in plan.update + plan.archive} <= known_ids & live
    if not archive_allowed:
        assert plan.archive == []
    # Apply: new cards get fresh IDs.
    after, live_after, next_id = dict(known), set(live), 100
    for key in plan.create:
        after[key] = {"id": next_id, "fingerprint": desired[key]}
        live_after.add(next_id)
        next_id += 1
    for key, card in plan.update:
        after[key] = {"id": card, "fingerprint": desired[key]}
    for key, card in plan.archive:
        after.pop(key)
        live_after.discard(card)
    for key in plan.forget:
        after.pop(key)
    again = planner.plan_metrics(desired, after, live_after, archive_allowed)
    assert not again.create and not again.update and not again.forget
    assert again.archive == ([] if archive_allowed else again.archive)
