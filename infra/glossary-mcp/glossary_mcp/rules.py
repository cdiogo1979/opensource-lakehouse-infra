"""The glossary rules as checks (BR-2 to BR-8; pure, standard library only)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .catalog import NOT_RELEVANT_PREFIX, Caller, Edge, Profile, Sample, Table, Term

BLOCK, WARN = "block", "warn"


@dataclass(frozen=True)
class Finding:
    rule: str
    severity: str
    table: str
    columns: tuple[str, ...]
    message: str

    def json(self) -> dict:
        return {"rule": self.rule, "severity": self.severity, "table": self.table, "columns": list(self.columns), "message": self.message}


def live_terms(table: Table) -> dict[str, tuple[str, ...]]:
    """Term -> counted, non-obsolete columns mapped to it."""
    found: dict[str, list[str]] = {}
    for column in table.columns:
        if column.counted and column.state == "mapped":
            found.setdefault(column.term, []).append(column.name)  # type: ignore[arg-type]
    return {term: tuple(names) for term, names in found.items()}


def table_findings(table: Table, terms: dict[str, Term]) -> list[Finding]:
    """BR-2 to BR-5 on the table as it is."""
    findings = []
    for column in table.columns:
        if not column.counted:
            continue
        if column.state == "invalid":
            findings.append(Finding("GR-3", BLOCK, table.fqn, (column.name,),
                                    "a column has either one term or one status (NotRelevant, Obsolete), never more"))
        elif column.state == "not_relevant" and not column.description.startswith(NOT_RELEVANT_PREFIX):
            findings.append(Finding("GR-3", WARN, table.fqn, (column.name,), f"a not-relevant column's description starts with '{NOT_RELEVANT_PREFIX} <reason>'"))
        elif column.state == "mapped":
            term = terms.get(column.term)  # type: ignore[arg-type]
            if term is None:
                findings.append(Finding("GR-3", WARN, table.fqn, (column.name,), f"term {column.term} could not be read"))
            elif column.description.strip() != term.description.strip():
                findings.append(Finding("GR-4", WARN, table.fqn, (column.name,), f"description differs from term {term.fqn}'s"))
            elif term.deprecated:
                findings.append(Finding("GR-1", WARN, table.fqn, (column.name,), f"term {term.fqn} is deprecated; map to its replacement"))
    for term, names in sorted(live_terms(table).items()):
        if len(names) > 1:
            findings.append(Finding("GR-5", BLOCK, table.fqn, names, f"{len(names)} live columns share term {term}; mark all but one obsolete or map them apart"))
    return findings


def blocking(findings: list[Finding]) -> list[Finding]:
    return [f for f in findings if f.severity == BLOCK]


def propose_layer(table: Table) -> str:
    """BR-7: a proposal for the owner to confirm."""
    name = table.name.lower()
    if "_brz" in name or "bronze" in name:
        return "Bronze"
    if table.is_view or name.startswith("mv_"):
        return "Gold"
    return "Silver"


def core_finding(term: Term, caller: Caller, table: str = "") -> Finding | None:
    """BR-8: another product's core term is changed only by that product's owners (a label, not enforced by OpenMetadata)."""
    if term.core_of and not caller.owns(term.core_of):
        return Finding("GR-2", BLOCK, table or term.fqn, (), f"{term.fqn} is a core term of product {term.core_of}; only its owners change it. "
                                                           "Reuse it as it is, or propose a new term related to it.")
    return None


# GR-6 ------------------------------------------------------------------------------------------
GROUP_BY = re.compile(r"\bGROUP\s+BY\b", re.IGNORECASE)


@dataclass(frozen=True)
class EntityCheck:
    verdict: str  # holds, likely, fails
    identifiers: tuple[str, ...]
    reasons: tuple[str, ...]
    unknowns: tuple[str, ...] = ()
    evidence: dict = field(default_factory=dict)

    def json(self) -> dict:
        return {"verdict": self.verdict, "identifier_columns": list(self.identifiers), "reasons": list(self.reasons), "evidence": self.evidence}


def identifier_terms(entity: Term, terms: dict[str, Term]) -> set[str]:
    found = set(entity.related("identifiedBy"))
    found |= {t.fqn for t in terms.values() if entity.fqn in t.related("identifies")}
    return found


def unique_in_profile(profile: Profile | None, column: str) -> bool | None:
    stats = profile.columns.get(column) if profile else None
    if stats is None or stats.duplicates is None:
        return None
    return stats.duplicates == 0 and (stats.null_proportion or 0) == 0


def check_entity(table: Table, entity: Term, terms: dict[str, Term], profile: Profile | None, sample: Sample | None,
                 upstream: list[Edge], upstream_profiles: dict[str, Profile | None]) -> EntityCheck:
    """BR-6: identifier columns present, unique (likely at best: sample-based), not a rollup."""
    wanted = identifier_terms(entity, terms)
    identifiers = tuple(c.name for c in table.columns if c.counted and c.state == "mapped" and c.term in wanted)
    if entity.term_type not in (None, "entity"):
        return EntityCheck("fails", identifiers, (f"{entity.fqn} is a {entity.term_type} term, not an entity",))
    if not identifiers:
        return EntityCheck("fails", (), (f"no column is mapped to an identifier of {entity.fqn} (terms that identify it: {', '.join(sorted(wanted)) or 'none'})",))
    reasons, unknowns, evidence = [], [], {}
    unique: bool | None
    if len(identifiers) == 1:
        unique = unique_in_profile(profile, identifiers[0])
        evidence["profile_duplicates"] = None if unique is None else (0 if unique else "some")
    else:
        rows = sample.values(identifiers) if sample else None
        unique = None if rows is None else len(set(rows)) == len(rows)
        evidence["sample_rows"] = None if rows is None else len(rows)
    if unique is False:
        return EntityCheck("fails", identifiers, ("the identifier repeats in the profiled sample",), tuple(unknowns), evidence)
    if unique is None:
        unknowns.append(f"uniqueness of {', '.join(identifiers)} unknown: no profile or sample rows visible")
    else:
        reasons.append("unique in OpenMetadata's sample (profiles are sample-based: likely, not proven)")
    rollup, rollup_known = rollup_of(table, identifiers, upstream, profile, upstream_profiles)
    if rollup:
        return EntityCheck("fails", identifiers, (rollup,), tuple(unknowns), evidence)
    if not rollup_known:
        unknowns.append("no upstream lineage to tell whether the table is a rollup")
    verdict = "holds" if unique and rollup_known else "likely"
    if verdict == "holds":
        verdict = "likely" if profile is not None and profile.sampled else "holds"
    return EntityCheck(verdict, identifiers, tuple(reasons), tuple(unknowns), evidence)


def rollup_of(table: Table, identifiers: tuple[str, ...], upstream: list[Edge], profile: Profile | None,
              upstream_profiles: dict[str, Profile | None]) -> tuple[str | None, bool]:
    """(reason it is a rollup or None, whether lineage was there to decide) (unit 2 Q4)."""
    edges = [e for e in upstream if e.to_table == table.fqn and e.value_edge]
    if not edges:
        return None, False
    for edge in edges:
        if "AGGREGATION" in (edge.function or "").upper():
            return f"{edge.to_column} aggregates {', '.join(edge.from_columns)}", True
        if edge.sql and GROUP_BY.search(edge.sql):
            return "the defining SQL groups rows (GROUP BY)", True
    rows = profile.row_count if profile else None
    for edge in edges:
        if edge.to_column.rsplit(".", 1)[-1] not in identifiers:
            continue
        for source in edge.from_columns:
            source_table = source.rsplit(".", 1)[0]
            other = upstream_profiles.get(source_table)
            if rows is not None and other is not None and other.row_count and rows < other.row_count \
                    and unique_in_profile(other, source.rsplit(".", 1)[-1]) is False:
                return f"fewer rows than {source_table} while its {source.rsplit('.', 1)[-1]} repeats there", True
    return None, True
