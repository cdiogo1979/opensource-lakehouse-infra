"""Coverage, certification eligibility, the owner's queue and the certify plan (BR-19 to BR-22; pure).

Change request 2026-12-22: eligibility needs an onboarded, Active table (BR-20); the queue lists
tables to onboard first (BR-21); retired tables (EOL, Obsolete) are left out by the caller unless
asked for (BR-7b, ``split_retired``).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .catalog import CERTIFIED, Table, Term
from .rules import table_findings

THRESHOLD = 0.90           # GR-8
RENEW_WITHIN_MS = 7 * 24 * 3600 * 1000


@dataclass(frozen=True)
class TableScore:
    table: str
    counted: int
    mapped: int
    not_relevant: int
    obsolete: int
    unmapped: int
    invalid: int
    coverage: float
    meaningful: float | None
    eligible: bool
    reasons: tuple[str, ...]
    certified: bool
    expiry: int | None
    lifecycle: str | None = None
    missing: tuple[str, ...] = ()  # onboarding items not set (BR-7a)

    @property
    def onboarded(self) -> bool:
        return not self.missing

    def json(self) -> dict:
        return {"table": self.table, "lifecycle": self.lifecycle, "onboarded": self.onboarded, "onboarding_missing": list(self.missing),
                "columns": self.counted, "mapped": self.mapped, "not_relevant": self.not_relevant,
                "obsolete": self.obsolete, "unmapped": self.unmapped, "invalid": self.invalid,
                "coverage": round(self.coverage, 4), "meaningful_coverage": None if self.meaningful is None else round(self.meaningful, 4),
                "eligible": self.eligible, "reasons": list(self.reasons), "certified": self.certified, "certification_expiry": self.expiry}


def score_table(table: Table, terms: dict[str, Term], entity_verdict: str | None) -> TableScore:
    """``entity_verdict``: check_entity's verdict when the table has an entity term, else None."""
    counts = {"mapped": 0, "not_relevant": 0, "obsolete": 0, "unmapped": 0, "invalid": 0}
    for column in table.columns:
        if column.counted:
            counts[column.state] += 1
    counted = sum(counts.values())
    covered = counts["mapped"] + counts["not_relevant"] + counts["obsolete"]
    coverage = covered / counted if counted else 0.0
    rest = counted - counts["not_relevant"] - counts["obsolete"]
    meaningful = counts["mapped"] / rest if rest else None
    reasons = []
    if table.onboarding_missing:
        reasons.append(f"not onboarded: {', '.join(table.onboarding_missing)} not set")
    if table.lifecycle not in (None, "Active"):
        reasons.append(f"lifecycle {table.lifecycle}: only Active tables are certified")
    if coverage < THRESHOLD:
        reasons.append(f"coverage {coverage:.0%} is below {THRESHOLD:.0%}")
    blocking = [f for f in table_findings(table, terms) if f.severity == "block"]
    reasons += [f"{f.rule}: {f.message} ({', '.join(f.columns)})" for f in blocking]
    if len(table.entity_terms) > 1:
        reasons.append("more than one entity term on the table")
    elif table.entity_terms and entity_verdict not in ("holds", "likely"):
        reasons.append(f"entity term {table.entity_terms[0]} does not hold ({entity_verdict or 'not checked'})")
    return TableScore(table.fqn, counted, counts["mapped"], counts["not_relevant"], counts["obsolete"], counts["unmapped"],
                      counts["invalid"], coverage, meaningful, not reasons, tuple(reasons), table.certification == CERTIFIED, table.certification_expiry,
                      table.lifecycle, table.onboarding_missing)


def totals(scores: list[TableScore]) -> dict:
    counted = sum(s.counted for s in scores)
    covered = sum(s.mapped + s.not_relevant + s.obsolete for s in scores)
    rest = counted - sum(s.not_relevant + s.obsolete for s in scores)
    return {"tables": len(scores), "columns": counted, "coverage": round(covered / counted, 4) if counted else 0.0,
            "meaningful_coverage": round(sum(s.mapped for s in scores) / rest, 4) if rest else None,
            "eligible": sum(s.eligible for s in scores), "certified": sum(s.certified for s in scores)}


def split_retired(tables: list[Table], include_retired: bool) -> tuple[list[Table], list[Table]]:
    """BR-7b: (in focus, left out). Retired tables are kept only when the owner asked for them."""
    if include_retired:
        return list(tables), []
    return [t for t in tables if not t.retired], [t for t in tables if t.retired]


def queue(scores: list[TableScore], one_step: dict[str, int], limit: int) -> list[dict]:
    """BR-21: tables to onboard first (by name), then not eligible ones: closest below the threshold first,
    then most columns one propagation away. A table not onboarded gets only its onboard item."""
    items = []
    for s in scores:
        if not s.onboarded:
            items.append({"kind": "onboard", "table": s.table, "missing": list(s.missing),
                          "actions": [f"onboard: confirm {', '.join(s.missing)} with the owner"], "_key": (0, False, 0.0, 0, s.table)})
            continue
        if s.eligible:
            continue
        gap = max(0.0, THRESHOLD - s.coverage)
        missing = max(0, math.ceil(THRESHOLD * s.counted - 1e-9) - (s.mapped + s.not_relevant + s.obsolete))
        actions = []
        if missing:
            actions.append(f"map or mark {missing} more column(s) to reach {THRESHOLD:.0%}")
        if one_step.get(s.table):
            actions.append(f"{one_step[s.table]} column(s) are one accepted propagation away")
        actions += [r for r in s.reasons if not r.startswith("coverage")]
        items.append({"kind": "improve", "table": s.table, "coverage": round(s.coverage, 4), "gap": round(gap, 4), "actions": actions,
                      "_key": (1, s.coverage >= THRESHOLD, gap, -one_step.get(s.table, 0), s.table)})
    items.sort(key=lambda i: i["_key"])
    for item in items:
        del item["_key"]
    return items[:max(1, limit)]


@dataclass(frozen=True)
class CertifyAction:
    table: str
    action: str  # set, remove, renew, keep, none
    reason: str


def certify_plan(scores: list[TableScore], now_ms: int) -> list[CertifyAction]:
    """BR-22: one level; removed at once when the rules fail; renewed within 7 days of expiry."""
    actions = []
    for s in scores:
        why = "; ".join(s.reasons) or "meets the glossary rules"
        if s.eligible and not s.certified:
            actions.append(CertifyAction(s.table, "set", why))
        elif s.certified and not s.eligible:
            actions.append(CertifyAction(s.table, "remove", why))
        elif s.certified and s.expiry is not None and s.expiry - now_ms <= RENEW_WITHIN_MS:
            actions.append(CertifyAction(s.table, "renew", "expires within 7 days"))
        else:
            actions.append(CertifyAction(s.table, "keep" if s.certified else "none", why))
    return actions
