"""Allow only one read statement through the agent's StarRocks MCP server (pure).

The upstream ``read_query`` tool runs whatever it is given, including INSERT or
DROP, as the signed-in person. StarRocks privileges are the real boundary; this
guard keeps the agent to reads even for people who may write.

Where the guard and StarRocks could read a statement differently, the guard
takes the reading that sees more code: ``--`` starts a comment only when
followed by whitespace (the MySQL rule), ``#`` is never a comment, and the
bodies of ``/*+ hints */`` and ``/*! executable comments */`` count as code.
"""

from __future__ import annotations

import re

READ_KEYWORDS = frozenset({"SELECT", "WITH", "SHOW", "DESC", "DESCRIBE", "EXPLAIN"})
# Keywords that never belong in a query body. REPLACE and TRUNCATE are left out:
# they are also StarRocks function names.
WRITE_KEYWORDS = frozenset({
    "INSERT", "UPDATE", "DELETE", "MERGE", "CREATE", "DROP", "ALTER", "GRANT", "REVOKE",
    "SUBMIT", "OUTFILE", "LOAD", "EXPORT", "INSTALL", "UNINSTALL", "KILL",
})
EXPLAIN_OPTIONS = frozenset({"ANALYZE", "VERBOSE", "COSTS", "LOGICAL", "PHYSICAL", "DISTRIBUTED"})
_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_$]*")


class ReadOnlyViolation(ValueError):
    """The statement is not a single read; the message says why."""


def _code(sql: str) -> str:
    """The statement with literals and quoted identifiers blanked and comments removed."""
    out: list[str] = []
    i, n = 0, len(sql)
    while i < n:
        c = sql[i]
        if c in "'\"":
            j = i + 1
            while True:
                if j >= n:
                    raise ReadOnlyViolation("unterminated string literal")
                if sql[j] == "\\":
                    j += 2
                    continue
                if sql[j] == c:
                    if j + 1 < n and sql[j + 1] == c:  # doubled quote
                        j += 2
                        continue
                    break
                j += 1
            out.append(" '' ")
            i = j + 1
        elif c == "`":
            j = sql.find("`", i + 1)
            while j != -1 and j + 1 < n and sql[j + 1] == "`":  # doubled backtick
                j = sql.find("`", j + 2)
            if j == -1:
                raise ReadOnlyViolation("unterminated quoted identifier")
            out.append(" `i` ")
            i = j + 1
        elif sql.startswith("/*", i):
            j = sql.find("*/", i + 2)
            if j == -1:
                raise ReadOnlyViolation("unterminated comment")
            body = sql[i + 2:j]
            if body[:1] in ("+", "!"):
                out.append(" " + _code(body[1:]) + " ")
            else:
                out.append(" ")
            i = j + 2
        elif sql.startswith("--", i) and (i + 2 == n or sql[i + 2].isspace()):
            j = sql.find("\n", i)
            i = n if j == -1 else j + 1
            out.append(" ")
        else:
            out.append(c)
            i += 1
    return "".join(out)


def _words(code: str) -> list[str]:
    return [word.upper() for word in _WORD.findall(code)]


def _check_code(code: str) -> None:
    code = code.strip()
    if code.endswith(";"):
        code = code[:-1].strip()
    if not code:
        raise ReadOnlyViolation("empty statement")
    if ";" in code:
        raise ReadOnlyViolation("more than one statement")
    words = _words(code)
    if not words or not re.match(r"^[\s(]*[A-Za-z]", code):
        raise ReadOnlyViolation("the statement must start with a keyword")
    first = words[0]
    if first not in READ_KEYWORDS:
        raise ReadOnlyViolation(f"{first} is not a read statement")
    for a, b in zip(words, words[1:]):
        if a == "INTO" and b in ("OUTFILE", "DUMPFILE"):
            raise ReadOnlyViolation("INTO OUTFILE writes files")
    if first == "EXPLAIN":
        rest = code[re.search(r"EXPLAIN", code, re.IGNORECASE).end():]
        while True:
            match = re.match(r"\s*([A-Za-z]+)", rest)
            if not match or match.group(1).upper() not in EXPLAIN_OPTIONS:
                break
            rest = rest[match.end():]
        _check_code(rest)
        return
    if first in ("SELECT", "WITH"):
        found = sorted(WRITE_KEYWORDS.intersection(words))
        if found:
            raise ReadOnlyViolation(f"{found[0]} is not allowed in a query")


def check_read_statement(sql: str) -> None:
    """Return if ``sql`` is one read statement, else raise ReadOnlyViolation."""
    if not isinstance(sql, str):
        raise ReadOnlyViolation("the statement must be text")
    if "\x00" in sql:
        raise ReadOnlyViolation("the statement contains a NUL character")
    _check_code(_code(sql))
