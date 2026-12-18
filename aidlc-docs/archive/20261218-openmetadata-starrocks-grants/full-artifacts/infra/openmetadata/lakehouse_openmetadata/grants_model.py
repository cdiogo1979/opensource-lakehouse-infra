"""Live StarRocks access grants as an OpenMetadata property (pure; intent 20261218-openmetadata-starrocks-grants).

StarRocks' ``sys.grants_to_roles`` / ``sys.grants_to_users`` list schema- and catalog-wide grants as
one row per existing object (trial GT-1), so no scope is shown (decision D-1): a table lists what each
grantee holds on it; a schema lists catalog and schema privileges and, per grantee, the table and MV
privileges with how many of the schema's objects they cover (BR-G3). Each row says whether the
product files explain it (``product``), the platform does (``platform``), or neither (``manual``).
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Iterable, Mapping

PROPERTY = "accessGrants"
PROPERTY_LABEL = "Access grants"
COLUMNS = ("Grantee", "Group or team", "Privileges", "Origin", "Grantable")
ORIGINS = ("product", "platform", "manual")
PRODUCT, PLATFORM, MANUAL = ORIGINS
METADATA_DATABASE = "information_schema"
BUILTIN_ROLES = frozenset({"root", "db_admin", "user_admin", "cluster_admin", "security_admin"})
# StarRocks object type -> catalog object kind it lands on (BR-G2).
OBJECT_KINDS = {"TABLE": "table", "VIEW": "view", "MATERIALIZED VIEW": "mv"}
KIND_WORDS = {"table": ("table", "tables"), "view": ("view", "views"), "mv": ("materialized view", "materialized views")}
# Wide forms StarRocks expands per object; a product-file grant in one of them covers the object (BR-G5.1).
_WIDE = {"table": "TABLES", "view": "VIEWS", "mv": "MATERIALIZED VIEWS"}
_SINGLE = {"table": "TABLE", "view": "VIEW", "mv": "MATERIALIZED VIEW"}


@dataclass(frozen=True)
class GrantRow:
    """One ``sys`` row: privileges of a role or user on one catalog, database or object."""

    grantee: str
    is_user: bool
    catalog: str
    database: str | None
    name: str | None
    object_type: str
    privileges: frozenset[str]
    grantable: bool
    via: str | None = None  # the role this was inherited from (BR-G4.3)

    @property
    def holder(self) -> str:
        return self.via or self.grantee


@dataclass(frozen=True)
class RoleEdge:
    parent: str
    child: str


@dataclass(frozen=True)
class CatalogObject:
    """A schema (``name`` None, kind ``schema``) or a table, view or MV in OpenMetadata."""

    catalog: str
    database: str
    name: str | None
    kind: str


@dataclass(frozen=True, order=True)
class AccessRow:
    order: int
    grantee: str
    group: str
    privileges: str
    origin: str
    grantable: str

    def as_cells(self) -> dict[str, str]:
        return dict(zip(COLUMNS, (self.grantee, self.group, self.privileges, self.origin, self.grantable)))


@dataclass(frozen=True)
class Grantees:
    """What the product files and the platform say about grantees (BR-G4, BR-G5)."""

    product_roles: frozenset[str]
    platform_roles: frozenset[str]
    platform_users: frozenset[str]
    labels: Mapping[str, str]


def _clean(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def user_name(grantee: str) -> str:
    """``'name'@'host'`` -> ``name``."""
    return grantee.split("@", 1)[0].strip().strip("'`\"")


def parse_grant_rows(rows: Iterable[Mapping[str, object]], is_user: bool) -> tuple[list[GrantRow], list[Mapping[str, object]]]:
    """``sys`` rows -> GrantRows; rows of an unknown form are returned apart (BR-G1.3)."""
    parsed: list[GrantRow] = []
    unparsed: list[Mapping[str, object]] = []
    for row in rows:
        grantee, catalog = _clean(row.get("GRANTEE")), _clean(row.get("OBJECT_CATALOG"))
        database, name = _clean(row.get("OBJECT_DATABASE")), _clean(row.get("OBJECT_NAME"))
        object_type = (_clean(row.get("OBJECT_TYPE")) or "").upper()
        privileges = frozenset(p.strip().upper() for p in str(row.get("PRIVILEGE_TYPE") or "").split(",") if p.strip())
        well_formed = grantee and catalog and privileges and (
            (object_type == "CATALOG" and database is None)
            or (object_type == "DATABASE" and database and name is None)
            or (object_type in OBJECT_KINDS and database and name)
        )
        if not well_formed:
            if object_type not in ("SYSTEM", "USER", "RESOURCE", "RESOURCE GROUP", "GLOBAL FUNCTION", "FUNCTION",
                                   "STORAGE VOLUME", "WAREHOUSE", "PIPE"):
                unparsed.append(row)
            continue
        if database == METADATA_DATABASE:
            continue  # never listed by 4.1.7; kept as a guard (BR-G3.3)
        grantee_name = user_name(grantee) if is_user else grantee
        parsed.append(GrantRow(grantee_name, is_user, catalog, database, name, object_type, privileges,
                               str(row.get("IS_GRANTABLE") or "").strip().upper() in ("YES", "TRUE", "1")))
    return parsed, unparsed


def parse_role_edges(rows: Iterable[Mapping[str, object]]) -> list[RoleEdge]:
    """Role-to-role edges only; role-to-user edges are people, never expanded (BR-G4.4)."""
    edges = []
    for row in rows:
        parent, child = _clean(row.get("FROM_ROLE")), _clean(row.get("TO_ROLE"))
        if parent and child and parent != child:
            edges.append(RoleEdge(parent, child))
    return edges


def inherited(rows: Iterable[GrantRow], edges: Iterable[RoleEdge]) -> list[GrantRow]:
    """For each role granted to another role (transitively, cycles cut), a ``via`` copy of its rows."""
    children: dict[str, set[str]] = defaultdict(set)
    for edge in edges:
        children[edge.parent].add(edge.child)
    by_role: dict[str, list[GrantRow]] = defaultdict(list)
    for row in rows:
        if not row.is_user and row.via is None:
            by_role[row.grantee].append(row)
    extra: list[GrantRow] = []
    for holder, held in by_role.items():
        seen, stack = {holder}, list(children.get(holder, ()))
        while stack:
            child = stack.pop()
            if child in seen:
                continue
            seen.add(child)
            stack.extend(children.get(child, ()))
            extra += [GrantRow(child, False, r.catalog, r.database, r.name, r.object_type, r.privileges, r.grantable, via=holder)
                      for r in held]
    return extra


def _forms(row: GrantRow) -> tuple[str, ...]:
    """The product-file grant objects that include this row's object (BR-G5.1)."""
    if row.object_type == "CATALOG":
        return ("CATALOG",)
    if row.object_type == "DATABASE":
        return (f"DATABASE {row.database}", "ALL DATABASES")
    kind = OBJECT_KINDS[row.object_type]
    return (f"{_SINGLE[kind]} {row.database}.{row.name}", f"ALL {_WIDE[kind]} IN DATABASE {row.database}",
            f"ALL {_WIDE[kind]} IN ALL DATABASES")


def covered(row: GrantRow, privilege: str, desired: frozenset[tuple[str, str, str, str]]) -> bool:
    return any((row.holder, p, row.catalog, form) in desired for form in _forms(row) for p in (privilege, "ALL"))


def classify(row: GrantRow, desired: frozenset[tuple[str, str, str, str]], grantees: Grantees) -> dict[str, frozenset[str]]:
    """Origin -> privileges of the row (BR-G5). The platform grants no role to another role, so
    inherited (``via``) rows are always ``manual``."""
    holder = row.holder
    if row.is_user:
        return {PLATFORM if holder in grantees.platform_users else MANUAL: row.privileges}
    if row.via is not None:
        return {MANUAL: row.privileges}
    if holder in BUILTIN_ROLES:
        return {PLATFORM: row.privileges}
    known = PRODUCT if holder in grantees.product_roles else PLATFORM if holder in grantees.platform_roles else None
    if known is None:
        return {MANUAL: row.privileges}
    split: dict[str, set[str]] = defaultdict(set)
    for privilege in row.privileges:
        split[known if covered(row, privilege, desired) else MANUAL].add(privilege)
    return {origin: frozenset(privileges) for origin, privileges in split.items()}


def _display(row: GrantRow) -> str:
    if row.is_user:
        return f"user '{row.grantee}'"
    return f"{row.grantee} via {row.via}" if row.via else row.grantee


def _row(row: GrantRow, privileges: Iterable[str], origin: str, grantees: Grantees, suffix: str = "") -> AccessRow:
    text = ", ".join(sorted(privileges)) + suffix
    return AccessRow(ORIGINS.index(origin), _display(row), grantees.labels.get(row.holder, ""), text, origin,
                     "yes" if row.grantable else "no")


def _object_rows(obj: CatalogObject, rows: Iterable[GrantRow], desired, grantees: Grantees) -> list[AccessRow]:
    out = []
    for row in rows:
        if (row.catalog, row.database, row.name) == (obj.catalog, obj.database, obj.name) and OBJECT_KINDS.get(row.object_type) == obj.kind:
            out += [_row(row, privileges, origin, grantees) for origin, privileges in classify(row, desired, grantees).items()]
    return out


def access_rows(obj: CatalogObject, rows: list[GrantRow], desired: frozenset[tuple[str, str, str, str]], grantees: Grantees,
                schema_objects: Iterable[CatalogObject] = ()) -> list[AccessRow]:
    """The property rows of one object (BR-G3, BR-G4, BR-G6.1): sorted, merged, privileges sorted."""
    if obj.kind != "schema":
        return _merge(_object_rows(obj, rows, desired, grantees))
    members = [o for o in schema_objects if o.kind != "schema" and (o.catalog, o.database) == (obj.catalog, obj.database)]
    out: list[AccessRow] = []
    in_schema = {r.grantee for r in rows if r.catalog == obj.catalog and r.database == obj.database}
    for row in rows:
        if row.catalog != obj.catalog:
            continue
        if row.object_type == "CATALOG" and row.grantee in in_schema:
            out += [_row(row, p, origin, grantees, f" (catalog {row.catalog})") for origin, p in classify(row, desired, grantees).items()]
        elif row.object_type == "DATABASE" and row.database == obj.database:
            out += [_row(row, p, origin, grantees) for origin, p in classify(row, desired, grantees).items()]
    # Table, view and MV privileges: count the schema's objects each grantee's row covers.
    counts: dict[tuple, int] = defaultdict(int)
    for member in members:
        for access in _merge(_object_rows(member, rows, desired, grantees)):
            counts[(access, member.kind)] += 1
    totals = {kind: sum(1 for m in members if m.kind == kind) for kind in KIND_WORDS}
    for (access, kind), count in counts.items():
        word = KIND_WORDS[kind][1 if totals[kind] != 1 else 0]
        cover = f"all {totals[kind]} {word}" if count == totals[kind] else f"{count} of {totals[kind]} {word}"
        out.append(AccessRow(access.order, access.grantee, access.group, f"{access.privileges} ({cover})", access.origin, access.grantable))
    return _merge(out)


def _merge(rows: Iterable[AccessRow]) -> list[AccessRow]:
    """One row per grantee, origin, group and grantable value; privileges united and sorted.
    Qualified schema rows (``... (all 18 tables)``, ``USAGE (catalog c)``) are kept as they are."""
    merged: dict[tuple, set[str]] = defaultdict(set)
    plain: set[AccessRow] = set()
    for row in rows:
        if "(" in row.privileges:  # qualified schema rows stay as they are
            plain.add(row)
            continue
        merged[(row.order, row.grantee, row.group, row.origin, row.grantable)].update(p.strip() for p in row.privileges.split(",") if p.strip())
    out = set(plain) | {AccessRow(order, grantee, group, ", ".join(sorted(privileges)), origin, grantable)
                        for (order, grantee, group, origin, grantable), privileges in merged.items()}
    return sorted(out)


def to_property(rows: Iterable[AccessRow]) -> dict:
    return {"columns": list(COLUMNS), "rows": [row.as_cells() for row in rows]}


def from_property(value: object) -> list[AccessRow]:
    """The stored value back as rows; anything unreadable reads as no rows (it will be rewritten)."""
    if not isinstance(value, Mapping) or not isinstance(value.get("rows"), list):
        return []
    rows = []
    for cells in value["rows"]:
        if not isinstance(cells, Mapping):
            return []
        text = [str(cells.get(column, "") or "").strip() for column in COLUMNS]
        origin = text[3] if text[3] in ORIGINS else MANUAL
        rows.append(AccessRow(ORIGINS.index(origin), text[0], text[1], text[2], text[3], text[4]))
    return sorted(rows)


def needs_patch(current: object, desired: list[AccessRow]) -> bool:
    """BR-G6.3: write only when the stored value differs (after normalising), or has no columns."""
    if not isinstance(current, Mapping) or list(current.get("columns") or []) != list(COLUMNS):
        return True
    return from_property(current) != sorted(desired)


def grantees_of(group_roles: Mapping[str, str], bi_roles: Iterable[str], platform_roles: Iterable[str],
                platform_users: Iterable[str], roles: Iterable[str]) -> Grantees:
    """Grantee classes and labels (BR-G4.1) from the StarRocks model of the product files.

    ``group_roles``: Keycloak group -> StarRocks role; ``bi_roles``: ``bi_<product>_<env>``;
    ``roles``: the product role names (owner, developer, analyst, writer).
    """
    role_names = tuple(roles)
    labels: dict[str, str] = {}
    product_roles: set[str] = set()
    platform = set(platform_roles) | BUILTIN_ROLES
    for group, role in group_roles.items():
        if role in platform:
            labels[role] = group
            continue
        product_roles.add(role)
        kind = group.rsplit("-", 1)[-1]
        team = group.removeprefix("role-") if kind in role_names and kind != "writer" else ""
        labels[role] = f"{group} / {team}" if team else group
    for role in bi_roles:
        product_roles.add(role)
        product, _, environment = role.removeprefix("bi_").rpartition("_")
        labels[role] = f"Metabase {product} {environment}" if product else f"Metabase {environment}"
    return Grantees(frozenset(product_roles), frozenset(platform), frozenset(platform_users), labels)
