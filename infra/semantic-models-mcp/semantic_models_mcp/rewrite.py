"""Rewrite a semantic model's production object names to another environment's (pure).

Product repositories name production objects in their semantic models, for example
``lakehouse.default_lh.tpch_orders``. For uat the same tables live in
``lakehouse_uat.default_lhuat``. A rewrite maps each production prefix to the target
environment's prefix wherever it starts a qualified name: not preceded by an identifier
character, a dot or a backtick, and followed by a dot. Backtick-quoted parts are matched
the same way. Rewriting to production is the identity.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

_IDENT = r"[A-Za-z0-9_$]"


@dataclass(frozen=True)
class Prefix:
    """A qualified prefix such as ``lakehouse.default_lh`` (catalog and database)."""

    parts: tuple[str, ...]

    @classmethod
    def of(cls, *parts: str) -> "Prefix":
        if not parts or any(not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_$]*", part) for part in parts):
            raise ValueError(f"invalid identifier prefix: {parts!r}")
        return cls(tuple(parts))

    def text(self) -> str:
        return ".".join(self.parts)

    def pattern(self) -> re.Pattern[str]:
        # Each part may be written bare or in backticks; parts are joined by dots.
        part_patterns = [rf"(?:`{re.escape(part)}`|{re.escape(part)}(?!{_IDENT}))" for part in self.parts]
        return re.compile(rf"(?<![A-Za-z0-9_$.`])" + r"\.".join(part_patterns) + r"(?=\.)")


def rewrite_text(text: str, mapping: dict[Prefix, Prefix]) -> str:
    """Replace every production prefix in ``text`` with its target, in one pass."""
    pairs = [(source, target) for source, target in mapping.items() if source != target]
    if not pairs or not text:
        return text
    # One combined pattern so a replacement is never rewritten again by a later pair.
    alternatives = []
    targets: dict[str, Prefix] = {}
    for index, (source, target) in enumerate(pairs):
        group = f"p{index}"
        alternatives.append(f"(?P<{group}>{source.pattern().pattern})")
        targets[group] = target
    combined = re.compile("|".join(alternatives))

    def replace(match: re.Match[str]) -> str:
        return targets[match.lastgroup].text()  # type: ignore[index]

    return combined.sub(replace, text)


def rewrite_value(value: Any, mapping: dict[Prefix, Prefix]) -> Any:
    """Rewrite every string inside a parsed YAML value; keys are left alone."""
    if isinstance(value, str):
        return rewrite_text(value, mapping)
    if isinstance(value, list):
        return [rewrite_value(item, mapping) for item in value]
    if isinstance(value, dict):
        return {key: rewrite_value(item, mapping) for key, item in value.items()}
    return value


def contains_prefix(text: str, prefix: Prefix) -> bool:
    return prefix.pattern().search(text) is not None
