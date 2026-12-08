"""Read-only guard and launcher of the agent's StarRocks MCP server (FR-2, FD 2 and 5).

The guard and the launcher's settings checks are pure and run anywhere. The
tool-list test needs the upstream server, so it runs only in the image
(scripts/verify/starrocks-mcp-tests.sh). Hypothesis prints the shrunk example
and the seed on failure (PBT-08).
"""

import asyncio
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from hypothesis import given, strategies as st

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "infra/starrocks-mcp"))

import lakehouse_starrocks_mcp as launcher  # noqa: E402
from sql_guard import ReadOnlyViolation, check_read_statement  # noqa: E402


def refused(sql):
    try:
        check_read_statement(sql)
    except ReadOnlyViolation:
        return True
    return False


# Examples


@pytest.mark.parametrize("sql", [
    "SELECT 1",
    "select * from lakehouse_uat.default_lhuat.tpch_orders limit 10;",
    "  WITH t AS (SELECT 1 AS x) SELECT x FROM t  ;  ",
    "(SELECT 1) UNION ALL (SELECT 2)",
    "SHOW DATABASES",
    "SHOW CREATE TABLE lakehouse.default_lh.tpch_orders",
    "DESC lakehouse.default_lh.tpch_orders",
    "DESCRIBE t",
    "EXPLAIN SELECT 1",
    "EXPLAIN VERBOSE SELECT * FROM t",
    "SELECT 'drop table x; insert into y' AS s",
    "SELECT \"a;b\", 'it''s', 'back\\'slash;'",
    "SELECT `delete`, `my;col` FROM t",
    "SELECT 1 -- trailing; DROP TABLE x\n",
    "SELECT /* ; DROP TABLE x */ 1",
    "SELECT /*+ SET_VAR(query_timeout = 60) */ COUNT(*) FROM t",
    "SELECT create_time, updated_at, REPLACE(a, 'x', 'y'), TRUNCATE(b, 2) FROM t",
    "SELECT 1#2",
])
def test_reads_pass(sql):
    check_read_statement(sql)


@pytest.mark.parametrize("sql, reason", [
    ("", "empty"),
    ("  ;  ", "empty"),
    ("-- only a comment", "empty"),
    ("INSERT INTO t VALUES (1)", "INSERT is not a read"),
    ("SET GLOBAL x = 1", "SET is not a read"),
    ("SUBMIT TASK AS INSERT INTO t SELECT 1", "SUBMIT is not a read"),
    ("SELECT 1; DROP TABLE t", "more than one"),
    ("SELECT 1;;", "more than one"),
    ("SELECT * FROM t INTO OUTFILE 's3://b/x'", "OUTFILE"),
    ("WITH x AS (SELECT 1) INSERT INTO t SELECT * FROM x", "INSERT is not allowed"),
    ("EXPLAIN ANALYZE INSERT INTO t SELECT 1", "INSERT is not a read"),
    ("EXPLAIN", "empty"),
    ("SELECT 'unterminated", "unterminated"),
    ("SELECT `x", "unterminated"),
    ("SELECT /* x", "unterminated"),
    ("SELECT 1--1; DROP TABLE t", "more than one"),
    ("SELECT 1 #\n; DROP TABLE t", "more than one"),
    ("SELECT /*! ; DROP TABLE t */ 1", "more than one"),
    ("SELECT /*+ x */ 1 FROM t; DELETE FROM t", "more than one"),
    ("'SELECT' 1", "start with a keyword"),
    ("SELECT 1\x00", "NUL"),
])
def test_writes_and_tricks_are_refused(sql, reason):
    with pytest.raises(ReadOnlyViolation, match=reason):
        check_read_statement(sql)


# Properties

WRITE_STARTS = ["INSERT", "UPDATE", "DELETE", "CREATE", "DROP", "ALTER", "GRANT", "REVOKE", "SET", "SUBMIT",
                "TRUNCATE", "REPLACE", "MERGE", "LOAD", "EXPORT", "KILL", "USE", "ADMIN", "REFRESH", "CANCEL", "INSTALL"]
tail = st.text(alphabet=st.characters(codec="utf-8", exclude_characters="\x00"), max_size=40)


def literal(text):
    return "'" + text.replace("\\", "\\\\").replace("'", "''") + "'"


literal_text = st.text(alphabet=st.sampled_from(list("abc ;-/*#`\"'\\\nINSERTDROP")), max_size=20)


@given(st.sampled_from(WRITE_STARTS), st.sampled_from(["", " ", "\n", "/* c */ "]), tail)
def test_statements_starting_with_a_write_keyword_are_refused(keyword, prefix, rest):
    assert refused(prefix + keyword.lower() + " " + rest) and refused(prefix + keyword + " " + rest)


@given(st.lists(literal_text, min_size=1, max_size=4))
def test_selects_of_arbitrary_literals_pass(texts):
    check_read_statement("SELECT " + ", ".join(literal(t) for t in texts) + " FROM t")


statement = st.builds(lambda k, r: f"{k} {r}", st.sampled_from(WRITE_STARTS + ["SELECT", "SHOW", "WITH"]),
                      st.text(alphabet=st.sampled_from(list("abc_12 ,()=*.")), max_size=30))


@given(st.sampled_from(["SELECT 1", "SHOW TABLES", "DESC t", "WITH a AS (SELECT 1) SELECT * FROM a", "EXPLAIN SELECT 2"]),
       st.sampled_from(["", " ", "\n", "/* x */ "]), statement, st.sampled_from(["", ";", " ; "]))
def test_a_second_statement_is_refused(read, gap, second, end):
    assert refused(f"{read};{gap}{second}{end}")


# Launcher


def test_settings_check_refuses_shared_accounts_and_password_mode():
    assert launcher.check_environment({"STARROCKS_AUTH_MODE": "oauth2"}) == []
    assert launcher.check_environment({}) == ["STARROCKS_AUTH_MODE must be oauth2: each person signs in as themselves"]
    problems = launcher.check_environment({"STARROCKS_AUTH_MODE": "oauth2", "STARROCKS_USER": "root", "STARROCKS_PASSWORD": "x",
                                           "STARROCKS_URL": "root:x@fe:9030", "STARROCKS_OAUTH2_SESSION_SCOPE": "server",
                                           "STARROCKS_FE_ARROW_FLIGHT_SQL_PORT": "9408"})
    assert len(problems) == 5 and not any("root" in p or ":x@" in p for p in problems)


def test_max_rows_setting():
    assert launcher.max_rows({}) == 500
    assert launcher.max_rows({"STARROCKS_MCP_MAX_ROWS": "20"}) == 20
    for bad in ["0", "10001", "x"]:
        with pytest.raises(SystemExit):
            launcher.max_rows({"STARROCKS_MCP_MAX_ROWS": bad})


@given(st.integers(0, 50), st.integers(1, 20))
def test_rows_are_capped(total, limit):
    result = SimpleNamespace(rows=[[i] for i in range(total)])
    note = launcher.cap_rows(result, limit)
    assert result.rows == [[i] for i in range(min(total, limit))]
    assert (note is None) == (total <= limit)


@pytest.mark.parametrize("db, ok", [(None, True), ("", True), ("default_lh", True), ("lakehouse_uat.audit_lhuat", True),
                                    ("db-1", True), ("x`; DROP", False), ("a b", False), ("a.b.c", False), ("`a`", False)])
def test_database_names(db, ok):
    assert (launcher.database_problem(db) is None) == ok


@pytest.mark.parametrize("headers, user", [({"x-lakehouse-user": "peter-analyst"}, "peter-analyst"), ({"x-lakehouse-user": " maria.owner "}, "maria.owner"),
                                           ({}, None), ({"x-lakehouse-user": ""}, None), ({"x-lakehouse-user": "b64:TWFyacSH"}, None),
                                           ({"x-lakehouse-user": "a'b"}, None), ({"x-lakehouse-user": "x" * 65}, None), ({"x-lakehouse-user": "-x"}, None)])
def test_header_user(headers, user):
    assert launcher.header_user(headers) == user


def test_image_tools_are_the_read_set():
    os.environ.setdefault("STARROCKS_AUTH_MODE", "oauth2")
    os.environ.setdefault("STARROCKS_HOST", "starrocks-fe")
    server = pytest.importorskip("mcp_server_starrocks.server")
    launcher.install(server, 2)

    async def run():
        tools = {tool.name: tool for tool in await server.mcp.list_tools()}
        resources = await server.mcp.list_resources() + await server.mcp.list_resource_templates()
        refused_insert = await server.mcp.call_tool("read_query", {"query": "INSERT INTO t VALUES (1)"})
        not_signed_in = await server.mcp.call_tool("read_query", {"query": "SELECT 1"})
        no_header = await server.mcp.call_tool("oauth2_login", {})
        with pytest.raises(Exception, match="Unknown tool"):
            await server.mcp.call_tool("write_query", {"query": "DROP TABLE t"})
        return tools, resources, refused_insert, not_signed_in, no_header

    tools, resources, refused_insert, not_signed_in, no_header = asyncio.run(run())
    assert tools["oauth2_login"].parameters.get("properties", {}) == {}
    assert "header x-lakehouse-user" in no_header.content[0].text
    assert sorted(tools) == sorted(launcher.KEPT_TOOLS)
    assert sorted(tools["read_query"].parameters["properties"]) == ["db", "query"]
    assert resources == []
    assert refused_insert.content[0].text.startswith("Refused: only one read statement")
    assert "Not signed in to StarRocks" in not_signed_in.content[0].text
