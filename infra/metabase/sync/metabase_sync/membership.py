"""Metabase memberships from Keycloak groups (BR-3, pure).

A Metabase user is matched to a Keycloak user by email, case-insensitive. Matched users get
exactly the managed groups their Keycloak groups derive; users without a match (the
break-glass admin, for example) are left alone. Memberships of unmanaged groups are never
changed. Users created by LDAP sign-in are Metabase admins exactly when they are in
role-platform-admin.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .access import PLATFORM_ADMIN_GROUP, GroupAccess


@dataclass(frozen=True)
class MetabaseUser:
    id: int
    email: str
    is_superuser: bool
    ldap: bool


@dataclass
class MembershipPlan:
    add: list[tuple[int, int]] = field(default_factory=list)       # (user id, group id)
    remove: list[tuple[int, int, int]] = field(default_factory=list)  # (membership id, user id, group id)
    superuser: list[tuple[int, bool]] = field(default_factory=list)

    def is_empty(self) -> bool:
        return not (self.add or self.remove or self.superuser)


def plan(users: list[MetabaseUser], keycloak: dict[str, set[str]], groups: tuple[GroupAccess, ...], group_ids: dict[str, int],
         memberships: dict[int, list[tuple[int, int]]]) -> MembershipPlan:
    """``keycloak``: lower-case email -> Keycloak groups. ``memberships``: user id -> [(membership id, group id)].
    ``group_ids``: Metabase group name -> id, for the managed groups that exist."""
    result = MembershipPlan()
    managed = {group_ids[group.name]: group for group in groups if group.name in group_ids}
    for user in sorted(users, key=lambda u: u.id):
        kc_groups = keycloak.get(user.email.lower())
        if kc_groups is None:
            continue
        desired = {gid for gid, group in managed.items() if group.keycloak_group in kc_groups}
        current = {gid: mid for mid, gid in memberships.get(user.id, []) if gid in managed}
        result.add += [(user.id, gid) for gid in sorted(desired - set(current))]
        result.remove += [(current[gid], user.id, gid) for gid in sorted(set(current) - desired)]
        if user.ldap:
            admin = PLATFORM_ADMIN_GROUP in kc_groups
            if admin != user.is_superuser:
                result.superuser.append((user.id, admin))
    return result
