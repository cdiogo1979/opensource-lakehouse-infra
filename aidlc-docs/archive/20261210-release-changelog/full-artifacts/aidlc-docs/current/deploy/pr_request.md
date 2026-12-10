# Add the release change log and bring the documentation up to date

## Problem
The platform has two release branches, `release-1.0` and `release-1.1`, and a third release's worth of work on `main`. Nothing said what each release contains or how to upgrade between them. The history page (`docs/evolution.md`) stopped at 2026-11-11, and some pages no longer matched the code.

## Solution
- **`CHANGELOG.md`**, a new file at the root, newest first:
  - **1.2, semantic models, agents and BI**: the LibreChat data agent, Metabase BI, and the Airflow and StarRocks fixes since 1.1.
  - **1.1, observability enablement**: audit capture for StarRocks, Polaris and Airflow, Spark lineage, Airflow run hygiene, and the observability reference.
  - **1.0, initial stack**: as shipped, with one line on the replaced pre-1.0 stack.

  Each release has its changes grouped as Added, Changed, Fixed and Security, each linking its intent summary. It also has upgrade steps checked against the branch diffs, and a line on what the sample and audit data-product repositories delivered.
- **Keeping it current**: every intent adds its lines under "Unreleased" before it closes. `docs/reference/aidlc.md` describes this and how to cut a release, and the AI-DLC Deploy reference asks for the lines in each pull request.
- **History**: `docs/evolution.md` gains a releases table and phases 5 to 7, and now links all 55 intents.
- **Documentation review** against the code. Twelve findings are fixed:
  - StarRocks memory is about 7 GiB, not 6 GB;
  - the identity page now says `start` (with StarRocks enabled) creates the `starrocks-oauth2` client, not `start-librechat`;
  - the security page lists the `polaris-audit` and `airflow-audit` networks, and the LibreChat and Metabase ports;
  - the operations page covers the reset volumes and the module secrets;
  - the scripts page and the admin journey are updated;
  - the README links the Observability page and the change log;
  - the components page has a row for what the platform records about itself;
  - the README architecture diagram shows LibreChat and Metabase.
- **One list of follow-ups**: `docs/future-work.md`, with 13 items, each naming the intent that recorded it. Five code findings from the review are recorded there, not fixed: the `reset` volume, the port check, the redaction pattern, a macOS test, and the Spark image running as root.

## Main changes
- New: `CHANGELOG.md`.
- Docs:
  - `README.md`;
  - `docs/evolution.md`, `docs/future-work.md`, `docs/components.md`, `docs/security.md`;
  - `docs/journeys/platform-admin.md`;
  - `docs/reference/aidlc.md`, `identity.md`, `operations.md`, `scripts.md`.
- Workflow: `.agents/skills/aidlc-workflows/references/deploy/deploy.md` (a change log item).
- Canonical knowledge: the documentation paragraph of `aidlc-docs/knowledge/opensource-lakehouse-infra/application-design.md`.
- Intent record: `aidlc-docs/archive/20261210-release-changelog/`.

## Verification
- `scripts/verify/docs-links.py README.md docs CHANGELOG.md`: no broken links after closure.
- Host suite: 1152 passed, 6 skipped.
- Fact check:
  - every change log line sits in the release whose branch first contains its intent;
  - every archived intent is linked in `docs/evolution.md`;
  - the upgrade steps match the `.env.example`, command and Compose differences between branches;
  - spot checks against the reference pages match.
- No secret values in the changes.
- Not checked: the README diagram's rendering (no Mermaid tool locally); check it on GitHub in this PR.

## Deployment
No platform change. After the merge, create the branch `release-1.2` and the tags `v1.0`, `v1.1` and `v1.2`: see `deploy_instructions.md`.

## Change log
This PR adds `CHANGELOG.md` itself; its own line is under 1.2 ("This change log, release branches and tags…").

## Risks and limitations
- **The 1.2 date**: it reads 2026-12-10. If the merge happens on another day, update the date in `CHANGELOG.md` and `docs/evolution.md`.
- **Companion repositories**: they have no release branches, so their lines are assigned by date.
