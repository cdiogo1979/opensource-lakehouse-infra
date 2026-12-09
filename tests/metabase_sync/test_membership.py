"""Memberships from Keycloak groups (BR-3): unmanaged groups and unmatched users are untouched (PBT-03)."""

from hypothesis import given, strategies as st

from sync_strategies import access, membership

GROUPS = (
    access.GroupAccess("default-owner", "default", "role-default-owner", frozenset({"default (prod)"})),
    access.GroupAccess("default-analyst", "default", "role-default-analyst", frozenset({"default (prod)"})),
)
IDS = {"default-owner": 10, "default-analyst": 11, "All Users": 1, "custom": 50}
KC = ["role-default-owner", "role-default-analyst", "role-platform-admin", "role-other"]


def test_adds_removes_and_admins():
    users = [membership.MetabaseUser(1, "Joe@lakehouse.local", False, True), membership.MetabaseUser(2, "metabase-admin@lakehouse.local", True, False)]
    keycloak = {"joe@lakehouse.local": {"role-default-owner", "role-platform-admin"}}
    current = {1: [(100, 11), (101, 1), (102, 50)], 2: [(200, 10)]}
    plan = membership.plan(users, keycloak, GROUPS, IDS, current)
    assert plan.add == [(1, 10)] and plan.remove == [(100, 1, 11)] and plan.superuser == [(1, True)]


@given(st.lists(st.tuples(st.integers(1, 6), st.sampled_from(["a@x", "b@x", "c@x"]), st.booleans(), st.booleans()),
                unique_by=lambda u: u[0], max_size=5),
       st.dictionaries(st.sampled_from(["a@x", "b@x"]), st.sets(st.sampled_from(KC))),
       st.dictionaries(st.integers(1, 6), st.lists(st.sampled_from([1, 10, 11, 50]), unique=True)))
def test_plan_touches_only_managed_groups_of_matched_users_and_converges(raw_users, keycloak, raw_memberships):
    users = [membership.MetabaseUser(*u) for u in raw_users]
    current = {user: [(user * 1000 + gid, gid) for gid in gids] for user, gids in raw_memberships.items()}
    plan = membership.plan(users, keycloak, GROUPS, IDS, current)
    matched = {u.id for u in users if u.email in keycloak}
    assert all(user in matched and gid in (10, 11) for user, gid in plan.add)
    assert all(user in matched and gid in (10, 11) for _, user, gid in plan.remove)
    assert all(next(u for u in users if u.id == uid).ldap for uid, _ in plan.superuser)
    # Apply, then plan again: nothing left.
    after = {user: [m for m in items if m[0] not in {r[0] for r in plan.remove}] for user, items in current.items()}
    for user, gid in plan.add:
        after.setdefault(user, []).append((-1, gid))
    users_after = [membership.MetabaseUser(u.id, u.email, dict(plan.superuser).get(u.id, u.is_superuser), u.ldap) for u in users]
    assert membership.plan(users_after, keycloak, GROUPS, IDS, after).is_empty()
