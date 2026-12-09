"""Compile an Ossie metric's SQL aggregate to a Metabase MBQL aggregation (BR-6, pure).

The parser only tokenises and builds a tree; it never evaluates or runs SQL. Trees are
nested tuples, so they compare by value:

  metric  ("agg", fn, distinct, value | None) | ("marith", op, m, m) | ("mnum", text) | ("nullif", m)
  value   ("case", cond, expr) | expr
  expr    ("col", name) | ("num", text) | ("str", text) | ("arith", op, e, e)
          | ("concat", (e, ...)) | ("coalesce", (e, ...))
  cond    ("or", c, c) | ("and", c, c) | ("not", c) | ("bool", ("col", name))
          | ("cmp", op, e, e) | ("in", e, (literal, ...)) | ("isnull", e, negated)

``render`` writes a tree back as normalised SQL, and ``parse(render(tree)) == tree``
(BR-6.6). Anything outside the grammar raises ``CompileError`` naming the construct.
"""

from __future__ import annotations

import re
from typing import Any

AGGREGATES = ("COUNT", "SUM", "AVG", "MIN", "MAX")
KEYWORDS = frozenset({*AGGREGATES, "DISTINCT", "CASE", "WHEN", "THEN", "ELSE", "END", "AND", "OR", "NOT", "IN", "IS", "NULL",
                      "NULLIF", "CONCAT", "COALESCE"})
COMPARISONS = ("=", "!=", "<>", "<=", ">=", "<", ">")
_TOKEN = re.compile(r"""
    (?P<space>\s+)
  | (?P<number>\d+(?:\.\d+)?)
  | (?P<string>'(?:[^']|'')*')
  | (?P<word>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<op><>|!=|<=|>=|[-+*/(),=<>])
""", re.VERBOSE)
IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


class CompileError(ValueError):
    """The metric uses something outside the supported grammar; the message names it."""


def tokenize(sql: str) -> list[tuple[str, str]]:
    tokens, position = [], 0
    while position < len(sql):
        match = _TOKEN.match(sql, position)
        if not match:
            raise CompileError(f"unsupported character {sql[position]!r}")
        position = match.end()
        kind = match.lastgroup
        text = match.group()
        if kind == "space":
            continue
        if kind == "word" and text.upper() in KEYWORDS:
            tokens.append(("kw", text.upper()))
        elif kind == "word":
            tokens.append(("ident", text))
        else:
            tokens.append((kind, text))
    return tokens


class _Parser:
    def __init__(self, sql: str) -> None:
        self.tokens = tokenize(sql)
        self.index = 0

    # helpers
    def peek(self, offset: int = 0) -> tuple[str, str] | None:
        index = self.index + offset
        return self.tokens[index] if index < len(self.tokens) else None

    def at(self, kind: str, text: str | None = None) -> bool:
        token = self.peek()
        return token is not None and token[0] == kind and (text is None or token[1] == text)

    def take(self, kind: str, text: str | None = None) -> str:
        if not self.at(kind, text):
            found = self.peek()
            raise CompileError(f"expected {text or kind}, found {found[1] if found else 'the end'}")
        token = self.tokens[self.index]
        self.index += 1
        return token[1]

    def accept(self, kind: str, text: str | None = None) -> bool:
        if self.at(kind, text):
            self.index += 1
            return True
        return False

    # metric level
    def metric(self) -> tuple:
        node = self.metric_term()
        while self.at("op", "+") or self.at("op", "-"):
            node = ("marith", self.take("op"), node, self.metric_term())
        return node

    def metric_term(self) -> tuple:
        node = self.aggterm()
        while self.at("op", "*") or self.at("op", "/"):
            node = ("marith", self.take("op"), node, self.aggterm())
        return node

    def aggterm(self) -> tuple:
        if self.at("number"):
            return ("mnum", self.take("number"))
        if self.accept("op", "("):
            node = self.metric()
            self.take("op", ")")
            return node
        if self.accept("kw", "NULLIF"):
            self.take("op", "(")
            node = self.metric()
            self.take("op", ",")
            if self.take("number") not in ("0", "0.0"):
                raise CompileError("NULLIF is supported only as NULLIF(metric, 0)")
            self.take("op", ")")
            return ("nullif", node)
        token = self.peek()
        if token and token[0] == "kw" and token[1] in AGGREGATES:
            return self.agg()
        following = self.peek(1)
        if token and token[0] == "ident" and following == ("op", "("):
            raise CompileError(f"function {token[1]}() is not supported")
        raise CompileError(f"expected an aggregate, found {token[1] if token else 'the end'}")

    def agg(self) -> tuple:
        fn = self.take("kw").lower()
        self.take("op", "(")
        if fn == "count" and self.accept("op", "*"):
            self.take("op", ")")
            return ("agg", "count", False, None)
        distinct = self.accept("kw", "DISTINCT")
        if distinct and fn != "count":
            raise CompileError(f"{fn.upper()}(DISTINCT ...) is not supported")
        value = self.case() if self.at("kw", "CASE") else self.expr()
        self.take("op", ")")
        return ("agg", fn, distinct, value)

    def case(self) -> tuple:
        self.take("kw", "CASE")
        self.take("kw", "WHEN")
        cond = self.cond()
        self.take("kw", "THEN")
        value = self.expr()
        if self.at("kw", "ELSE"):
            raise CompileError("CASE with ELSE is not supported")
        if self.at("kw", "WHEN"):
            raise CompileError("CASE with several WHEN branches is not supported")
        self.take("kw", "END")
        return ("case", cond, value)

    # expression level
    def expr(self) -> tuple:
        node = self.expr_term()
        while self.at("op", "+") or self.at("op", "-"):
            node = ("arith", self.take("op"), node, self.expr_term())
        return node

    def expr_term(self) -> tuple:
        node = self.factor()
        while self.at("op", "*") or self.at("op", "/"):
            node = ("arith", self.take("op"), node, self.factor())
        return node

    def factor(self) -> tuple:
        if self.at("number"):
            return ("num", self.take("number"))
        if self.at("string"):
            return ("str", self.take("string")[1:-1].replace("''", "'"))
        if self.at("ident"):
            name = self.take("ident")
            if self.at("op", "("):
                raise CompileError(f"function {name}() is not supported")
            return ("col", name)
        if self.accept("op", "("):
            node = self.expr()
            self.take("op", ")")
            return node
        for keyword, kind in (("CONCAT", "concat"), ("COALESCE", "coalesce")):
            if self.accept("kw", keyword):
                self.take("op", "(")
                args = [self.expr()]
                while self.accept("op", ","):
                    args.append(self.expr())
                self.take("op", ")")
                return (kind, tuple(args))
        token = self.peek()
        if token and token[0] == "kw" and token[1] in AGGREGATES:
            raise CompileError("an aggregate inside an aggregate is not supported")
        raise CompileError(f"unsupported expression at {token[1] if token else 'the end'}")

    # conditions
    def cond(self) -> tuple:
        node = self.conj()
        while self.accept("kw", "OR"):
            node = ("or", node, self.conj())
        return node

    def conj(self) -> tuple:
        node = self.neg()
        while self.accept("kw", "AND"):
            node = ("and", node, self.neg())
        return node

    def neg(self) -> tuple:
        if self.accept("kw", "NOT"):
            return ("not", self.neg())
        return self.atom()

    def atom(self) -> tuple:
        if self.at("op", "(") and self._parenthesised_condition():
            self.take("op", "(")
            node = self.cond()
            self.take("op", ")")
            return node
        left = self.expr()
        token = self.peek()
        if token and token[0] == "op" and token[1] in COMPARISONS:
            op = self.take("op")
            return ("cmp", "!=" if op == "<>" else op, left, self.expr())
        if self.accept("kw", "IN"):
            self.take("op", "(")
            values = [self.literal()]
            while self.accept("op", ","):
                values.append(self.literal())
            self.take("op", ")")
            return ("in", left, tuple(values))
        if self.accept("kw", "IS"):
            negated = self.accept("kw", "NOT")
            self.take("kw", "NULL")
            return ("isnull", left, negated)
        if left[0] == "col":
            return ("bool", left)
        raise CompileError("expected a condition")

    def _parenthesised_condition(self) -> bool:
        """Whether the '(' here opens a condition (it contains AND, OR, NOT, a comparison,
        IN or IS at its own depth) rather than an arithmetic expression."""
        depth = 0
        for kind, text in self.tokens[self.index:]:
            if kind == "op" and text == "(":
                depth += 1
            elif kind == "op" and text == ")":
                depth -= 1
                if depth == 0:
                    return False
            elif depth == 1 and ((kind == "kw" and text in ("AND", "OR", "NOT", "IN", "IS")) or (kind == "op" and text in COMPARISONS)):
                return True
        return False

    def literal(self) -> tuple:
        if self.at("number"):
            return ("num", self.take("number"))
        if self.at("string"):
            return ("str", self.take("string")[1:-1].replace("''", "'"))
        raise CompileError("IN lists may hold only literals")


def parse(sql: str) -> tuple:
    parser = _Parser(sql)
    tree = parser.metric()
    if parser.peek() is not None:
        raise CompileError(f"unexpected {parser.peek()[1]} after the metric")
    return tree


# ---- Rendering (normalised SQL) ----

def _wrap_expr(node: tuple) -> str:
    text = render_expr(node)
    return f"({text})" if node[0] == "arith" else text


def render_expr(node: tuple) -> str:
    kind = node[0]
    if kind == "col":
        return node[1]
    if kind == "num":
        return node[1]
    if kind == "str":
        return "'" + node[1].replace("'", "''") + "'"
    if kind == "arith":
        return f"{_wrap_expr(node[2])} {node[1]} {_wrap_expr(node[3])}"
    if kind in ("concat", "coalesce"):
        return f"{kind.upper()}(" + ", ".join(render_expr(arg) for arg in node[1]) + ")"
    raise CompileError(f"not an expression: {kind}")


def _wrap_cond(node: tuple) -> str:
    text = render_cond(node)
    return f"({text})" if node[0] in ("or", "and") else text


def render_cond(node: tuple) -> str:
    kind = node[0]
    if kind in ("or", "and"):
        return f"{_wrap_cond(node[1])} {kind.upper()} {_wrap_cond(node[2])}"
    if kind == "not":
        return f"NOT {_wrap_cond(node[1])}"
    if kind == "bool":
        return render_expr(node[1])
    if kind == "cmp":
        return f"{render_expr(node[2])} {node[1]} {render_expr(node[3])}"
    if kind == "in":
        return f"{render_expr(node[1])} IN (" + ", ".join(render_expr(value) for value in node[2]) + ")"
    if kind == "isnull":
        return f"{render_expr(node[1])} IS {'NOT ' if node[2] else ''}NULL"
    raise CompileError(f"not a condition: {kind}")


def _wrap_metric(node: tuple) -> str:
    text = render(node)
    return f"({text})" if node[0] == "marith" else text


def render(node: tuple) -> str:
    kind = node[0]
    if kind == "agg":
        _, fn, distinct, value = node
        if value is None:
            return "COUNT(*)"
        inner = f"CASE WHEN {render_cond(value[1])} THEN {render_expr(value[2])} END" if value[0] == "case" else render_expr(value)
        return f"{fn.upper()}({'DISTINCT ' if distinct else ''}{inner})"
    if kind == "marith":
        return f"{_wrap_metric(node[2])} {node[1]} {_wrap_metric(node[3])}"
    if kind == "mnum":
        return node[1]
    if kind == "nullif":
        return f"NULLIF({render(node[1])}, 0)"
    raise CompileError(f"not a metric: {kind}")


# ---- Compilation to MBQL ----

def _number(text: str) -> int | float:
    return float(text) if "." in text else int(text)


class _Compiler:
    def __init__(self, columns: dict[str, int]) -> None:
        self.columns = columns

    def field(self, name: str) -> list:
        if name not in self.columns:
            raise CompileError(f"column {name} is not in the dataset's table")
        return ["field", self.columns[name], None]

    def expr(self, node: tuple) -> Any:
        kind = node[0]
        if kind == "col":
            return self.field(node[1])
        if kind == "num":
            return _number(node[1])
        if kind == "str":
            return node[1]
        if kind == "arith":
            return [node[1], self.expr(node[2]), self.expr(node[3])]
        if kind in ("concat", "coalesce"):
            return [kind, *(self.expr(arg) for arg in node[1])]
        raise CompileError(f"unsupported expression {kind}")

    def cond(self, node: tuple) -> list:
        kind = node[0]
        if kind in ("or", "and"):
            return [kind, self.cond(node[1]), self.cond(node[2])]
        if kind == "not":
            return ["not", self.cond(node[1])]
        if kind == "bool":
            return ["=", self.field(node[1][1]), True]
        if kind == "cmp":
            return [node[1], self.expr(node[2]), self.expr(node[3])]
        if kind == "in":
            return ["=", self.expr(node[1]), *(self.expr(value) for value in node[2])]
        if kind == "isnull":
            return ["not-null" if node[2] else "is-null", self.expr(node[1])]
        raise CompileError(f"unsupported condition {kind}")

    def agg(self, node: tuple) -> list:
        _, fn, distinct, value = node
        if value is None:
            return ["count"]
        if value[0] == "case":
            condition, result = self.cond(value[1]), value[2]
            if fn == "count" and distinct:
                return ["distinct-where", self.expr(result), condition]
            if fn == "count":
                if result[0] in ("num", "str"):
                    return ["count-where", condition]
                return ["count-where", ["and", condition, ["not-null", self.expr(result)]]]
            if fn == "sum":
                return ["sum-where", self.expr(result), condition]
            return [fn, ["case", [[condition, self.expr(result)]]]]
        if fn == "count":
            return ["distinct", self.expr(value)] if distinct else ["count-where", ["not-null", self.expr(value)]]
        return [fn, self.expr(value)]

    def metric(self, node: tuple) -> Any:
        kind = node[0]
        if kind == "agg":
            return self.agg(node)
        if kind == "mnum":
            return _number(node[1])
        if kind == "marith":
            right = node[3]
            if right[0] == "nullif" and node[1] == "/":
                # Metabase returns null for a zero divisor, as NULLIF(m, 0) does.
                right = right[1]
            if node[2][0] == "nullif" or right[0] == "nullif":
                raise CompileError("NULLIF is supported only as a divisor")
            return [node[1], self.metric(node[2]), self.metric(right)]
        if kind == "nullif":
            raise CompileError("NULLIF is supported only as a divisor")
        raise CompileError(f"unsupported metric {kind}")


def compile_metric(sql: str, columns: dict[str, int]) -> Any:
    """The MBQL aggregation of ``sql``, with columns resolved to Metabase field IDs."""
    return _Compiler(columns).metric(parse(sql))


def columns_of(tree: tuple) -> set[str]:
    """Every column a tree names (for checks before field IDs are known)."""
    found: set[str] = set()

    def walk(value: Any) -> None:
        if isinstance(value, tuple):
            if len(value) == 2 and value[0] == "col":
                found.add(value[1])
                return
            for item in value:
                walk(item)

    walk(tree)
    return found
