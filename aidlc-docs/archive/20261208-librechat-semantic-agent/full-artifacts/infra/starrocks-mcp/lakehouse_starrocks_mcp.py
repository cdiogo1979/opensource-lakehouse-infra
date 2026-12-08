"""Start the StarRocks MCP server for the LibreChat data agent, read-only and per person.

The upstream server (StarRocks/mcp-server-starrocks, pinned commit) runs in its
OAuth2 mode: every MCP session signs in as the person's own StarRocks login
(``'<name>'@'<agent subnet>'`` IDENTIFIED WITH authentication_oauth2), so
StarRocks privileges decide what each person sees. This launcher:

* refuses to start unless ``STARROCKS_AUTH_MODE=oauth2`` and no shared user is set;
* keeps only the sign-in and read tools, and no resources or prompts;
* replaces ``read_query`` with a guarded one (one read statement, no files) that
  returns at most ``STARROCKS_MCP_MAX_ROWS`` rows;
* replaces ``oauth2_login`` with one that takes the StarRocks user name from the
  ``X-Lakehouse-User`` header LibreChat sends (the person's Keycloak username), so
  the model never chooses whom to sign in as. StarRocks still checks that the
  Keycloak sign-in is that person's.
"""

import asyncio
import os
import re
import sys

from sql_guard import ReadOnlyViolation, check_read_statement

KEPT_TOOLS = frozenset({"oauth2_login", "oauth2_logout", "read_query", "table_overview", "db_summary", "set_session_db"})
DEFAULT_MAX_ROWS = 500
# Database names the tools may put after USE: plain or catalog-qualified identifiers.
_DATABASE = re.compile(r"[A-Za-z_][A-Za-z0-9_$-]*(\.[A-Za-z_][A-Za-z0-9_$-]*)?")
USER_HEADER = "x-lakehouse-user"
_USER_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
REFUSED = "Refused: only one read statement (SELECT, WITH, SHOW, DESCRIBE, EXPLAIN) is allowed: {reason}."


def check_environment(environ: dict[str, str]) -> list[str]:
    """Reasons the server must not start with these settings (empty when it may)."""
    problems = []
    if environ.get("STARROCKS_AUTH_MODE", "").strip().lower() != "oauth2":
        problems.append("STARROCKS_AUTH_MODE must be oauth2: each person signs in as themselves")
    for name in ("STARROCKS_USER", "STARROCKS_PASSWORD", "STARROCKS_URL"):
        if environ.get(name):
            problems.append(f"{name} must not be set: the agent has no shared StarRocks account")
    if environ.get("STARROCKS_OAUTH2_SESSION_SCOPE", "session").strip().lower() != "session":
        problems.append("STARROCKS_OAUTH2_SESSION_SCOPE must be session: one login per person")
    if environ.get("STARROCKS_FE_ARROW_FLIGHT_SQL_PORT"):
        problems.append("STARROCKS_FE_ARROW_FLIGHT_SQL_PORT must not be set: OAuth2 needs the MySQL protocol")
    return problems


def max_rows(environ: dict[str, str]) -> int:
    raw = environ.get("STARROCKS_MCP_MAX_ROWS", "")
    try:
        value = int(raw) if raw else DEFAULT_MAX_ROWS
    except ValueError:
        raise SystemExit("STARROCKS_MCP_MAX_ROWS must be an integer") from None
    if not 1 <= value <= 10000:
        raise SystemExit("STARROCKS_MCP_MAX_ROWS must be between 1 and 10000")
    return value


def database_problem(db: str | None) -> str | None:
    if db and not _DATABASE.fullmatch(db):
        return f"Refused: {db!r} is not a database name."
    return None


def header_user(headers: dict[str, str]) -> str | None:
    """The person's StarRocks user name from the request headers, if it is a plain name."""
    value = (headers.get(USER_HEADER) or "").strip()
    return value if _USER_NAME.fullmatch(value) else None


def cap_rows(result, limit: int) -> str | None:
    """Cut ``result.rows`` to ``limit``; return a note when rows were cut."""
    rows = getattr(result, "rows", None)
    if rows is None or len(rows) <= limit:
        return None
    total = len(rows)
    result.rows = rows[:limit]
    return (f"Note: the query returned {total} rows; only the first {limit} are shown. "
            "Aggregate, filter or add LIMIT for a smaller answer.")


def install(server_module, limit: int) -> None:
    """Restrict the upstream server object to the agent's tools and add the guarded read_query."""
    mcp = server_module.mcp
    db_client = server_module.db_client
    ToolResult, TextContent, Context = server_module.ToolResult, server_module.TextContent, server_module.Context
    Annotated, Field = server_module.Annotated, server_module.Field
    session_id = server_module._safe_session_id

    def read_query(query: Annotated[str, Field(description="One read statement: SELECT, WITH, SHOW, DESCRIBE or EXPLAIN. "
                                                       "Use fully qualified names, catalog.database.table.")],
                   db: Annotated[str | None, Field(description="Database to USE first (optional).")] = None,
                   ctx: Context = None) -> ToolResult:
        try:
            check_read_statement(query)
        except ReadOnlyViolation as violation:
            return ToolResult(content=[TextContent(type="text", text=REFUSED.format(reason=violation))])
        problem = database_problem(db)
        if problem:
            return ToolResult(content=[TextContent(type="text", text=problem)])
        result = db_client.execute(query, db=db, session_id=session_id(ctx))
        if not result.success:
            return ToolResult(content=[TextContent(type="text", text=result.to_string(limit=10000))])
        note = cap_rows(result, limit)
        text = result.to_string(limit=60000)
        if note:
            text = f"{text}\n{note}"
        structured = result.to_dict()
        structured.pop("pandas", None)
        return ToolResult(content=[TextContent(type="text", text=text)], structured_content=structured)

    upstream_set_db = mcp_tool_function(server_module, "set_session_db")

    def set_session_db(db: Annotated[str | None, Field(description="Database to use by default in this session; empty clears it.")] = None,
                       ctx: Context = None) -> str:
        problem = database_problem(db)
        if problem:
            return problem
        return upstream_set_db(db=db, ctx=ctx)

    from fastmcp.server.dependencies import get_http_headers

    def oauth2_login(ctx: Context = None) -> str:
        user = header_user(get_http_headers())
        if user is None:
            return ("Error: this server signs in the person using the chat, and the chat did not say who that is "
                    f"(header {USER_HEADER}). Ask the platform administrator to check the LibreChat MCP configuration.")
        return db_client.oauth2_login(user, session_id(ctx))

    mcp.tool(name="oauth2_login", description=(
        "Sign in to StarRocks as the person using this chat. Returns a link the person must open to sign in with Keycloak; "
        "show it to them as a clickable link, wait until they say they have signed in, then retry the query. "
        "Call it again if the link expired or the session was closed."))(oauth2_login)
    mcp.tool(name="read_query", description=(
        f"Run one read statement (SELECT, WITH, SHOW, DESCRIBE, EXPLAIN) as the signed-in person and return up to {limit} rows. "
        "Anything else is refused. Sign in with oauth2_login first."))(read_query)
    mcp.tool(name="set_session_db", description="Set or clear the default database of this session.")(set_session_db)
    mcp.disable(components={"resource", "template", "prompt"})
    mcp.enable(names=set(KEPT_TOOLS), components={"tool"}, only=True)


def mcp_tool_function(server_module, name: str):
    """The plain function behind an upstream tool (module attribute or the tool's fn)."""
    candidate = getattr(server_module, name)
    return getattr(candidate, "fn", candidate)


def main() -> None:
    problems = check_environment(dict(os.environ))
    if problems:
        for problem in problems:
            print(f"lakehouse-starrocks-mcp: {problem}", file=sys.stderr)
        raise SystemExit(2)
    limit = max_rows(dict(os.environ))
    from mcp_server_starrocks import server as server_module  # reads the settings on import

    install(server_module, limit)
    asyncio.run(server_module.main())


if __name__ == "__main__":
    main()
