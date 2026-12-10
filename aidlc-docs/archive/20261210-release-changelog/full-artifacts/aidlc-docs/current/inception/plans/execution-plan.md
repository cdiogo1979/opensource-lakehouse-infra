# Execution Plan: Release Change Log (`20261210-release-changelog`)

## Current Status
- **Lifecycle Phase**: INCEPTION
- **Current Stage**: Workflow Planning Complete
- **Next Stage**: Code Generation (planning part, then generation)
- **Status**: Awaiting approval

## Detailed Analysis Summary

### Transformation scope
Documentation only: no architectural change. New file `CHANGELOG.md`; changes to `README.md`, `docs/` (evolution, future work, AI-DLC reference and whatever the review finds), the AI-DLC Deploy reference in `.claude/skills/aidlc-workflows/references/deploy/deploy.md`, and the canonical application design's documentation paragraph.

### Change impact assessment
- **Users**: readers get a release history, upgrade notes and corrected pages; no change to the running platform.
- **Structure**: one new root document and a README contents entry.
- **Data, APIs, infrastructure, security**: none. The pages must reveal no secret values (NFR-2).
- **Release**: after the merge, the user creates `release-1.2` and the tags `v1.0`, `v1.1` and `v1.2` (FR-4).
- **Workflow**: the Deploy reference gains a change log line, so later intents carry the change log forward (FR-5).

### Component relationships
| Source of facts | Used for |
|---|---|
| `origin/release-1.0`, `origin/release-1.1`, main | which release first contains each intent; `.env.example` and commands per release (upgrade notes) |
| `aidlc-docs/archive/*/intent-summary.md` | change log lines and evolution phases |
| `scripts/`, `.env.example`, `compose.*.yml`, Dockerfiles | the documentation review (FR-9) |
| companion repositories (read only, through `gh`) | the companion line per release (FR-3) |

### Risk assessment
- **Risk level**: Low. Text only, and a rollback is a revert.
- **Main risk**: wrong claims (a change placed in the wrong release, a stale command).
  - Mitigation: every line sourced from a branch or a summary (NFR-1), and a fact-check pass in Build and Test.

## Workflow Visualization

```mermaid
flowchart TD
    Start(["User request"])
    subgraph INCEPTION["INCEPTION PHASE"]
        WD["Workspace Detection<br/>COMPLETED"]
        RE["Reverse Engineering<br/>SKIP"]
        RA["Requirements Analysis<br/>COMPLETED"]
        US["User Stories<br/>SKIP"]
        WP["Workflow Planning<br/>IN PROGRESS"]
        AD["Application Design<br/>SKIP"]
        UG["Units Generation<br/>SKIP"]
    end
    subgraph CONSTRUCTION["CONSTRUCTION PHASE"]
        FD["Functional Design<br/>SKIP"]
        NFR["NFR Requirements and Design<br/>SKIP"]
        ID["Infrastructure Design<br/>SKIP"]
        CG["Code Generation<br/>EXECUTE"]
        BT["Build and Test<br/>EXECUTE"]
    end
    subgraph DEPLOY["DEPLOY PHASE"]
        DH["Deploy handoff<br/>EXECUTE"]
    end
    End(["Intent closure"])
    Start --> WD --> RE --> RA --> US --> WP --> AD --> UG --> FD --> NFR --> ID --> CG --> BT --> DH --> End

    style WD fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style RA fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style WP fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style CG fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style BT fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style DH fill:#4CAF50,stroke:#1B5E20,stroke-width:3px,color:#fff
    style RE fill:#BDBDBD,stroke:#424242,stroke-width:2px,stroke-dasharray: 5 5,color:#000
    style US fill:#BDBDBD,stroke:#424242,stroke-width:2px,stroke-dasharray: 5 5,color:#000
    style AD fill:#BDBDBD,stroke:#424242,stroke-width:2px,stroke-dasharray: 5 5,color:#000
    style UG fill:#BDBDBD,stroke:#424242,stroke-width:2px,stroke-dasharray: 5 5,color:#000
    style FD fill:#BDBDBD,stroke:#424242,stroke-width:2px,stroke-dasharray: 5 5,color:#000
    style NFR fill:#BDBDBD,stroke:#424242,stroke-width:2px,stroke-dasharray: 5 5,color:#000
    style ID fill:#BDBDBD,stroke:#424242,stroke-width:2px,stroke-dasharray: 5 5,color:#000
    style Start fill:#CE93D8,stroke:#6A1B9A,stroke-width:3px,color:#000
    style End fill:#CE93D8,stroke:#6A1B9A,stroke-width:3px,color:#000
    linkStyle default stroke:#333,stroke-width:2px
```

Text alternative: Workspace Detection, Requirements Analysis and Workflow Planning run in Inception. Reverse Engineering, User Stories, Application Design and Units Generation are skipped. In Construction, Functional Design, the NFR stages and Infrastructure Design are skipped; Code Generation and Build and Test run. The Deploy handoff follows, then intent closure.

## Phases to Execute

### INCEPTION PHASE
- [x] Workspace Detection: done
- [x] Reverse Engineering: SKIP. Canonical knowledge is current after the Metabase BI closure.
- [x] Requirements Analysis: done, approved 2026-12-10
- [x] User Stories: SKIP. Documentation for readers whose needs the requirements already state.
- [x] Workflow Planning: this plan
- [ ] Application Design: SKIP. No components or interfaces.
- [ ] Units Generation: SKIP. One unit, `release-changelog`.

### CONSTRUCTION PHASE
- [ ] Functional Design: SKIP. No business logic. The change log's structure is fixed in FR-1, and the review method in FR-9.
- [ ] NFR Requirements, NFR Design: SKIP. The NFRs are editorial (accuracy, no secrets, style) and checked in Build and Test.
- [ ] Infrastructure Design: SKIP. No infrastructure.
- [ ] Code Generation: EXECUTE. A plan with steps, approved first. Its steps:
  1. Release facts: the intent-to-release map, and `.env.example`, commands and recreated containers per branch.
  2. `CHANGELOG.md`: 1.0, 1.1, 1.2 and Unreleased, with upgrade notes and companion lines.
  3. `docs/evolution.md`: phases 5 to 7.
  4. Documentation review: the findings table, then the fixes.
  5. README: diagram, contents link, future-work list.
  6. `docs/future-work.md`: one list of follow-ups.
  7. Upkeep: `docs/reference/aidlc.md` and the Deploy reference.
  8. Canonical knowledge.
- [ ] Build and Test: EXECUTE.
  - `docs-links.py` and the host test suite (some tests read docs and the skill);
  - a fact-check pass: each change log line against its intent summary and branch, and each upgrade note against the branch diff;
  - a search for secret values in the changed pages.

### DEPLOY PHASE
- [ ] Deploy handoff: EXECUTE. `pr_request.md`, plus `deploy_instructions.md` with the commands for the user to create `release-1.2` and the three tags after the merge.

## Canonical Knowledge Impact Inventory
| Path | Action | Requirement | Reason |
|---|---|---|---|
| `aidlc-docs/knowledge/opensource-lakehouse-infra/application-design.md` | UPDATE | FR-1, FR-5, FR-8 | Its documentation paragraph lists the landing pages and the archive links. It gains `CHANGELOG.md`, the release branches and tags, the upkeep rule, and `future-work.md` as the one list of follow-ups. |
| `aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/*.md` (11 files) | RETAIN, or UPDATE where the review finds a wrong fact | FR-9 | The FR-9 review works on user docs. A fact it corrects that a functional design also states is corrected there too (DOC-01), and the plan lists it before the change. |
| `aidlc-docs/knowledge/` change log or release design | not created | none | The change log is a user document, not a component. |

## Package Change Sequence
One repository, one branch (`release-changelog`). The companion repositories are only read.

## Estimated Timeline
Code Generation is the largest stage, because of the review of about 30 pages. Then Build and Test and the handoff.

## Success Criteria
- `CHANGELOG.md` with 1.0, 1.1 and 1.2. Every line links an intent summary and sits in the release whose branch first contains it, and each release has upgrade notes and a companion line.
- `evolution.md` reaches 2026-12-10. The README diagram shows LibreChat and Metabase. `future-work.md` is the only list of follow-ups.
- Every review finding is fixed or recorded as a follow-up.
- The links are clean, the host tests show no new failures, and the pages contain no secrets.
- The handoff gives the branch and tag commands.
