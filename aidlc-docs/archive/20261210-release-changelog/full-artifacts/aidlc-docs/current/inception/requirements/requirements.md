# Requirements: Release Change Log (`20261210-release-changelog`)

## Intent analysis
- **User request**: "create a new intent to add to the documentation a change log for the release branches (older). release 1.0 - initial stack, release 1.1 - observability enablement, current - semantic models, agents (libre chat) and bi (metabase). ask any questions you find relevant to ensure the current documentation is also complete"
- **Request type**: Enhancement (documentation).
- **Scope**: system-wide documentation (`CHANGELOG.md`, `README.md`, `docs/`, the AI-DLC Deploy reference); no code, Compose or image changes.
- **Complexity**: Moderate. The text is simple, but the facts per release must be checked against the release branches.
- **Depth**: Standard. Answers: `requirement-verification-questions.md` (2026-12-10, all recommended options).

## Inputs
| Release | Branch head | Archived intents |
|---|---|---|
| 1.0 | `origin/release-1.0`, 9635342, 2026-11-13 | 42 (2026-10-23 to 11-13) |
| 1.1 | `origin/release-1.1`, 1508f03, 2026-12-03 | +7 (11-25 to 12-03) |
| 1.2 | `main` at this intent's merge | +6 (12-03 to 12-09), plus this intent |

Each intent's `aidlc-docs/archive/<id>/intent-summary.md`; the companion repositories `opensource-lakehouse-sample-dp` and `opensource-lakehouse-audit-dp`.

## FR-1 Change log (`CHANGELOG.md`, Q1, Q2, Q5)
1. A new `CHANGELOG.md` at the repository root, linked from the README contents and "All documentation".
2. Newest release first, and an "Unreleased" heading at the top for later intents.
3. Each release has:
   - a heading with the version, title and date, and the release branch and tag;
   - a short summary;
   - the user-visible changes, grouped as Added, Changed, Fixed, Security and Removed (empty groups left out), each line linking the intent summary or summaries in `aidlc-docs/archive/`;
   - upgrade notes (FR-2);
   - a companion repositories line (FR-3).
4. The releases:
   - **1.0, the initial stack** (2026-11-13). It describes the stack as shipped: Keycloak and LDAP, Polaris, RustFS, JupyterHub, Airflow, StarRocks, Jenkins; data products from YAML; the DAG factory; streaming checkpoints; MV promotion; image hardening and vulnerability scans. The replaced early stack (Hive, Kerberos, Dremio, FreeIPA) gets one line linking `docs/evolution.md`.
   - **1.1, observability enablement** (2026-12-03): audit capture for StarRocks, Polaris and Airflow, Spark lineage, Airflow run hygiene, apk version pins, and the observability reference.
   - **1.2, semantic models, agents and BI** (the date of this intent's merge): the LibreChat data agent with the semantic models, Metabase BI, and the fixes merged since 1.1. This change log and the documentation review are also part of 1.2.
5. Every line is checked against the intent summary and the release branch it names. A change appears in the release whose branch first contains it.

## FR-2 Upgrade notes (Q6)
1. For 1.1 and 1.2, "Upgrading from <previous>": the steps and effects a running platform sees, including:
   - new or changed `.env` keys (from `.env.example` at each branch);
   - new secrets or inputs (for example the Anthropic key, as an input only, never a value);
   - containers or volumes recreated on the first start;
   - new commands;
   - stopping the platform before switching branches.
2. For 1.0: a fresh-install note pointing to the README quick start.

## FR-3 Companion repositories (Q7)
One line per release naming what `opensource-lakehouse-sample-dp` and `opensource-lakehouse-audit-dp` delivered for it (for example the TPC-H workload and the tpch Ossie model; the audit tables and models), with links to the repositories. No change logs are started there.

## FR-4 Releases and tags (Q3, Q4)
1. The change log names the branches `release-1.0`, `release-1.1` and `release-1.2`, and the tags `v1.0`, `v1.1` and `v1.2`.
2. Creating and pushing the `release-1.2` branch and the three tags is the user's step after the merge. The Deploy handoff lists the exact commands: tags on the release branch heads, and `release-1.2` and `v1.2` at the merge commit.

## FR-5 Keeping it current (Q8)
1. `docs/reference/aidlc.md` says that each intent adds its lines under "Unreleased" in `CHANGELOG.md` before it closes, and that cutting a release renames "Unreleased" to the version.
2. The AI-DLC Deploy reference (`.claude/skills/aidlc-workflows/references/deploy/deploy.md`) adds to the PR request's required content: the `CHANGELOG.md` lines this change adds under Unreleased.

## FR-6 Platform evolution (Q9)
`docs/evolution.md` gains phases for the 24 intents since 2026-11-12, each phase naming its release and linking each intent summary:
- 5: hardening and supply chain (1.0);
- 6: observability (1.1);
- 7: semantic models, agent and BI (1.2).

"What's next" is updated, and the page and the change log link to each other.

## FR-7 README architecture diagram (Q10)
The README diagram adds LibreChat (with its MCP servers) and Metabase (with its sync) as optional applications, connected to StarRocks and to identity as they actually are. The diagram's text alternative or legend is updated to match. The capture flows stay in the observability reference.

## FR-8 One list of follow-ups (Q11)
1. `docs/future-work.md` becomes the only list of follow-ups.
2. Each item is checked against the code and the archives. Done items are removed and named in the change log where they were delivered; still-open items stay.
3. Two items are added:
   - Metabase Models;
   - the `lakehouse_starrocks` port check (`'¹'` raises a ValueError).
4. The pointer to `aidlc-state.md` is removed. The README future-work list matches the page.

## FR-9 Documentation review with fixes (Q12)
1. Every page under `docs/` and the README is checked against the code at main:
   - commands and options against `scripts/lakehouse.sh` and `scripts/`;
   - settings against `.env.example`;
   - versions against the image pins;
   - services, networks, ports and memory against the Compose files;
   - limitations and security risks against the current state;
   - links and anchors (`scripts/verify/docs-links.py`).
2. The findings go in a table in the intent (page, finding, fix), and every finding is fixed in this intent. Anything that needs a code change is recorded as a follow-up (FR-8) instead.
3. The canonical knowledge is updated where the review changes a documented fact (DOC-01).

## Non-functional requirements
- **NFR-1 Accuracy**: no claim without a source: an intent summary, a branch, or the code. Dates and commits come from git.
- **NFR-2 Secrets**: no secret values, keys or passwords in any page, except the published default `ChangeM3!` that the README already names.
- **NFR-3 Style**: the existing doc style (plain language, short sentences, tables), relative links, and `docs-links.py` clean.
- **NFR-4 No runtime change**: the running platform is not touched; work happens in the `../infra-changelog` worktree.

## Extensions
Security No, PBT No, Resiliency No (Q13 to Q15): a documentation-only intent.

## Out of scope
- Code fixes found by the review (recorded as follow-ups).
- Change logs in the companion repositories.
- GitHub release pages.
- Creating the branch and tags; the user runs these from the handoff.
