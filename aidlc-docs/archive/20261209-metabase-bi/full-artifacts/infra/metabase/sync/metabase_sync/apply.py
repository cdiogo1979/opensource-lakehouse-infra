"""Apply actions with failure isolation (BR-8.5) and record the cycle's outcome (BR-9.2)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from .mapping import Skip
from .metabase_api import MetabaseError, MetabaseUnreachable

MAX_SKIPS = 200
COUNTERS = ("created", "updated", "archived", "skipped")


@dataclass
class Recorder:
    counts: dict[str, dict[str, int]] = field(default_factory=dict)
    skips: list[dict[str, str]] = field(default_factory=list)
    skipped_total: int = 0
    errors: list[str] = field(default_factory=list)

    def count(self, scope: str, counter: str, amount: int = 1) -> None:
        self.counts.setdefault(scope, dict.fromkeys(COUNTERS, 0))[counter] += amount

    def skip(self, scope: str, skips: list[Skip]) -> None:
        for item in skips:
            self.count(scope, "skipped")
            self.skipped_total += 1
            if len(self.skips) < MAX_SKIPS:
                self.skips.append({"scope": scope, "key": item.key, "reason": item.reason})

    def attempt(self, scope: str, action: Callable[..., Any], *args: Any, counter: str | None = None) -> tuple[bool, Any]:
        """Run one action; a refusal is recorded and the cycle goes on. Unreachable ends the cycle."""
        try:
            result = action(*args)
        except MetabaseUnreachable:
            raise
        except MetabaseError as error:
            self.errors.append(f"{scope}: {error}")
            return False, None
        if counter:
            self.count(scope, counter)
        return True, result

    def result(self, aborted: bool) -> str:
        if aborted:
            return "failed"
        return "partial" if self.errors else "ok"
