"""The result every tool returns: ``result``, ``unknowns``, ``notes`` (FR-16)."""

from __future__ import annotations


class Collector:
    """Gathers unknowns and notes while a tool runs, without duplicates, in order."""

    def __init__(self) -> None:
        self.unknowns: list[str] = []
        self.notes: list[str] = []

    def unknown(self, text: str) -> None:
        if text not in self.unknowns:
            self.unknowns.append(text)

    def note(self, text: str) -> None:
        if text not in self.notes:
            self.notes.append(text)

    def envelope(self, result: object) -> dict:
        return {"result": result, "unknowns": list(self.unknowns), "notes": list(self.notes)}


def error(message: str, unknowns: list[str] | None = None) -> dict:
    return {"result": {"error": message}, "unknowns": list(unknowns or []), "notes": []}
