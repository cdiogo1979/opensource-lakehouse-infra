"""A small OpenMetadata REST client (standard library only).

Used by the access sync, the lineage publish (inside the ingestion image) and the bootstrap
(on the host). The token is held in memory and never logged; error messages carry the method,
the path without its query, and the status only.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request


class OpenMetadataError(Exception):
    def __init__(self, method: str, path: str, status: int | None, reason: str = "") -> None:
        self.status = status
        super().__init__(f"OpenMetadata {method} {path.split('?')[0]} failed ({status or reason or 'no response'})")


class OpenMetadata:
    def __init__(self, base_url: str, token: str, timeout: float = 60.0) -> None:
        self.base = base_url.rstrip("/")  # http://openmetadata:8585/api
        self._token = token
        self.timeout = timeout

    def __repr__(self) -> str:
        return f"OpenMetadata({self.base!r}, <token>)"

    def request(self, method: str, path: str, body: object | None = None, *, query: dict | None = None,
                patch: bool = False, expected: tuple[int, ...] = (200, 201), retries: int = 2) -> object:
        url = self.base + path + ("?" + urllib.parse.urlencode(query, doseq=True) if query else "")
        data = None if body is None else json.dumps(body).encode()
        headers = {"Authorization": f"Bearer {self._token}", "Accept": "application/json"}
        if data is not None:
            headers["Content-Type"] = "application/json-patch+json" if patch else "application/json"
        for attempt in range(retries + 1):
            try:
                with urllib.request.urlopen(urllib.request.Request(url, data, headers, method=method), timeout=self.timeout) as response:
                    raw = response.read()
                    if response.status not in expected:
                        raise OpenMetadataError(method, path, response.status)
                    return json.loads(raw) if raw else None
            except urllib.error.HTTPError as error:
                if error.code in expected:
                    raw = error.read()
                    return json.loads(raw) if raw else None
                if error.code in (502, 503, 504) and attempt < retries:
                    time.sleep(2 * (attempt + 1))
                    continue
                raise OpenMetadataError(method, path, error.code) from None
            except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
                if attempt < retries:
                    time.sleep(2 * (attempt + 1))
                    continue
                raise OpenMetadataError(method, path, None, type(error).__name__) from None
        raise OpenMetadataError(method, path, None)

    # Convenience wrappers --------------------------------------------------------------
    def get(self, path: str, **query) -> object:
        return self.request("GET", path, query=query or None)

    def get_or_none(self, path: str, **query) -> dict | None:
        try:
            return self.request("GET", path, query=query or None)  # type: ignore[return-value]
        except OpenMetadataError as error:
            if error.status == 404:
                return None
            raise

    def put(self, path: str, body: object) -> object:
        return self.request("PUT", path, body)

    def patch(self, path: str, operations: list[dict]) -> object:
        if not operations:
            return None
        return self.request("PATCH", path, operations, patch=True)

    def delete(self, path: str, **query) -> None:
        self.request("DELETE", path, query=query or None, expected=(200, 204))

    def list_all(self, path: str, page_size: int = 500, **query) -> list[dict]:
        """Every entity of a paged list endpoint (``after`` cursor)."""
        items: list[dict] = []
        after = None
        while True:
            params = dict(query, limit=page_size)
            if after:
                params["after"] = after
            page = self.request("GET", path, query=params)
            items.extend(page.get("data", []))  # type: ignore[union-attr]
            after = (page.get("paging") or {}).get("after")  # type: ignore[union-attr]
            if not after:
                return items


def quote_fqn(fqn: str) -> str:
    """A fully qualified name in a URL path (``/tables/name/<fqn>``)."""
    return urllib.parse.quote(fqn, safe="")
