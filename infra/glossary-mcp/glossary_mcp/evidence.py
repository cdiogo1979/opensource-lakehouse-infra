"""Same or derivative, and propagation over column lineage (BR-9 to BR-12; pure, standard library only)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .catalog import ColumnProfile, Edge, Profile, Table, Term

NULL_TOLERANCE = 0.05      # BR-10: null proportions differ by at most 5 points
DISTINCT_GROWTH = 1.10     # BR-10: distinct count grows by at most 10%
SAME, DERIVATIVE, UNDECIDED = "same", "derivative", "undecided"
AGGREGATES = re.compile(r"\b(SUM|AVG|COUNT|MIN|MAX|STDDEV|VARIANCE|APPROX_COUNT_DISTINCT|BITMAP_UNION|HLL_UNION)\s*\(", re.IGNORECASE)
PLAIN_REFERENCE = re.compile(r"^[`\"]?[A-Za-z_][\w]*[`\"]?(\.[`\"]?[A-Za-z_][\w]*[`\"]?)?$")


@dataclass(frozen=True)
class Verdict:
    verdict: str
    basis: str  # spark, sql, profile, none
    evidence: dict = field(default_factory=dict)
    unknowns: tuple[str, ...] = ()

    def json(self) -> dict:
        return {"verdict": self.verdict, "basis": self.basis, "evidence": self.evidence}


def _number(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _ordered(value):
    number = _number(value)
    return number if number is not None else value


def compare_profiles(a: ColumnProfile | None, family_a: str, b: ColumnProfile | None, family_b: str) -> Verdict:
    """BR-10: ``a`` upstream, ``b`` downstream."""
    evidence = {"families": [family_a, family_b]}
    if family_a != family_b and "other" not in (family_a, family_b):
        return Verdict(DERIVATIVE, "profile", evidence | {"reason": "type family differs"})
    if a is None or b is None:
        return Verdict(UNDECIDED, "none", evidence, ("a profile is missing or not visible to you",))
    needed = (a.null_proportion, b.null_proportion, a.distinct, b.distinct, a.minimum, a.maximum, b.minimum, b.maximum)
    if any(v is None for v in needed):
        return Verdict(UNDECIDED, "none", evidence, ("a profile lacks null, distinct, min or max statistics",))
    evidence |= {"null_proportion": [a.null_proportion, b.null_proportion], "distinct": [a.distinct, b.distinct],
                 "range": [[a.minimum, a.maximum], [b.minimum, b.maximum]]}
    try:
        inside = _ordered(a.minimum) <= _ordered(b.minimum) and _ordered(b.maximum) <= _ordered(a.maximum)
    except TypeError:
        return Verdict(UNDECIDED, "none", evidence, ("min and max are not comparable",))
    if not inside:
        return Verdict(DERIVATIVE, "profile", evidence | {"reason": "values lie outside the upstream range"})
    if b.distinct > a.distinct * DISTINCT_GROWTH:  # type: ignore[operator]
        return Verdict(DERIVATIVE, "profile", evidence | {"reason": "more distinct values than upstream"})
    if abs(a.null_proportion - b.null_proportion) > NULL_TOLERANCE:  # type: ignore[operator]
        return Verdict(UNDECIDED, "none", evidence | {"reason": "null proportions differ"}, ("null proportions differ beyond 5 points",))
    return Verdict(SAME, "profile", evidence | {"reason": "same type family, range and value spread within tolerance"})


def _top_level_split(text: str, separator: str) -> list[str]:
    parts, depth, current, quote = [], 0, "", ""
    for char in text:
        if quote:
            quote = "" if char == quote else quote
        elif char in "'`\"":
            quote = char
        elif char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
        if char == separator and depth == 0 and not quote:
            parts.append(current)
            current = ""
        else:
            current += char
    return parts + [current]


def select_expressions(sql: str) -> dict[str, str]:
    """Output column -> expression of the top-level SELECT of a view's SQL (plain parsing, no dialect)."""
    create = re.search(r"\bAS\s+SELECT\b", sql, re.IGNORECASE)
    head, body = (sql[:create.start()], sql[create.end():]) if create else ("", re.split(r"\bSELECT\b", sql, maxsplit=1, flags=re.IGNORECASE)[-1])
    depth, end = 0, len(body)
    for match in re.finditer(r"[()]|\bFROM\b", body, re.IGNORECASE):
        token = match.group(0)
        depth += 1 if token == "(" else -1 if token == ")" else 0
        if token.upper() == "FROM" and depth == 0:
            end = match.start()
            break
    declared = re.search(r"CREATE\s+(?:MATERIALIZED\s+)?VIEW\s+\S+\s*\(([^)]*)\)", head, re.IGNORECASE | re.DOTALL)
    names = [n.strip().strip("`\"") for n in declared.group(1).split(",")] if declared else []
    result = {}
    for i, part in enumerate(p.strip() for p in _top_level_split(body[:end], ",")):
        if not part:
            continue
        alias = re.search(r"\s+AS\s+[`\"]?(\w+)[`\"]?\s*$", part, re.IGNORECASE) \
            or re.search(r"(?<=[\w)`\"])\s+[`\"]?(?!(?:END|ASC|DESC|NULL)\b)([A-Za-z_]\w*)[`\"]?\s*$", part, re.IGNORECASE)
        expression = part[:alias.start()].strip() if alias else part
        name = names[i] if i < len(names) else (alias.group(1) if alias else expression.split(".")[-1].strip("`\""))
        result[name] = expression
    return result


def edge_verdict(edge: Edge, upstream: tuple[ColumnProfile | None, str], downstream: tuple[ColumnProfile | None, str]) -> Verdict:
    """BR-9 first, BR-10 when the edge does not decide."""
    function = (edge.function or "").upper()
    if function == "DIRECT IDENTITY":
        return Verdict(SAME, "spark", {"function": edge.function})
    if function.startswith("DIRECT "):
        return Verdict(DERIVATIVE, "spark", {"function": edge.function})
    if edge.sql:
        expression = select_expressions(edge.sql).get(edge.to_column.rsplit(".", 1)[-1])
        if expression is not None:
            if PLAIN_REFERENCE.match(expression):
                return Verdict(SAME, "sql", {"expression": expression})
            if AGGREGATES.search(expression) or re.search(r"[-+*/]|\bCAST\b|\w+\s*\(", expression, re.IGNORECASE):
                return Verdict(DERIVATIVE, "sql", {"expression": expression})
    return compare_profiles(upstream[0], upstream[1], downstream[0], downstream[1])


# Propagation -----------------------------------------------------------------------------------
@dataclass(frozen=True)
class Candidate:
    from_column: str
    to_column: str
    direction: str  # down: the term flows from from_column to to_column; up: from to_column to from_column
    verdict: Verdict
    current_term: str | None
    proposed_term: str | None          # an existing term FQN
    proposed_new_term: dict | None     # {name, derived_from, term_type} for a derivative
    conflicts: tuple[str, ...] = ()
    other_upstream: tuple[str, ...] = ()
    in_product: bool = True

    def json(self) -> dict:
        return {"from_column": self.from_column, "to_column": self.to_column, "direction": self.direction, **self.verdict.json(),
                "current_term": self.current_term, "proposed_term": self.proposed_term, "proposed_new_term": self.proposed_new_term,
                "conflicts": list(self.conflicts), "other_upstream_columns": list(self.other_upstream), "in_product": self.in_product}


def _column(tables: dict[str, Table], column_fqn: str):
    table_fqn, name = column_fqn.rsplit(".", 1)
    table = tables.get(table_fqn)
    return table, (table.column(name) if table else None)


def _profile(profiles: dict[str, Profile | None], tables: dict[str, Table], column_fqn: str) -> tuple[ColumnProfile | None, str]:
    table, column = _column(tables, column_fqn)
    profile = profiles.get(table.fqn) if table else None
    return (profile.columns.get(column.name) if profile and column else None), (column.family if column else "other")


def derived_name(column_name: str) -> str:
    return column_name.strip("_").replace("_", " ").strip().title() or column_name


def propagation(start: Table, tables: dict[str, Table], edges: list[Edge], terms: dict[str, Term],
                profiles: dict[str, Profile | None], direction: str, depth: int) -> tuple[list[Candidate], list[dict]]:
    """BR-11 and BR-12: candidates over the edges read (already limited to ``direction`` and ``depth`` by the
    lineage read), and multi-source columns. ``direction`` and ``depth`` bound the number of passes only."""
    product = start.product
    known: dict[str, str] = {}  # column FQN -> term (current, or proposed same term)
    for table in tables.values():
        for column in table.columns:
            if column.state in ("mapped", "obsolete") and column.term:
                known[f"{table.fqn}.{column.name}"] = column.term
    value_edges = [e for e in edges if e.value_edge]
    sources: dict[str, list[Edge]] = {}
    for edge in value_edges:
        sources.setdefault(edge.to_column, []).append(edge)
    candidates: list[Candidate] = []
    seen_pairs: set[tuple[str, str]] = set()
    in_scope = set(tables)  # the lineage read already holds the direction and depth
    for _ in range(2 * max(1, min(depth, 3)) + 1):  # passes until nothing new: a term may travel several hops
        added = False
        for edge in value_edges:
            for source in edge.from_columns:
                pair = (source, edge.to_column)
                if pair in seen_pairs or source.rsplit(".", 1)[0] not in in_scope or edge.to_table not in in_scope:
                    continue
                if source in known and known.get(edge.to_column) != known[source]:
                    flow = "down"   # the source's term flows to the target
                elif edge.to_column in known and source not in known:
                    flow = "up"     # the target's term flows to the source
                else:
                    continue
                seen_pairs.add(pair)
                added = True
                candidate = _candidate(edge, source, flow, tables, terms, profiles, known, sources, product)
                candidates.append(candidate)
                target = edge.to_column if flow == "down" else source
                if candidate.proposed_term and candidate.in_product and not candidate.conflicts:
                    known.setdefault(target, candidate.proposed_term)
        if not added:
            break
    multi = []
    for column, feeding in sorted(sources.items()):
        upstream_columns = sorted({c for e in feeding for c in e.from_columns})
        table, _ = _column(tables, column)
        if len(upstream_columns) < 2 or table is None:
            continue
        verdicts = {c: edge_verdict(next(e for e in feeding if c in e.from_columns), _profile(profiles, tables, c), _profile(profiles, tables, column))
                    for c in upstream_columns}
        same = [c for c, v in verdicts.items() if v.verdict == SAME]
        proposal = {"real_upstream_column": same[0]} if len(same) == 1 else {
            "new_term": {"name": derived_name(column.rsplit(".", 1)[-1]), "calculated_from": sorted({known[c] for c in upstream_columns if c in known})}}
        multi.append({"column": column, "upstream_columns": upstream_columns,
                      "verdicts": {c: v.json() for c, v in verdicts.items()}, "proposal": proposal})
    return candidates, multi


def _candidate(edge: Edge, source: str, direction: str, tables, terms, profiles, known, sources, product) -> Candidate:
    verdict = edge_verdict(edge, _profile(profiles, tables, source), _profile(profiles, tables, edge.to_column))
    target = edge.to_column if direction == "down" else source
    term = known.get(source if direction == "down" else edge.to_column)
    target_table, target_column = _column(tables, target)
    current = target_column.term if target_column else None
    in_product = target_table is not None and target_table.product == product
    others = tuple(sorted({c for e in sources.get(edge.to_column, []) for c in e.from_columns} - {source}))
    proposed, new, conflicts = None, None, []
    if verdict.verdict == SAME:
        proposed = term
    elif verdict.verdict == DERIVATIVE and direction == "down":
        source_term = terms.get(term) if term else None
        aggregated = "AGGREGATION" in (edge.function or "").upper() or bool(AGGREGATES.search(verdict.evidence.get("expression") or ""))
        new = {"name": derived_name(target.rsplit(".", 1)[-1]), "calculated_from": term,
               "term_type": "measure" if aggregated else (source_term.term_type if source_term else None)}
    if current and proposed and current != proposed:
        conflicts.append(f"{target} is already mapped to {current}")
    if proposed and target_table is not None:
        clash = [c.name for c in target_table.columns
                 if c.counted and c.state == "mapped" and c.term == proposed and f"{target_table.fqn}.{c.name}" != target]
        if clash:
            conflicts.append(f"{', '.join(clash)} in {target_table.fqn} already use {proposed} (GR-5)")
    if current == proposed:
        proposed = None if current else proposed
    return Candidate(source, edge.to_column, direction, verdict, current, proposed, new, tuple(conflicts), others, in_product)
