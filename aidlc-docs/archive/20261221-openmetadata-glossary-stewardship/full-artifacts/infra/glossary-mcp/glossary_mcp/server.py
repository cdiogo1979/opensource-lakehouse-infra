"""MCP server (Streamable HTTP): the platform's glossary rules as tools (C4), read-only but one.

Every call runs as the person in the chat: LibreChat sends their OpenMetadata MCP OAuth token,
which OpenMetadata accepts on its REST API (unit 2 trial, 2026-12-21). The server checks the
token with OpenMetadata, passes it on unchanged and never stores or logs it. It never writes, except
``delete_unused_term`` (BR-24, BR-32): the hard delete of a term nothing depends on, as the person,
after their approval, because OpenMetadata's MCP server has no delete (T-8).
Without a valid token it answers 401 and points to OpenMetadata as the authorization server.

Settings (environment variables):
  GLOSSARY_MCP_OPENMETADATA_URL      OpenMetadata's API, default http://openmetadata:8585/api
  GLOSSARY_MCP_AUTHORIZATION_SERVER  the OAuth issuer OpenMetadata advertises, default http://localhost:8585/mcp
  GLOSSARY_MCP_RESOURCE_URL          this server's URL as LibreChat calls it, default http://glossary-mcp:8000/mcp
  GLOSSARY_MCP_ALLOWED_HOSTS         Host headers accepted, comma-separated, default glossary-mcp:8000
  GLOSSARY_MCP_TIMEOUT_SECONDS       per OpenMetadata request, default 30
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import time

from . import service
from .om_client import Client, OpenMetadataError

LOGGER = logging.getLogger("glossary_mcp")
TOKEN_CACHE_SECONDS = 60

INSTRUCTIONS = (
    "The lakehouse glossary rules, as tools that run as you. Results are JSON with result, unknowns "
    "(what could not be read or decided) and notes. Tools do not write: plan_changes returns the exact calls to run, in "
    "order, after the owner approves the preview (OpenMetadata MCP create_entity and patch_entity, and for a delete "
    "this server's delete_unused_term, its only write); then call verify_changes with the same change set. Before "
    "changing an existing term call term_impact. Names are OpenMetadata fully qualified names; environments are prod and uat."
)


class OpenMetadataTokenVerifier:
    """A token is valid when OpenMetadata says whose it is (cached briefly by its hash, never by value)."""

    def __init__(self, base_url: str, timeout: float) -> None:
        self.base_url, self.timeout = base_url, timeout
        self._cache: dict[str, tuple[float, object]] = {}

    async def verify_token(self, token: str):
        import anyio
        from mcp.server.auth.provider import AccessToken

        key = hashlib.sha256(token.encode()).hexdigest()
        cached = self._cache.get(key)
        if cached and cached[0] > time.monotonic():
            return cached[1]
        try:
            caller = await anyio.to_thread.run_sync(service.whoami, Client(self.base_url, token, self.timeout))
        except OpenMetadataError as failure:
            LOGGER.info("token check: OpenMetadata answered %s", failure.status)
            return None
        access = AccessToken(token=token, client_id="openmetadata", scopes=[], subject=caller.name,
                             claims={"teams": sorted(caller.teams)})
        self._cache = {k: v for k, v in self._cache.items() if v[0] > time.monotonic()}
        self._cache[key] = (time.monotonic() + TOKEN_CACHE_SECONDS, access)
        return access


def build_server(base_url: str, issuer: str, resource: str, timeout: float):
    import anyio
    from mcp.server.auth.middleware.auth_context import get_access_token
    from mcp.server.auth.settings import AuthSettings
    from mcp.server.mcpserver import MCPServer
    from starlette.requests import Request
    from starlette.responses import JSONResponse

    server = MCPServer(name="lakehouse-glossary", instructions=INSTRUCTIONS, token_verifier=OpenMetadataTokenVerifier(base_url, timeout),
                       auth=AuthSettings(issuer_url=issuer, resource_server_url=resource, validate_token_resource=False))

    async def call(name: str, tool, *args) -> str:
        access = get_access_token()
        if access is None:  # the bearer middleware refuses first; kept as a guard
            return json.dumps({"result": {"error": "sign in to OpenMetadata first"}, "unknowns": [], "notes": []})
        client = Client(base_url, access.token, timeout)
        started = time.monotonic()
        result = await anyio.to_thread.run_sync(lambda: service.run(client, tool, *args))
        statuses = sorted({status for _, status in client.calls})
        LOGGER.info("tool=%s user=%s ms=%d openmetadata_calls=%d statuses=%s", name, access.subject,
                    (time.monotonic() - started) * 1000, len(client.calls), statuses)
        return json.dumps(result, default=str)

    @server.tool(description="One table's onboarding (layer with a proposal, lifecycle Active, EOL or Obsolete, description, onboarded "
                             "and what is missing), its columns with their term, status (NotRelevant, Obsolete) and profile summary, "
                             "the table's entity term and its coverage. Start every table here: onboard it first when onboarded is false.")
    async def table_overview(table: str) -> str:
        return await call("table_overview", service.table_overview, table)

    @server.tool(description="Check one table against the glossary rules GR-3 to GR-6: one term or status per column, descriptions "
                             "equal to their term's, no two live columns with one term, the entity term holding.")
    async def validate_table(table: str) -> str:
        return await call("validate_table", service.validate_table, table)

    @server.tool(description="validate_table for every table of a product in one environment (prod or uat). Retired tables (lifecycle EOL or Obsolete) are left out and named in notes unless include_retired is true; set it only when the owner asks about them.")
    async def validate_product(product: str, environment: str = "prod", include_retired: bool = False) -> str:
        return await call("validate_product", service.validate_product, product, environment, include_retired)

    @server.tool(description="Whether a table can be mapped to an entity term (GR-6): identifier columns present, unique in the "
                             "profiled sample, not a rollup. Verdict holds, likely or fails, with the evidence.")
    async def check_entity(table: str, entity_term: str) -> str:
        return await call("check_entity", service.check_entity, table, entity_term)

    @server.tool(description="Compare two columns' profiles (column FQNs, upstream first): same, derivative or undecided, with evidence.")
    async def compare_profiles(column_a: str, column_b: str) -> str:
        return await call("compare_profiles", service.compare_profiles, column_a, column_b)

    @server.tool(description="Propagation proposals over column lineage from a table's mapped columns (direction up, down or both; "
                             "depth 1 to 3): same term for identity or plain renames, a new derived term for transformations, "
                             "conflicts, and columns with several upstream columns. Other products' tables are reported only. "
                             "Targets in retired tables (EOL, Obsolete) are left out unless include_retired is true (only when the owner asks).")
    async def propagation_candidates(table: str, direction: str = "both", depth: int = 1, include_retired: bool = False) -> str:
        return await call("propagation_candidates", service.propagation_candidates, table, direction, depth, include_retired)

    @server.tool(description="Turn proposed changes into a change set: the OpenMetadata MCP calls to run in order, with before and after "
                             "per item, blocking findings and a digest. Each change has 'kind': create_term (glossary, name, description, "
                             "term_type, parent, synonyms, relations [{type, term}], core_of, default_aggregation, formula, allowed_values), "
                             "update_term (term and the fields to change), relate_terms (term, type, other), deprecate_term (term, "
                             "replaced_by), map_column (table, column, term), unmap_column (table, column), set_column_status (table, column, "
                             "status NotRelevant with reason, or Obsolete), set_table_entity (table, term), set_table_layer (table, layer "
                             "Bronze, Silver or Gold), set_table_lifecycle (table, lifecycle Active, EOL or Obsolete), "
                             "set_table_description (table, description: the table's content and purpose, short). Changes to existing terms "
                             "(GR-11, after term_impact): move_term (term, parent: a term of the same glossary, or the glossary for the "
                             "top level), replace_term (terms: one or more, by: an existing term; also combine), split_term (term, into: two "
                             "or more existing terms, assignments [{table, column, term} or {table, column, status NotRelevant, reason}] for "
                             "every own prod column on the term), delete_term (term: only when nothing depends on it), "
                             "unrelate_terms (term, type, other). They move only your own prod columns; other owners' columns are conflicts, not written.")
    async def plan_changes(changes: list[dict]) -> str:
        return await call("plan_changes", service.plan_changes, changes)

    @server.tool(description="What depends on a glossary term, before changing it (GR-11): its mapped columns in prod and uat by table, "
                             "with environment, product, owners and whether you own the table; the tables using it as entity term; "
                             "child terms; relations; core marker; whether it can be deleted, and why not.")
    async def term_impact(term: str) -> str:
        return await call("term_impact", service.term_impact, term)

    @server.tool(description="This server's only write: run a change set's delete_term item (its arguments term and version), after the "
                             "owner approved the preview. It reads the term's impact again now and hard-deletes the term only when nothing "
                             "depends on it and it is still at the planned version; otherwise it refuses with the reasons and deletes nothing.")
    async def delete_unused_term(term: str, version: float) -> str:
        return await call("delete_unused_term", service.delete_unused_term, term, version)

    @server.tool(description="A change set that sets the description of every column mapped to a term to the term's description "
                             "(environment prod, uat or both).")
    async def plan_refresh_descriptions(term: str, environment: str = "both") -> str:
        return await call("plan_refresh_descriptions", service.plan_refresh_descriptions, term, environment)

    @server.tool(description="A change set copying a prod table's (or a whole product's) column terms, statuses, descriptions, entity term, "
                             "layer, lifecycle and table description to the same tables and columns in uat. For a product: Retired tables (lifecycle EOL or Obsolete) are left out and named in notes unless include_retired is true; set it only when the owner asks about them.")
    async def plan_copy_to_uat(table: str | None = None, product: str | None = None, include_retired: bool = False) -> str:
        return await call("plan_copy_to_uat", service.plan_copy_to_uat, table, product, include_retired)

    @server.tool(description="After running a change set's calls: per item applied, missing (run it again) or changed since preview "
                             "(plan again); also checks the digest. Pass the change set exactly as plan_changes returned it.")
    async def verify_changes(change_set: dict) -> str:
        return await call("verify_changes", service.verify_changes, change_set)

    @server.tool(description="Coverage, meaningful coverage and certification eligibility per table of a product in one environment, "
                             "with the reasons (eligible needs an onboarded, Active table), lifecycle, onboarding, the current "
                             "certification and its expiry, and product totals. Retired tables (lifecycle EOL or Obsolete) are left out and named in notes unless include_retired is true; set it only when the owner asks about them.")
    async def score(product: str, environment: str = "prod", include_retired: bool = False) -> str:
        return await call("score", service.score, product, environment, include_retired)

    @server.tool(description="The owner's next steps for a product: onboard items first (tables without layer, lifecycle or "
                             "description), then improve items: tables just under 90% coverage first, then those with columns one "
                             "accepted propagation away. Retired tables (lifecycle EOL or Obsolete) are left out and named in notes unless include_retired is true; set it only when the owner asks about them.")
    async def work_queue(product: str, environment: str = "prod", limit: int = 10, include_retired: bool = False) -> str:
        return await call("work_queue", service.work_queue, product, environment, limit, include_retired)

    @server.custom_route("/healthz", methods=["GET"], include_in_schema=False)
    async def healthz(_request: Request) -> JSONResponse:
        return JSONResponse({"ok": True})

    return server


def setting_float(name: str, default: float) -> float:
    try:
        value = float(os.environ.get(name) or default)
    except ValueError:
        raise SystemExit(f"{name} must be a number") from None
    if value <= 0:
        raise SystemExit(f"{name} must be positive")
    return value


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    base_url = os.environ.get("GLOSSARY_MCP_OPENMETADATA_URL", "http://openmetadata:8585/api")
    issuer = os.environ.get("GLOSSARY_MCP_AUTHORIZATION_SERVER", "http://localhost:8585/mcp")
    resource = os.environ.get("GLOSSARY_MCP_RESOURCE_URL", "http://glossary-mcp:8000/mcp")
    allowed_hosts = [h.strip() for h in os.environ.get("GLOSSARY_MCP_ALLOWED_HOSTS", "glossary-mcp:8000").split(",") if h.strip()]
    server = build_server(base_url, issuer, resource, setting_float("GLOSSARY_MCP_TIMEOUT_SECONDS", 30))

    import anyio
    from mcp.server.transport_security import TransportSecuritySettings

    security = TransportSecuritySettings(enable_dns_rebinding_protection=True, allowed_hosts=allowed_hosts + ["127.0.0.1:8000", "localhost:8000"], allowed_origins=[])
    anyio.run(lambda: server.run_streamable_http_async(host="0.0.0.0", port=8000, transport_security=security))


if __name__ == "__main__":
    main()
