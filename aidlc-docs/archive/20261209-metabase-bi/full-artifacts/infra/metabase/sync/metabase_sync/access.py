"""Access derivation (BR-1, pure): product access levels -> Metabase groups and connections.

A group ``<product>-<role>`` may query ``<product> (<env>)`` exactly when the product file
gives that role ``read``, ``write`` or ``manage`` on that environment. Writers are service
identities and get no group; a group that may query nothing is not managed. Nothing else
widens a group's connections (invariant, PBT-03).
"""

from __future__ import annotations

from dataclasses import dataclass

# Metabase connects to the prod and UAT copies, never dev (BR-10, BI_ENVIRONMENTS).
ENVIRONMENTS = ("prod", "uat")
QUERY_LEVELS = frozenset({"read", "write", "manage"})
PERSON_ROLES = ("owner", "developer", "analyst")
PLATFORM_ADMIN_GROUP = "role-platform-admin"


@dataclass(frozen=True)
class ConnectionRef:
    product: str
    environment: str
    catalog: str
    database: str

    @property
    def name(self) -> str:
        return f"{self.product} ({self.environment})"


@dataclass(frozen=True)
class GroupAccess:
    name: str            # Metabase group, <product>-<role>
    product: str
    keycloak_group: str  # role-<product>-<role>
    connections: frozenset[str]


@dataclass(frozen=True)
class AccessMatrix:
    connections: tuple[ConnectionRef, ...]
    groups: tuple[GroupAccess, ...]

    def group(self, name: str) -> GroupAccess | None:
        return next((group for group in self.groups if group.name == name), None)


def derive(products) -> AccessMatrix:
    connections = tuple(
        ConnectionRef(product.name, env.key, env.catalog, env.namespace)
        for product in products
        for env in product.environments
        if env.key in ENVIRONMENTS
    )
    groups = []
    for product in products:
        for role in PERSON_ROLES:
            allowed = frozenset(
                f"{product.name} ({env.key})"
                for env in product.environments
                if env.key in ENVIRONMENTS and product.access[role][env.key] in QUERY_LEVELS
            )
            if allowed:
                groups.append(GroupAccess(f"{product.name}-{role}", product.name, product.groups[role], allowed))
    return AccessMatrix(connections, tuple(groups))
