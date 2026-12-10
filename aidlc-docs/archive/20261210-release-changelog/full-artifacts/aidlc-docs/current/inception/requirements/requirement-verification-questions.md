# Requirement Verification Questions: Release Change Log

Intent `20261210-release-changelog`. Answered 2026-12-10 through the question wizard (all recommended options). A recommendation follows each question.

**What exists today:**

| Release | Branch head | Intents | What it holds |
|---|---|---|---|
| 1.0 | `origin/release-1.0`, 9635342, 2026-11-13 | 42 (2026-10-23 to 11-13) | The stack: Keycloak and LDAP, Polaris, RustFS, JupyterHub, Airflow, StarRocks, Jenkins; data products from YAML; the DAG factory; streaming checkpoints; MV promotion; image hardening and vulnerability scans |
| 1.1 | `origin/release-1.1`, 1508f03, 2026-12-03 | +7 (11-25 to 12-03) | StarRocks, Polaris and Airflow audit capture; Spark OpenLineage capture; Airflow run hygiene; apk version pins; the observability reference |
| main | 44cd5bc, 2026-12-09 | +6 (12-03 to 12-09) | LibreChat data agent with semantic models; Metabase BI; DAG one active run; StarRocks FE memory; broker run reconcile; DAG processor callback stats |

There are no git tags. `docs/evolution.md` tells the history by phase, but it stops at 2026-11-11.

## Part A: the change log

## Question 1
Where should the change log live?

A) `CHANGELOG.md` at the repository root, linked from the README's contents and "All documentation"

B) `docs/changelog.md`, linked from the README's "All documentation", next to Platform evolution

C) A "Releases" section inside `docs/evolution.md`

X) Other (please describe after [Answer]: tag below)

[Answer]: A

Recommendation: A. A root `CHANGELOG.md` is where readers and GitHub look first.

## Question 2
How much detail should each release entry have?

A) A short summary, then the user-visible changes grouped as Added, Changed, Fixed, Security and Removed, each line linking to its intent summary in `aidlc-docs/archive/`, then upgrade notes

B) A short summary and a bulleted highlights list, without links to intents

C) One line per intent, in date order, linking to the intent summary

X) Other (please describe after [Answer]: tag below)

[Answer]: A

Recommendation: A. Readers see what changed for them, and the intent summaries keep the detail.

## Question 3
What should the current work on main be called?

A) "Unreleased (planned 1.2): semantic models, agents and BI", until a `release-1.2` branch is cut

B) "1.2: semantic models, agents and BI", and you cut `release-1.2` from main after this intent merges (I list the commands in the handoff)

C) "Current (main)"

X) Other (please describe after [Answer]: tag below)

[Answer]: B

Recommendation: B. The content is complete and in use, and a branch makes it match 1.0 and 1.1. A is the choice if you want more on main before cutting it.

## Question 4
Should the releases also get git tags?

A) No, the change log names the release branches and their head commits

B) Yes: tags `v1.0` and `v1.1` on the branch heads (and `v1.2` if Question 3 is B), pushed by you after the merge; the handoff lists the commands

X) Other (please describe after [Answer]: tag below)

[Answer]: B

Recommendation: B. Tags give fixed points for GitHub releases and comparisons, even if a release branch later gets fixes.

## Question 5
How should release 1.0 describe the stack, given that the first intents (Hive, Kerberos, Dremio, FreeIPA) were replaced before 1.0?

A) Describe the stack as shipped in 1.0, and leave the earlier attempts to `docs/evolution.md`, with a link

B) List every intent since 2026-10-23, including those whose results were replaced

X) Other (please describe after [Answer]: tag below)

[Answer]: A

Recommendation: A.

## Question 6
Should each release have upgrade notes from the one before? Examples: new `.env` keys (`STARROCKS_AGENT_SUBNET`, `STARROCKS_BI_SUBNET`, `METABASE_HOST_PORT`), new secrets such as the Anthropic key, containers recreated on the first start, and "stop the platform before switching branches".

A) Yes, an "Upgrading from <previous>" list per release, checked against `.env.example` and the scripts at each branch

B) No, only the changes

X) Other (please describe after [Answer]: tag below)

[Answer]: A

Recommendation: A.

## Question 7
Some of each release was delivered in the companion repositories: the tpch semantic model and the TPC-H workload in `opensource-lakehouse-sample-dp`, and the audit data product's tables and Ossie models in `opensource-lakehouse-audit-dp`. How should the change log treat them?

A) One "Companion repositories" line per release, naming what those repositories delivered with links to them, without their own change logs

B) This repository only

C) Also start change logs in those two repositories (separate intents there)

X) Other (please describe after [Answer]: tag below)

[Answer]: A

Recommendation: A. Observability (1.1) and semantic models (main) make sense only together with those repositories.

## Question 8
How should the change log stay current after this intent?

A) Each intent adds its lines under "Unreleased" before it closes: add this to the AI-DLC page (`docs/reference/aidlc.md`) and to the Deploy handoff checklist in `pr_request.md`

B) Only when a release branch is cut

X) Other (please describe after [Answer]: tag below)

[Answer]: A

Recommendation: A. Writing an entry later from the archive costs more than one line per intent.

## Part B: completeness of the current documentation

## Question 9
`docs/evolution.md` stops at Phase 4 (2026-11-11), so it lacks the 24 intents since 2026-11-12: the vulnerability and image work of 11-12 and 11-13, audit capture and lineage, run hygiene, the agent and BI. What should happen to it?

A) Add the missing phases (5: hardening and supply chain, 6: observability, 7: semantic models, agent and BI), each naming its release; keep the phase tables

B) Keep the phases up to 1.0 and point to the change log for everything after

X) Other (please describe after [Answer]: tag below)

[Answer]: A

Recommendation: A. The evolution page explains why, the change log says what, and each links to the other.

## Question 10
The README architecture diagram has neither LibreChat nor Metabase, LDAP, or the audit and lineage capture (StarRocks audit loader, Polaris events, Airflow export, Spark lineage bucket). What should happen to it?

A) Add them: LibreChat and Metabase as optional applications, LDAP under identity, and the capture flows into the audit data product

B) Add only the two optional modules; keep the diagram small

C) Leave it

X) Other (please describe after [Answer]: tag below)

[Answer]: B

Recommendation: B. The audit and lineage flows already have a diagram in the observability reference; the README diagram should show every service a person opens.

## Question 11
Follow-ups are split: the README's future-work list lacks Metabase Models, and `docs/future-work.md` says their status is in `aidlc-state.md`, which only holds the open intent. Older follow-ups, such as the reconciler identity, may also be done or outdated. What should happen?

A) Make `docs/future-work.md` the one list of follow-ups: check each against the code and archives, mark or remove those done, add Metabase Models and the `lakehouse_starrocks` port check, drop the `aidlc-state.md` pointer, and sync the README list

B) Only add Metabase Models to the README list

X) Other (please describe after [Answer]: tag below)

[Answer]: A

Recommendation: A.

## Question 12
How wide should the completeness check be?

A) A systematic review in this intent, with fixes: every page under `docs/` and the README checked against the code. That covers commands against `lakehouse.sh` and `scripts/`, settings against `.env.example`, versions against image pins, services and networks against the Compose files, and limitations and security risks against the current state. Findings go in a review table in the intent, and everything wrong is fixed

B) Only the gaps in Questions 9 to 11

C) Review and report in this intent; fixes in a later intent

X) Other (please describe after [Answer]: tag below)

[Answer]: A

Recommendation: A. The project is docs-only and has a check for every page (`docs-links.py`). Two gaps appeared in two days (the modules table, the diagram).

## Part C: workflow extensions

## Question 13: Security Extensions
Should security extension rules be enforced for this intent?

A) Yes: enforce all SECURITY rules as blocking constraints (recommended for production-grade applications)

B) No: skip all SECURITY rules (suitable for PoCs, prototypes, and experimental projects)

X) Other (please describe after [Answer]: tag below)

[Answer]: B

Recommendation: B. The intent changes documentation only; the review still checks that the docs reveal no secrets.

## Question 14: Property-Based Testing Extension
Should property-based testing (PBT) rules be enforced for this intent?

A) Yes: enforce all PBT rules as blocking constraints

B) Partial: enforce PBT rules only for pure functions and serialization round-trips

C) No: skip all PBT rules (suitable for documentation and thin integration work)

X) Other (please describe after [Answer]: tag below)

[Answer]: C

Recommendation: C. No code changes.

## Question 15: Resiliency Extensions
Should the resiliency baseline be applied to this intent?

A) Yes: apply the resiliency baseline as directional best practices and design-time guidance

B) No: skip the resiliency baseline

X) Other (please describe after [Answer]: tag below)

[Answer]: B

Recommendation: B.
