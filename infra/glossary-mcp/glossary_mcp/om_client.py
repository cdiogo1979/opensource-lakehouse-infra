"""OpenMetadata REST as the caller (standard library only).

The token is the caller's (FR-2): passed in per request, held in memory, never logged. Errors
carry the method, the path without its query, and the status only.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request


class OpenMetadataError(Exception):
    def __init__(self, method: str, path: str, status: int | None, reason: str = "") -> None:
        self.status = status
        self.path = path.split("?")[0]
        super().__init__(f"OpenMetadata {method} {self.path} failed ({status or reason or 'no response'})")


def quote(fqn: str) -> str:
    return urllib.parse.quote(fqn, safe="")


class Client:
    def __init__(self, base_url: str, token: str, timeout: float = 30.0) -> None:
        self.base = base_url.rstrip("/")  # http://openmetadata:8585/api
        self._token = token
        self.timeout = timeout
        self.calls: list[tuple[str, int]] = []  # (path without query, status) for the log line

    def __repr__(self) -> str:
        return f"Client({self.base!r}, <token>)"

    def request(self, method: str, path: str, body: object | None = None, *, query: dict | None = None, patch: bool = False) -> object:
        url = self.base + path + ("?" + urllib.parse.urlencode(query, doseq=True) if query else "")
        data = None if body is None else json.dumps(body).encode()
        headers = {"Authorization": f"Bearer {self._token}", "Accept": "application/json"}
        if data is not None:
            headers["Content-Type"] = "application/json-patch+json" if patch else "application/json"
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data, headers, method=method), timeout=self.timeout) as response:
                raw = response.read()
                self.calls.append((path.split("?")[0], response.status))
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as error:
            self.calls.append((path.split("?")[0], error.code))
            raise OpenMetadataError(method, path, error.code) from None
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as error:
            raise OpenMetadataError(method, path, None, type(error).__name__) from None

    def get(self, path: str, **query) -> dict:
        return self.request("GET", path, query=query or None)  # type: ignore[return-value]

    def get_or_none(self, path: str, **query) -> dict | None:
        try:
            return self.get(path, **query)
        except OpenMetadataError as error:
            if error.status == 404:
                return None
            raise

    def patch(self, path: str, operations: list[dict]) -> object:
        return self.request("PATCH", path, operations, patch=True)

    def list_all(self, path: str, page_size: int = 200, **query) -> list[dict]:
        items: list[dict] = []
        after = None
        while True:
            params = dict(query, limit=page_size)
            if after:
                params["after"] = after
            page = self.get(path, **params)
            items.extend(page.get("data", []))
            after = (page.get("paging") or {}).get("after")
            if not after:
                return items
