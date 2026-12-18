"""Which StarRocks tables the profiler and the sampler read this run (BR-2.6).

A table is profiled and sampled again only when it may have changed: it was written after its
latest profile, it has never been profiled, or its latest profile is older than
``FULL_REFRESH_DAYS`` (a weekly pass that also catches writes this check can't see).

Last write: the newest Iceberg snapshot of a product table (``<table>$snapshots``), and the last
finished refresh of an MV (``information_schema.materialized_views``). StarRocks reports both
as ages in seconds (``TIMESTAMPDIFF`` against its own ``NOW()``), so no time zone is involved.
Last profile: ``tableProfile/latest`` in OpenMetadata.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

FULL_REFRESH_DAYS = 7
DAY_SECONDS = 86_400


@dataclass(frozen=True)
class TableState:
    fqn: str
    written_age: float | None   # seconds since the last write; None: unknown or never written
    profile_age: float | None   # seconds since the latest profile; None: never profiled


def needs_profile(state: TableState, full_refresh_days: int = FULL_REFRESH_DAYS) -> bool:
    if state.profile_age is None or state.profile_age > full_refresh_days * DAY_SECONDS:
        return True
    return state.written_age is not None and state.written_age < state.profile_age


def select(states) -> list[str]:
    return sorted(s.fqn for s in states if needs_profile(s))


# Reads ---------------------------------------------------------------------------------------
def _quote(name: str) -> str:
    return "`" + name.replace("`", "``") + "`"


def written_ages(cursor, catalog: str, schemas: list[str], tables: dict[str, list[str]], mv_catalog: str) -> dict[tuple[str, str], float | None]:
    """(schema, table) -> seconds since the last write, for the given tables of one catalog."""
    ages: dict[tuple[str, str], float | None] = {}
    if catalog == mv_catalog:
        placeholders = ", ".join(["%s"] * len(schemas))
        cursor.execute(
            "SELECT TABLE_SCHEMA, TABLE_NAME, TIMESTAMPDIFF(SECOND, LAST_REFRESH_FINISHED_TIME, NOW()) "
            f"FROM {_quote(mv_catalog)}.information_schema.materialized_views WHERE TABLE_SCHEMA IN ({placeholders})",
            schemas)
        for schema, table, age in cursor.fetchall():
            ages[(schema, table)] = None if age is None else float(age)
    for schema in schemas:
        for table in tables.get(schema, []):
            if (schema, table) in ages:
                continue
            try:
                cursor.execute(
                    "SELECT TIMESTAMPDIFF(SECOND, MAX(committed_at), NOW()) "
                    f"FROM {_quote(catalog)}.{_quote(schema)}.{_quote(table + '$snapshots')}")
                row = cursor.fetchone()
                ages[(schema, table)] = None if not row or row[0] is None else float(row[0])
            except Exception:  # not an Iceberg table, or no snapshots table: decide by the profile age
                ages[(schema, table)] = None
    return ages


def profile_age(om, fqn: str, now_ms: float) -> float | None:
    from .om_client import quote_fqn

    table = om.get_or_none(f"/v1/tables/{quote_fqn(fqn)}/tableProfile/latest")
    stamp = ((table or {}).get("profile") or {}).get("timestamp")
    return None if stamp is None else max(0.0, (now_ms - float(stamp)) / 1000)


def tables_to_profile(om, cursor, service: str, scope: dict[str, list[str]], mv_catalog: str) -> dict[str, list[str]]:
    """StarRocks catalog -> the FQNs of the tables to profile and sample this run."""
    now_ms = time.time() * 1000
    selected: dict[str, list[str]] = {}
    for catalog, schemas in scope.items():
        tables: dict[str, list[str]] = {}
        for entity in om.list_all("/v1/tables", service=service, database=f"{service}.{catalog}"):
            schema = (entity.get("databaseSchema") or {}).get("name")
            if schema in schemas:
                tables.setdefault(schema, []).append(entity["name"])
        ages = written_ages(cursor, catalog, schemas, tables, mv_catalog)
        states = [TableState(f"{service}.{catalog}.{schema}.{table}", ages.get((schema, table)), profile_age(om, f"{service}.{catalog}.{schema}.{table}", now_ms))
                  for schema, names in tables.items() for table in names]
        selected[catalog] = select(states)
    return selected
