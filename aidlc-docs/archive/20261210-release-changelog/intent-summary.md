# Intent Summary: Release Change Log

## Intent
Release Change Log (`20261210-release-changelog`)

## Objective
A change log in the documentation for the release branches (1.0 initial stack, 1.1 observability enablement, 1.2 semantic models, agents and BI), and the current documentation reviewed against the code for completeness.

## Date
2026-12-10

## Scope
Included: CHANGELOG.md (Unreleased, 1.2, 1.1, 1.0 with grouped changes linked to intents, upgrade steps and companion repositories); docs/evolution.md releases table and phases 5-7; a documentation review of README.md and docs/ against the code with 12 findings fixed; docs/future-work.md as the one list of follow-ups (13 items, 5 code findings added); the change log rule in docs/reference/aidlc.md and the AI-DLC Deploy reference; the application design's documentation paragraph. Excluded: code fixes found by the review (follow-ups), change logs in the companion repositories, GitHub release pages, creating the release-1.2 branch and the tags (the user's step after the merge).

## Units / workstreams
release-changelog

## Major requirements
- CHANGELOG.md at the root, newest first, with an Unreleased heading.
- Per release: summary, Added/Changed/Fixed/Security/Removed linking intent summaries, upgrade steps, companion repositories line.
- Release 1.0 described as shipped; the pre-1.0 stack in a note linking evolution.md.
- Main named 1.2 with a release-1.2 branch; tags v1.0, v1.1, v1.2 created by the user after the merge.
- Every intent adds its change log lines before closing.
- Evolution phases 5-7, README diagram with the optional modules, one follow-up list, and a full documentation review with fixes.

## Architecture and design decisions
- A release is the first branch whose aidlc-docs/archive contains the intent.
- Companion repositories have no release branches; their lines are assigned by date.
- docs/future-work.md is the single follow-up list; the aidlc-state.md pointer was removed.
- Code findings from the review become follow-ups, not fixes, in a docs-only intent.

## Implementation decisions
- Facts collected in release-facts.md from git diffs of .env.example, lakehouse.sh commands and Compose between release branches, and the intents' deploy documents.
- README diagram: an Optional modules group with LibreChat and its MCP servers, and Metabase and its sync, so the Keycloak single sign-on edge does not cover Metabase (LDAP).
- The AI-DLC Deploy reference (.agents/skills, symlinked from .claude/skills) asks for the change log lines in pr_request.md.
- The application design's stale 'most recently' archive list was replaced by pointers to evolution.md and CHANGELOG.md.

## Deviations
- The intake note that the README diagram lacked LDAP was wrong; LDAP was already shown.
- Questions were collected with the question wizard at the user's request and recorded in the question file.

## Verification
construction/build-and-test/build-and-test-summary.md: docs-links clean (README.md, docs, CHANGELOG.md; the 3 links to this intent's archive summary resolve after closure); host suite 1152 passed, 6 skipped; no secrets in the diff; fact check: 0 wrong release placements, all 55 intents linked in evolution.md, every intent since 1.0 in CHANGELOG.md except repository-rename (on purpose), upgrade steps match the branch diffs of .env.example, commands and Compose, spot checks match the reference pages. Not checked: Mermaid rendering of the README diagram (no CLI; checked by hand and on GitHub).

## Canonical documents updated
- aidlc-docs/knowledge/opensource-lakehouse-infra/application-design.md

## Superseded decisions
- Follow-up status in aidlc-state.md replaced by docs/future-work.md as the one list.
- StarRocks memory requirement 'about 6 GB' replaced by 'about 7 GiB (FE 3 GiB, BE 4 GiB)'.

## Archived artifacts
- aidlc-docs/archive/20261210-release-changelog/full-artifacts/aidlc-docs/current/construction/build-and-test/build-and-test-summary.md
- aidlc-docs/archive/20261210-release-changelog/full-artifacts/aidlc-docs/current/construction/build-and-test/build-instructions.md
- aidlc-docs/archive/20261210-release-changelog/full-artifacts/aidlc-docs/current/construction/build-and-test/integration-test-instructions.md
- aidlc-docs/archive/20261210-release-changelog/full-artifacts/aidlc-docs/current/construction/build-and-test/unit-test-instructions.md
- aidlc-docs/archive/20261210-release-changelog/full-artifacts/aidlc-docs/current/construction/plans/release-changelog-code-generation-plan.md
- aidlc-docs/archive/20261210-release-changelog/full-artifacts/aidlc-docs/current/construction/release-changelog/documentation-review.md
- aidlc-docs/archive/20261210-release-changelog/full-artifacts/aidlc-docs/current/construction/release-changelog/release-facts.md
- aidlc-docs/archive/20261210-release-changelog/full-artifacts/aidlc-docs/current/deploy/deploy_instructions.md
- aidlc-docs/archive/20261210-release-changelog/full-artifacts/aidlc-docs/current/deploy/pr_request.md
- aidlc-docs/archive/20261210-release-changelog/full-artifacts/aidlc-docs/current/inception/plans/execution-plan.md
- aidlc-docs/archive/20261210-release-changelog/full-artifacts/aidlc-docs/current/inception/requirements/requirement-verification-questions.md
- aidlc-docs/archive/20261210-release-changelog/full-artifacts/aidlc-docs/current/inception/requirements/requirements.md
- aidlc-docs/archive/20261210-release-changelog/full-artifacts/CHANGELOG.md
- aidlc-docs/archive/20261210-release-changelog/full-artifacts/docs/evolution.md
- aidlc-docs/archive/20261210-release-changelog/full-artifacts/docs/future-work.md
- aidlc-docs/archive/20261210-release-changelog/full-artifacts/docs/reference/aidlc.md
- aidlc-docs/archive/20261210-release-changelog/full-artifacts/.agents/skills/aidlc-workflows/references/deploy/deploy.md

## Archive
- Full artifacts and audit snapshot: `aidlc-docs/archive/20261210-release-changelog/full-artifacts/`
