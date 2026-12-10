# Code Generation Plan: `release-changelog`

Unit: the whole intent, `20261210-release-changelog`. Worktree `../infra-changelog`, branch `release-changelog`. Documentation only: no code, Compose or image changes (NFR-4). Every claim needs a source (NFR-1), and no secret values appear (NFR-2).

## Pages in scope
- `README.md`.
- `docs/`: components, security, evolution, future-work.
- `docs/journeys/`: 4 pages.
- `docs/reference/`: 19 pages.
- New: `CHANGELOG.md`.
- Workflow: `.claude/skills/aidlc-workflows/references/deploy/deploy.md`.
- Canonical knowledge: `aidlc-docs/knowledge/opensource-lakehouse-infra/application-design.md`.

## Steps

### Step 1: Release facts (FR-1.5, FR-2)
- [x] Map each archived intent to the first branch containing it (`release-1.0`, `release-1.1`, main), with the intent's title and objective from its summary.
- [x] For each release, diff against the previous release:
  - `.env.example` keys;
  - `scripts/lakehouse.sh` commands;
  - Compose services, networks and volumes;
  - new credential files and inputs;
  - containers recreated at the first start (from the intents' deploy instructions).
- [x] From the companion repositories (read only, `gh`): what each delivered by each release date (sample-dp: TPC-H workload, tpch Ossie model; audit-dp: audit tables and models).
- [x] Output: `construction/release-changelog/release-facts.md`, the source table for Steps 2, 3 and 8.

*Done*: `construction/release-changelog/release-facts.md`: 55 intents mapped (42, 7, 6), per-release diffs from git, and the companion repositories' intents by date.

### Step 2: `CHANGELOG.md` (FR-1 to FR-4)
- [x] An intro: the format, where each release lives (branch and tag), and how entries are added (FR-5).
- [x] An "Unreleased" heading, empty after this intent merges, because this intent belongs to 1.2.
- [x] Release 1.2, "Semantic models, agents and BI", dated at the merge (written as the date of this intent; corrected in the handoff if the merge is on another day).
- [x] Release 1.1, "Observability enablement", 2026-12-03.
- [x] Release 1.0, "Initial stack", 2026-11-13: the stack as shipped, plus one line on the replaced early stack, linking `docs/evolution.md`.
- [x] Each release has:
  - a summary;
  - Added, Changed, Fixed, Security and Removed, each line linking its intent summary or summaries;
  - "Upgrading from …";
  - "Companion repositories".

*Done*: `CHANGELOG.md` with Unreleased, 1.2, 1.1 and 1.0. 1.0 has no upgrade notes (installing instead) and a "Before 1.0" note.

### Step 3: `docs/evolution.md` (FR-6)
- [x] Phase 5: hardening and supply chain (2026-11-12 to 11-13, release 1.0).
- [x] Phase 6: observability (2026-11-25 to 12-03, release 1.1).
- [x] Phase 7: semantic models, agent and BI (2026-12-03 to 12-10, release 1.2).
- [x] Each phase has an intro and a table of intent links.
- [x] Phase headings name their release, and a line links `CHANGELOG.md`. "What's next" is updated.
- [x] Add the 1.0-era intents that the page leaves out, only where they belong to an existing phase; checked against the summaries.

*Done*: a releases table, phases 5 to 7, and the 7 older intents the page left out (Airflow and Jenkins sign-in, repository rename, task parameters, MV promotion, documentation restructure, data products reference). Every archived intent is now linked.

### Step 4: Documentation review (FR-9)
- [x] Review each page in scope against main:
  - commands and options: `scripts/lakehouse.sh` and `scripts/`;
  - settings: `.env.example`;
  - versions: image pins and Dockerfiles;
  - services, networks, ports and memory: `compose.*.yml`;
  - limitations and security risks: the current code and the latest intents;
  - navigation: README contents and "All documentation" against the files that exist.
- [x] Output: `construction/release-changelog/documentation-review.md`, a findings table (page, finding, source, fix or follow-up).
- [x] Fix every documentation finding. A finding that needs a code change becomes a follow-up in Step 6.
- [x] A finding that corrects a fact also stated in a canonical functional design is listed in the review table and updated there too, before the change (inventory: RETAIN or UPDATE).

*Done*: `construction/release-changelog/documentation-review.md`, findings R-1 to R-12 (R-1 to R-10 fixed here, R-11 and R-12 in Steps 5 and 6) and code findings C-1 to C-5, recorded as follow-ups. No functional design needed a change.

### Step 5: README (FR-7, FR-1.1)
- [x] Architecture diagram:
  - LibreChat, with its MCP servers, and Metabase, with its sync, as optional applications;
  - their edges: people's browsers, StarRocks (agent and BI networks), Keycloak or LDAP sign-in, and the product repositories for the semantic models;
  - the diagram's surrounding text updated to match;
  - the Mermaid syntax validated.
- [x] Contents and "All documentation" link `CHANGELOG.md`.
- [x] The future-work list matches Step 6.

*Done*: an "Optional modules" group in the diagram, with LibreChat and its MCP servers, and Metabase and its sync. LDAP was already in it. The text alternative, contents and "All documentation" were updated. No Mermaid CLI is installed, so the diagram was checked by hand (unique IDs, quoted labels).

### Step 6: `docs/future-work.md` (FR-8)
- [x] Check each item of "Platform improvements already identified" against the code and archives; remove done items, noting where they were delivered (Step 2 lists them there).
- [x] Add:
  - Metabase Models (already present; kept);
  - the `lakehouse_starrocks` port check;
  - review findings that need code.
- [x] Remove the `aidlc-state.md` pointer and say this page is the list.

*Done*: 13 follow-ups, each with its source; all five earlier ones are still open (checked in code). The `aidlc-state.md` pointer was removed here and in `docs/reference/aidlc.md`, and the README list was synced.

### Step 7: Upkeep (FR-5)
- [x] `docs/reference/aidlc.md` describes:
  - the change log;
  - each intent adding its lines under "Unreleased" before closing;
  - a release cut renaming "Unreleased" and creating `release-x.y` and the tag `vx.y`.
- [x] Deploy reference (`deploy.md`), "Required output: PR request": a "Change log" item, the lines added under Unreleased in `CHANGELOG.md`.

*Done*: "The change log" section and table rows in `docs/reference/aidlc.md`, and a Change log item in the Deploy reference (`.agents/...`; `.claude/skills/aidlc-workflows` is a symlink to it).

### Step 8: Canonical knowledge (inventory)
- [x] `application-design.md`, documentation paragraph:
  - `CHANGELOG.md`;
  - release branches and tags;
  - the upkeep rule;
  - `future-work.md` as the only list of follow-ups;
  - the archive links brought up to date with phases 5 to 7.
- [x] Functional designs: only where Step 4 found a wrong fact, as listed.

*Done*: the documentation paragraph in `application-design.md`. Its stale "most recently" archive list was replaced by pointers to the evolution page and the change log.

### Step 9: Self-check before Build and Test
- [x] `scripts/verify/docs-links.py` is clean.
- [x] Search the changed pages for anything secret-like (keys, tokens, passwords other than the published `ChangeM3!`).
- [x] Tick the plan's steps with *Done* notes, and update the state and audit.

*Done*: `docs-links.py README.md docs CHANGELOG.md`: 29 files; the only failures are 3 links to this intent's archive summary, which closure creates. No secret values in the diff. Host suite: 1152 passed, 6 skipped.

## Not in this plan
Code fixes (recorded as follow-ups); creating the branch and tags (the user does this, from the handoff); the companion repositories (read only).
