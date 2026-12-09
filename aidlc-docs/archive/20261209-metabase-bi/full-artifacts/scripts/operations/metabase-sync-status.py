#!/usr/bin/env python3
"""Print the Metabase sync's last cycle from its state.json on stdin (BR-9.4).

Shows when it ran, the result, the counts per connection, and the first skips and errors.
The state holds no secrets; nothing else is read.
"""

from __future__ import annotations

import json
import sys

SHOWN = 10


def render(state: dict) -> str:
    cycle = state.get("last_cycle")
    if not cycle:
        return "Metabase sync: no cycle has run yet."
    lines = [f"Metabase sync: last cycle {cycle.get('result')} (started {cycle.get('started')}, finished {cycle.get('finished')})."]
    for name, counts in sorted((cycle.get("connections") or {}).items()):
        lines.append(f"  {name:<22} created {counts.get('created', 0)}, updated {counts.get('updated', 0)}, "
                     f"archived {counts.get('archived', 0)}, skipped {counts.get('skipped', 0)}")
    skips = cycle.get("skips") or []
    if skips:
        lines.append(f"  Skipped ({cycle.get('skipped_total', len(skips))}; first {min(SHOWN, len(skips))}):")
        lines += [f"    {item.get('scope')}: {item.get('key')}: {item.get('reason')}" for item in skips[:SHOWN]]
    errors = cycle.get("errors") or []
    if errors:
        lines.append(f"  Errors ({len(errors)}):")
        lines += [f"    {error}" for error in errors[:SHOWN]]
    return "\n".join(lines)


def main() -> int:
    text = sys.stdin.read()
    if not text.strip():
        print("Metabase sync: no cycle has run yet.")
        return 0
    try:
        state = json.loads(text)
    except ValueError:
        print("Metabase sync: the state file is unreadable.")
        return 1
    print(render(state))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
