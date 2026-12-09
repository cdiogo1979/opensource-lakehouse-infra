"""A thin Metabase REST client authenticated with the platform API key (C2).

Each method is one call. A network error or a 5xx is retried once; errors name the
operation and the HTTP status, never a response body or the key.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import Any


class MetabaseError(RuntimeError):
    """Metabase refused one call; the cycle continues with independent actions."""


class MetabaseUnreachable(MetabaseError):
    """Metabase can't be reached; the cycle ends early."""


class MetabaseApi:
    def __init__(self, base_url: str, api_key: str, timeout: int = 60, retry_delay: float = 2.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout
        self.retry_delay = retry_delay

    def call(self, method: str, path: str, body: Any = None, operation: str = "") -> Any:
        operation = operation or f"{method} {path.split('?')[0]}"
        data = json.dumps(body).encode() if body is not None else None
        headers = {"X-API-Key": self.api_key, "Accept": "application/json"}
        if data is not None:
            headers["Content-Type"] = "application/json"
        for attempt in (1, 2):
            request = urllib.request.Request(self.base_url + path, data=data, method=method, headers=headers)
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    text = response.read()
                    return json.loads(text) if text else None
            except urllib.error.HTTPError as error:
                if error.code >= 500 and attempt == 1:
                    time.sleep(self.retry_delay)
                    continue
                raise MetabaseError(f"Metabase refused {operation} (HTTP {error.code})") from None
            except (urllib.error.URLError, OSError, TimeoutError):
                if attempt == 1:
                    time.sleep(self.retry_delay)
                    continue
                raise MetabaseUnreachable(f"Metabase is unreachable during: {operation}") from None
            except ValueError:
                return None
        raise MetabaseUnreachable(f"Metabase is unreachable during: {operation}")

    # Databases and metadata
    def databases(self) -> list[dict]:
        listing = self.call("GET", "/api/database", operation="list connections")
        return listing.get("data", []) if isinstance(listing, dict) else (listing or [])

    def metadata(self, database_id: int) -> dict:
        return self.call("GET", f"/api/database/{database_id}/metadata?include_hidden=true", operation=f"read metadata of connection {database_id}") or {}

    def sync_schema(self, database_id: int) -> None:
        self.call("POST", f"/api/database/{database_id}/sync_schema", operation=f"sync the schema of connection {database_id}")

    def update_table(self, table_id: int, body: dict) -> None:
        self.call("PUT", f"/api/table/{table_id}", body, operation=f"update table {table_id}")

    def update_field(self, field_id: int, body: dict) -> None:
        self.call("PUT", f"/api/field/{field_id}", body, operation=f"update field {field_id}")

    # Groups, users, memberships
    def groups(self) -> dict[str, int]:
        return {group["name"]: group["id"] for group in self.call("GET", "/api/permissions/group", operation="list groups") or []}

    def create_group(self, name: str) -> int:
        return self.call("POST", "/api/permissions/group", {"name": name}, operation=f"create group {name}")["id"]

    def users(self) -> list[dict]:
        listing = self.call("GET", "/api/user?status=active", operation="list users")
        return listing.get("data", []) if isinstance(listing, dict) else (listing or [])

    def memberships(self) -> dict[int, list[tuple[int, int]]]:
        raw = self.call("GET", "/api/permissions/membership", operation="list memberships") or {}
        return {int(user): [(m["membership_id"], m["group_id"]) for m in items] for user, items in raw.items()}

    def add_membership(self, user_id: int, group_id: int) -> None:
        self.call("POST", "/api/permissions/membership", {"user_id": user_id, "group_id": group_id}, operation=f"add user {user_id} to group {group_id}")

    def remove_membership(self, membership_id: int) -> None:
        self.call("DELETE", f"/api/permissions/membership/{membership_id}", operation=f"remove membership {membership_id}")

    def set_superuser(self, user_id: int, value: bool) -> None:
        self.call("PUT", f"/api/user/{user_id}", {"is_superuser": value}, operation=f"set admin of user {user_id}")

    # Permissions graphs
    def data_graph(self) -> dict:
        return self.call("GET", "/api/permissions/graph", operation="read data permissions")

    def put_data_graph(self, revision: int, groups: dict) -> None:
        self.call("PUT", "/api/permissions/graph", {"revision": revision, "groups": groups}, operation="update data permissions")

    def collection_graph(self) -> dict:
        return self.call("GET", "/api/collection/graph", operation="read collection permissions")

    def put_collection_graph(self, revision: int, groups: dict) -> None:
        self.call("PUT", "/api/collection/graph", {"revision": revision, "groups": groups}, operation="update collection permissions")

    # Collections and cards
    def collections(self) -> list[dict]:
        return self.call("GET", "/api/collection?archived=false", operation="list collections") or []

    def create_collection(self, name: str, parent_id: int | None) -> int:
        body = {"name": name, "parent_id": parent_id}
        return self.call("POST", "/api/collection", body, operation=f"create collection {name}")["id"]

    def card_ids(self) -> set[int]:
        return {card["id"] for card in self.call("GET", "/api/card?f=all", operation="list cards") or [] if not card.get("archived")}

    def create_card(self, body: dict) -> int:
        return self.call("POST", "/api/card", body, operation=f"create metric {body.get('name')}")["id"]

    def update_card(self, card_id: int, body: dict) -> None:
        self.call("PUT", f"/api/card/{card_id}", body, operation=f"update metric {card_id}")

    def archive_card(self, card_id: int) -> None:
        self.call("PUT", f"/api/card/{card_id}", {"archived": True}, operation=f"archive metric {card_id}")
