"""Grants model (BR-G1 to BR-G6; PBT-02, -03, -07, -08): live StarRocks grants as an OpenMetadata property."""

from __future__ import annotations

import importlib.util
import sys

from hypothesis import given, settings, strategies as st

from om_strategies import ROOT, dp

from lakehouse_openmetadata import grants_model as gm

sys.path.insert(0, str(ROOT / "infra/starrocks"))
import starrocks_common as sr  # noqa: E402

_SPEC = importlib.util.spec_from_file_location("bootstrap_starrocks_grants", ROOT / "infra/starrocks/bootstrap-starrocks.py")
bootstrap = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = bootstrap
_SPEC.loader.exec_module(bootstrap)

PRODUCTS = [dp.load_product(ROOT / "data-products/default.yaml"), dp.load_product(ROOT / "data-products/audit.yaml")]
MODEL = sr.build_model(PRODUCTS)
DESIRED = frozenset((g.role, g.privilege, g.catalog, g.object) for g in bootstrap.role_grants(MODEL))
GRANTEES = gm.grantees_of(MODEL.group_roles, [u.role for u in MODEL.bi_users],
                          [sr.PLATFORM_ADMIN_ROLE, sr.OPENMETADATA_READER_ROLE, sr.OPENMETADATA_LINEAGE_ROLE, sr.OPENMETADATA_GRANTS_ROLE],
                          ["srv-auditloader", *(u.name for u in MODEL.bi_users), *(u.name for u in MODEL.openmetadata_users)], dp.ROLES)

TABLES = [gm.CatalogObject("lakehouse", "default_lh", name, "table") for name in ("tpch_nation", "tpch_region", "tpch_orders")]
MVS = [gm.CatalogObject("default_catalog", "default_lh", name, "mv") for name in ("mv_a", "mv_b")]
SCHEMA = gm.CatalogObject("lakehouse", "default_lh", None, "schema")
MV_SCHEMA = gm.CatalogObject("default_catalog", "default_lh", None, "schema")
OBJECTS = [*TABLES, *MVS, SCHEMA, MV_SCHEMA]


def sys_row(grantee, catalog, database, name, object_type, privileges, grantable="NO"):
    return {"GRANTEE": grantee, "OBJECT_CATALOG": catalog, "OBJECT_DATABASE": database, "OBJECT_NAME": name,
            "OBJECT_TYPE": object_type, "PRIVILEGE_TYPE": privileges, "IS_GRANTABLE": grantable}


ALL_PRIVILEGES = {"table": "DELETE, DROP, INSERT, SELECT, ALTER, EXPORT, UPDATE, REFRESH", "mv": "ALTER, REFRESH, DROP, SELECT",
                  "DATABASE": "CREATE TABLE, DROP, ALTER, CREATE VIEW, CREATE FUNCTION, CREATE MATERIALIZED VIEW, CREATE PIPE",
                  "CATALOG": "USAGE, CREATE DATABASE, DROP, ALTER"}


def expand(desired, objects):
    """What StarRocks lists for a set of grants: wide forms one row per existing object (trial GT-1)."""
    rows = []
    for role, privilege, catalog, form in sorted(desired):
        if form == "CATALOG":
            rows.append(sys_row(role, catalog, None, None, "CATALOG", ALL_PRIVILEGES["CATALOG"] if privilege == "ALL" else privilege))
            continue
        for obj in objects:
            if obj.catalog != catalog:
                continue
            if obj.kind == "schema" and form in (f"DATABASE {obj.database}", "ALL DATABASES"):
                rows.append(sys_row(role, catalog, obj.database, None, "DATABASE", ALL_PRIVILEGES["DATABASE"] if privilege == "ALL" else privilege))
            elif obj.kind in ("table", "mv"):
                wide = gm._WIDE[obj.kind]
                if form in (f"ALL {wide} IN DATABASE {obj.database}", f"ALL {wide} IN ALL DATABASES", f"{gm._SINGLE[obj.kind]} {obj.database}.{obj.name}"):
                    rows.append(sys_row(role, catalog, obj.database, obj.name, {"table": "TABLE", "mv": "MATERIALIZED VIEW"}[obj.kind],
                                        ALL_PRIVILEGES[obj.kind] if privilege == "ALL" else privilege))
    return rows


def parsed(rows):
    grants, unparsed = gm.parse_grant_rows(rows, is_user=False)
    assert not unparsed
    return grants


# ---- examples ------------------------------------------------------------------------------------
def test_an_analyst_reads_the_tables_from_the_product_file():
    rows = parsed(expand(DESIRED, OBJECTS))
    table = gm.access_rows(TABLES[0], rows, DESIRED, GRANTEES)
    analyst = [r for r in table if r.grantee == "role_default_analyst"]
    assert [(r.privileges, r.origin, r.group) for r in analyst] == [("SELECT", "product", "role-default-analyst / default-analyst")]
    writer = next(r for r in table if r.grantee == "role_default_writer")
    assert writer.group == "role-default-writer" and writer.privileges == "INSERT, SELECT"
    assert any(r.grantee == "role_platform_admin" and r.origin == "platform" for r in table)
    assert not any(r.grantee.startswith("role_audit_") for r in table)
    assert all(r.origin != "manual" for r in table)


def test_a_schema_counts_the_objects_its_grants_cover():
    rows = parsed(expand(DESIRED, OBJECTS))
    schema = gm.access_rows(SCHEMA, rows, DESIRED, GRANTEES, OBJECTS)
    analyst = {r.privileges for r in schema if r.grantee == "role_default_analyst"}
    assert analyst == {"SELECT (all 3 tables)", "USAGE (catalog lakehouse)"}
    owner = {r.privileges for r in schema if r.grantee == "role_default_owner"}
    assert "ALTER, CREATE FUNCTION, CREATE MATERIALIZED VIEW, CREATE PIPE, CREATE TABLE, CREATE VIEW, DROP" in owner
    # Another product's role holds USAGE on the shared catalog but nothing here: not listed.
    assert not any(r.grantee.startswith("role_audit_") for r in schema)


def test_a_hand_made_grant_is_manual_and_covers_part_of_the_schema():
    extra = sys_row("role_default_analyst", "lakehouse", "default_lh", "tpch_nation", "TABLE", "INSERT")
    stranger = sys_row("adhoc_role", "lakehouse", "default_lh", "tpch_nation", "TABLE", "SELECT")
    rows = parsed([*expand(DESIRED, OBJECTS), extra, stranger])
    table = gm.access_rows(TABLES[0], rows, DESIRED, GRANTEES)
    assert [(r.grantee, r.privileges) for r in table if r.origin == "manual"] == [("adhoc_role", "SELECT"), ("role_default_analyst", "INSERT")]
    schema = gm.access_rows(SCHEMA, rows, DESIRED, GRANTEES, OBJECTS)
    assert ("role_default_analyst", "INSERT (1 of 3 tables)", "manual") in {(r.grantee, r.privileges, r.origin) for r in schema}


def test_users_metabase_roles_and_unknown_forms():
    users, unparsed = gm.parse_grant_rows([sys_row("'srv-auditloader'@'%'", "default_catalog", "starrocks_audit_db__", "starrocks_audit_tbl__", "TABLE", "INSERT"),
                                           sys_row("'someone'@'%'", "lakehouse", "default_lh", "tpch_nation", "TABLE", "SELECT"),
                                           sys_row("x", "lakehouse", "default_lh", None, "TABLE", "SELECT"),
                                           sys_row("x", None, None, None, "SYSTEM", "GRANT")], is_user=True)
    assert [u.grantee for u in users] == ["srv-auditloader", "someone"] and len(unparsed) == 1
    table = gm.access_rows(TABLES[0], users, DESIRED, GRANTEES)
    assert [(r.grantee, r.origin) for r in table] == [("user 'someone'", "manual")]
    assert GRANTEES.labels["bi_default_prod"] == "Metabase default prod"
    bi = gm.access_rows(TABLES[0], parsed(expand(DESIRED, OBJECTS)), DESIRED, GRANTEES)
    assert ("bi_default_prod", "product") in {(r.grantee, r.origin) for r in bi}


def test_inherited_rows_are_manual_and_cycles_end():
    rows = parsed([sys_row("role_default_analyst", "lakehouse", "default_lh", "tpch_nation", "TABLE", "SELECT")])
    edges = gm.parse_role_edges([{"FROM_ROLE": "role_default_analyst", "TO_ROLE": "team_x", "TO_USER": None},
                                 {"FROM_ROLE": "team_x", "TO_ROLE": "role_default_analyst", "TO_USER": None},
                                 {"FROM_ROLE": "role_default_analyst", "TO_ROLE": None, "TO_USER": "'peter'@'%'"}])
    extra = gm.inherited(rows, edges)
    assert [(r.grantee, r.via) for r in extra] == [("team_x", "role_default_analyst")]
    table = gm.access_rows(TABLES[0], rows + extra, DESIRED, GRANTEES)
    assert ("team_x via role_default_analyst", "manual") in {(r.grantee, r.origin) for r in table}


def test_property_shape_and_patch_decision():
    rows = gm.access_rows(TABLES[0], parsed(expand(DESIRED, OBJECTS)), DESIRED, GRANTEES)
    value = gm.to_property(rows)
    assert value["columns"] == list(gm.COLUMNS) and len(value["rows"]) == len(rows)
    assert not gm.needs_patch(value, rows)
    assert gm.needs_patch(None, rows) and gm.needs_patch({"columns": ["x"], "rows": []}, [])
    assert gm.needs_patch(value, []) and not gm.needs_patch(gm.to_property([]), [])


# ---- properties (PBT-03, PBT-07) -----------------------------------------------------------------
roles = st.sampled_from(["role_default_analyst", "role_default_owner", "bi_default_prod", "role_platform_admin", "adhoc_role", "db_admin"])
objects = st.sampled_from(TABLES + MVS)
privileges = st.lists(st.sampled_from(["SELECT", "INSERT", "ALTER", "DROP", "REFRESH", "DELETE"]), min_size=1, max_size=3, unique=True)


@st.composite
def grant_rows(draw):
    rows = []
    for _ in range(draw(st.integers(0, 8))):
        obj = draw(objects)
        rows.append(sys_row(draw(roles), obj.catalog, obj.database, obj.name, "TABLE" if obj.kind == "table" else "MATERIALIZED VIEW",
                            ", ".join(draw(privileges)), draw(st.sampled_from(["NO", "YES"]))))
    return rows


@settings(max_examples=150)
@given(grant_rows(), st.randoms(use_true_random=False))
def test_rows_are_sorted_unique_and_independent_of_input_order(rows, rnd):
    grants = parsed(rows)
    shuffled = list(grants)
    rnd.shuffle(shuffled)
    for obj in [*TABLES, *MVS]:
        out = gm.access_rows(obj, grants, DESIRED, GRANTEES)
        assert out == sorted(set(out))
        assert out == gm.access_rows(obj, shuffled, DESIRED, GRANTEES)
    for schema in (SCHEMA, MV_SCHEMA):
        assert gm.access_rows(schema, grants, DESIRED, GRANTEES, OBJECTS) == gm.access_rows(schema, shuffled, DESIRED, GRANTEES, OBJECTS)


@settings(max_examples=150)
@given(grant_rows())
def test_rows_land_only_on_their_own_object(rows):
    grants = parsed(rows)
    for obj in [*TABLES, *MVS]:
        mine = {(g.grantee, p) for g in grants if (g.catalog, g.database, g.name) == (obj.catalog, obj.database, obj.name) for p in g.privileges}
        shown = {(r.grantee, p.strip()) for r in gm.access_rows(obj, grants, DESIRED, GRANTEES) for p in r.privileges.split(",")}
        assert shown == mine


@settings(max_examples=150)
@given(st.sampled_from(sorted(DESIRED)))
def test_the_product_files_grants_alone_give_no_manual_row(_):
    rows = parsed(expand(DESIRED, OBJECTS))
    for obj in OBJECTS:
        assert all(r.origin != "manual" for r in gm.access_rows(obj, rows, DESIRED, GRANTEES, OBJECTS))


@settings(max_examples=100)
@given(st.sampled_from(TABLES), st.sampled_from(["role_default_analyst", "role_default_writer", "bi_default_prod"]))
def test_one_extra_privilege_adds_exactly_one_manual_row(obj, role):
    base = parsed(expand(DESIRED, OBJECTS))
    before = gm.access_rows(obj, base, DESIRED, GRANTEES)
    held = {p for r in base if r.grantee == role and r.name == obj.name for p in r.privileges}
    extra = next(p for p in ("DELETE", "DROP", "ALTER", "INSERT", "UPDATE") if p not in held)
    after = gm.access_rows(obj, base + parsed([sys_row(role, obj.catalog, obj.database, obj.name, "TABLE", extra)]), DESIRED, GRANTEES)
    added = set(after) - set(before)
    assert len(after) == len(before) + 1 and [(r.grantee, r.privileges, r.origin) for r in added] == [(role, extra, "manual")]


@settings(max_examples=100)
@given(st.lists(st.sampled_from(TABLES), unique=True), st.sampled_from(["SELECT", "INSERT"]))
def test_schema_coverage_counts_the_objects_holding_the_privilege(holders, privilege):
    rows = parsed([sys_row("adhoc_role", t.catalog, t.database, t.name, "TABLE", privilege) for t in holders])
    schema = gm.access_rows(SCHEMA, rows, DESIRED, GRANTEES, OBJECTS)
    if not holders:
        assert schema == []
    else:
        cover = "all 3 tables" if len(holders) == 3 else f"{len(holders)} of 3 tables"
        assert [r.privileges for r in schema] == [f"{privilege} ({cover})"]


@settings(max_examples=150)
@given(st.lists(st.tuples(st.sampled_from("abcd"), st.sampled_from("abcd")), max_size=8))
def test_inheritance_terminates_and_only_passes_held_privileges(pairs):
    edges = gm.parse_role_edges({"FROM_ROLE": a, "TO_ROLE": b} for a, b in pairs)
    rows = parsed([sys_row("a", "lakehouse", "default_lh", "tpch_nation", "TABLE", "SELECT")])
    extra = gm.inherited(rows, edges)
    assert all(r.via == "a" and r.privileges == frozenset({"SELECT"}) and r.grantee != "a" for r in extra)
    assert len({r.grantee for r in extra}) == len(extra)


@settings(max_examples=150)
@given(grant_rows())
def test_property_round_trip_and_second_run_writes_nothing(rows):
    grants = parsed(rows)
    for obj in [*TABLES, SCHEMA]:
        out = gm.access_rows(obj, grants, DESIRED, GRANTEES, OBJECTS)
        assert gm.from_property(gm.to_property(out)) == out
        assert not gm.needs_patch(gm.to_property(out), out)

