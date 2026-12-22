"""The MCP server itself: tools listed, sign-in required, Host guard (C4). Needs the ``mcp``
package, so it skips outside the image; scripts/verify/glossary-mcp-tests.sh runs it there."""

from __future__ import annotations

import asyncio
import json
import socket
import threading
import time
import urllib.error
import urllib.request

import pytest

pytest.importorskip("mcp")
uvicorn = pytest.importorskip("uvicorn")

from glossary_strategies import ROOT  # noqa: E402,F401  (path setup)
from glossary_mcp import catalog, server as gm_server, service  # noqa: E402

TOOLS = {"table_overview", "validate_table", "validate_product", "check_entity", "compare_profiles", "propagation_candidates",
         "plan_changes", "plan_refresh_descriptions", "plan_copy_to_uat", "verify_changes", "score", "work_queue",
         "term_impact", "delete_unused_term"}


@pytest.fixture(scope="module")
def running(request):
    from mcp.server.transport_security import TransportSecuritySettings

    original = service.whoami
    service.whoami = lambda client: catalog.Caller("maria-owner", frozenset({"default-owner"})) if client._token == "good" else \
        (_ for _ in ()).throw(gm_server.OpenMetadataError("GET", "/v1/users/loggedInUser", 401))
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    srv = gm_server.build_server("http://127.0.0.1:9/api", "http://localhost:8585/mcp", "http://glossary-mcp:8000/mcp", 2)
    app = srv.streamable_http_app(transport_security=TransportSecuritySettings(
        enable_dns_rebinding_protection=True, allowed_hosts=[f"127.0.0.1:{port}"], allowed_origins=[]))
    uv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=uv.run, daemon=True)
    thread.start()
    for _ in range(50):
        if uv.started:
            break
        time.sleep(0.1)
    yield srv, port
    uv.should_exit = True
    thread.join(5)
    service.whoami = original


def post(port: int, body: dict, token: str | None = None, host: str | None = None, session: str | None = None):
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if host:
        headers["Host"] = host
    if session:
        headers["Mcp-Session-Id"] = session
    request = urllib.request.Request(f"http://127.0.0.1:{port}/mcp", json.dumps(body).encode(), headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, dict(response.headers), response.read().decode()
    except urllib.error.HTTPError as error:
        return error.code, dict(error.headers), error.read().decode()


INIT = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "test", "version": "0"}}}


def test_all_tools_are_listed():
    srv = gm_server.build_server("http://127.0.0.1:9/api", "http://localhost:8585/mcp", "http://glossary-mcp:8000/mcp", 2)
    assert {t.name for t in asyncio.run(srv.list_tools())} == TOOLS


def test_sign_in_is_required_and_points_to_openmetadata(running):
    _, port = running
    status, headers, _ = post(port, INIT)
    assert status == 401
    challenge = {k.lower(): v for k, v in headers.items()}["www-authenticate"]
    assert "resource_metadata=" in challenge
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/.well-known/oauth-protected-resource/mcp", timeout=5) as response:
        document = json.loads(response.read())
    assert document["authorization_servers"] == ["http://localhost:8585/mcp"] and document["resource"] == "http://glossary-mcp:8000/mcp"
    assert post(port, INIT, token="bad")[0] == 401


def test_a_valid_token_lists_the_tools(running):
    _, port = running
    status, headers, _ = post(port, INIT, token="good")
    assert status == 200
    session = {k.lower(): v for k, v in headers.items()}.get("mcp-session-id")
    post(port, {"jsonrpc": "2.0", "method": "notifications/initialized"}, token="good", session=session)
    status, _, body = post(port, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, token="good", session=session)
    payload = json.loads(next(line[5:] for line in body.splitlines() if line.startswith("data:")) if "data:" in body else body)
    assert status == 200 and {t["name"] for t in payload["result"]["tools"]} == TOOLS


def test_other_host_headers_are_refused(running):
    _, port = running
    assert post(port, INIT, token="good", host="evil.example:8000")[0] in (400, 421)
