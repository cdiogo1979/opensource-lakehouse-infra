# Build and Test Summary: Release Change Log

## Build
Documentation only; nothing to build. The platform was not touched.

## Unit checks
- **Links**: `docs-links.py README.md docs CHANGELOG.md`, 29 files. The only failures are the 3 links to `aidlc-docs/archive/20261210-release-changelog/intent-summary.md` (`CHANGELOG.md` lines 34 and 45, `docs/evolution.md`), which closure creates; they are re-checked after closure.
- **Host suite**: 1152 passed, 6 skipped, 0 failed. The two failures seen before outside this intent (the macOS case collision and the Hypothesis port finding) did not occur in this run; both stay recorded as follow-ups.
- **Secrets**: no keys, tokens or passwords in the diff.

## Fact check
| Check | Result |
|---|---|
| Each intent linked under a release sits in the first branch containing it | 0 wrong placements (a script over `CHANGELOG.md` and the branches' archives) |
| Every archived intent is linked in `docs/evolution.md` | All 55 |
| Every intent since the 1.0 stack is in `CHANGELOG.md` | All but `20261110-repository-rename`, left out on purpose: 1.0 describes the stack as shipped, with the new names. The pre-1.0 stack (2026-10-23 to 10-27) is covered by the "Before 1.0" note. |
| Upgrade notes against the branch diffs and deploy documents | Match `release-facts.md`: 1.0 to 1.1 adds no `.env` keys and the command `rotate-lineage-keys`; 1.1 to 1.2 adds 4 keys with Compose defaults and the FE default from 2g to 3g |
| Spot checks | Four roles per product, three buckets, five bootstrap users, StarRocks audit 7 days, Polaris audit 30 days, Airflow task logs 30 days, models refreshed every 15 minutes (900 s): all match the reference pages |
| Review findings | R-1 to R-12 fixed; C-1 to C-5 recorded in `docs/future-work.md` |

## Not checked
- **Mermaid rendering of the README diagram**: no Mermaid CLI on this machine. It was checked by hand (unique node and subgraph IDs, quoted edge labels) and is checked on GitHub after the push.
- **The new release-1.2 branch and the tags**: created by the user after the merge (Deploy handoff).

## Overall
Ready for the Build and Test gate.
