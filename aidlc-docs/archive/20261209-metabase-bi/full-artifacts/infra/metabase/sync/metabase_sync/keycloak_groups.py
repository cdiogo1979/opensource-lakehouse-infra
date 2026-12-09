"""Members of the product groups and of role-platform-admin, read with the metabase-sync
service account (view-users, query-groups; C5)."""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request

PAGE = 500


class KeycloakError(RuntimeError):
    pass


class KeycloakGroups:
    def __init__(self, base_url: str, realm: str, client_id: str, client_secret: str, timeout: int = 30) -> None:
        self.base_url = base_url.rstrip("/")
        self.realm = realm
        self.client_id = client_id
        self.client_secret = client_secret
        self.timeout = timeout

    def _call(self, url: str, token: str | None = None, data: bytes | None = None, operation: str = "") -> object:
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers), timeout=self.timeout) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            raise KeycloakError(f"Keycloak refused {operation} (HTTP {error.code})") from None
        except (urllib.error.URLError, OSError, ValueError):
            raise KeycloakError(f"Keycloak is unreachable during: {operation}") from None

    def token(self) -> str:
        form = urllib.parse.urlencode({"grant_type": "client_credentials", "client_id": self.client_id, "client_secret": self.client_secret}).encode()
        result = self._call(f"{self.base_url}/realms/{self.realm}/protocol/openid-connect/token", data=form, operation="service account login")
        token = result.get("access_token") if isinstance(result, dict) else None
        if not token:
            raise KeycloakError("Keycloak returned no token for the service account")
        return token

    def memberships(self, groups: list[str]) -> dict[str, set[str]]:
        """Lower-case email -> the given groups the user belongs to. A group missing from
        Keycloak (a product being removed) counts as empty; disabled users are left out."""
        token = self.token()
        admin = f"{self.base_url}/admin/realms/{self.realm}"
        result: dict[str, set[str]] = {}
        for group in groups:
            found = self._call(f"{admin}/groups?" + urllib.parse.urlencode({"search": group, "exact": "true"}), token, operation=f"find group {group}")
            matches = [item for item in found or [] if item.get("name") == group]
            if not matches:
                continue
            first = 0
            while True:
                page = self._call(f"{admin}/groups/{matches[0]['id']}/members?first={first}&max={PAGE}", token, operation=f"list members of {group}") or []
                for user in page:
                    if user.get("enabled", True) and user.get("email"):
                        result.setdefault(user["email"].lower(), set()).add(group)
                if len(page) < PAGE:
                    break
                first += PAGE
        return result
