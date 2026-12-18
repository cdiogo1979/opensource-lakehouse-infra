"""Which tables the profiler and the sampler read (BR-2.6): examples and properties."""

from hypothesis import given, strategies as st

from lakehouse_openmetadata import freshness
from lakehouse_openmetadata.freshness import DAY_SECONDS, TableState, needs_profile

ages = st.none() | st.floats(min_value=0, max_value=60 * DAY_SECONDS, allow_nan=False)


def test_examples():
    assert needs_profile(TableState("t", written_age=60, profile_age=3600))          # written after the profile
    assert not needs_profile(TableState("t", written_age=7200, profile_age=3600))    # written before it
    assert needs_profile(TableState("t", written_age=None, profile_age=None))         # never profiled
    assert not needs_profile(TableState("t", written_age=None, profile_age=3600))     # write time unknown, recent profile
    assert needs_profile(TableState("t", written_age=None, profile_age=8 * DAY_SECONDS))  # weekly pass


@given(ages, ages)
def test_never_profiled_or_stale_profiles_are_always_read(written, profiled):
    state = TableState("t", written, profiled)
    if profiled is None or profiled > freshness.FULL_REFRESH_DAYS * DAY_SECONDS:
        assert needs_profile(state)
    elif written is None or written >= profiled:
        assert not needs_profile(state)
    else:
        assert needs_profile(state)


class FakeCursor:
    def __init__(self, mvs, snapshots):
        self.mvs, self.snapshots, self.result = mvs, snapshots, []

    def execute(self, sql, args=None):
        if "materialized_views" in sql:
            self.result = [row for row in self.mvs if row[0] in args]
        else:
            table = sql.rsplit("`.`", 1)[1].rstrip("`").removesuffix("$snapshots")
            if table not in self.snapshots:
                raise RuntimeError("not an Iceberg table")
            self.result = [(self.snapshots[table],)]

    def fetchall(self):
        return self.result

    def fetchone(self):
        return self.result[0] if self.result else None


class FakeOM:
    def __init__(self, tables, profiles):
        self.tables, self.profiles = tables, profiles

    def list_all(self, path, **query):
        return [t for t in self.tables if t["fullyQualifiedName"].startswith(query["database"] + ".")]

    def get_or_none(self, path):
        fqn = path.split("/")[3].replace("%2E", ".")
        stamp = self.profiles.get(fqn)
        return None if stamp is None else {"profile": {"timestamp": stamp}}


def _table(fqn):
    service, catalog, schema, name = fqn.split(".")
    return {"fullyQualifiedName": fqn, "name": name, "databaseSchema": {"name": schema}}


def test_tables_to_profile(monkeypatch):
    now = 1_000_000_000_000.0
    monkeypatch.setattr(freshness.time, "time", lambda: now / 1000)
    fqns = ["s.lake.p_lh.fresh", "s.lake.p_lh.old", "s.lake.p_lh.never", "s.lake.other_lh.ignored", "s.default_catalog.p_lh.mv"]
    om = FakeOM([_table(f) for f in fqns], {
        "s.lake.p_lh.fresh": now - 3_600_000,   # profiled an hour ago
        "s.lake.p_lh.old": now - 3_600_000,
        "s.default_catalog.p_lh.mv": now - 3_600_000,
    })
    cursor = FakeCursor(mvs=[("p_lh", "mv", 60)], snapshots={"fresh": 7200, "old": 60})
    selected = freshness.tables_to_profile(om, cursor, "s", {"lake": ["p_lh"], "default_catalog": ["p_lh"]}, "default_catalog")
    assert selected == {"lake": ["s.lake.p_lh.never", "s.lake.p_lh.old"], "default_catalog": ["s.default_catalog.p_lh.mv"]}
