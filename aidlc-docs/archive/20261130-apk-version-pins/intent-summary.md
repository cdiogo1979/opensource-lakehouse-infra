# Intent Summary: APK Version Pins

## Intent
APK Version Pins (`20261130-apk-version-pins`)

## Objective
Fix the failing Vulnerability scan: images built here pin Alpine packages to a version series instead of an exact revision.

## Date
2026-11-30

## Scope
infra/polaris/reconciler/Dockerfile, infra/ldap/Dockerfile, tests, docs/reference/vulnerability-alerts.md. Excluded: the open Dependabot alerts from upstream images.

## Units / workstreams
one change

## Major requirements
- Reconciler image builds again (mariadb-client~11.8).
- LDAP protected from the same break (openldap*~2.6.8).
- A test refuses exact apk revisions; docs explain the rule.

## Architecture and design decisions
- Pin the version series (~), not the exact revision: Alpine keeps only a package's latest revision; apk upgrade already takes the base's fixes.

## Implementation decisions
- Repository-wide check in tests/operations/test_vulnerability_scan.py.

## Deviations
- Branched from the previous intent's closure (PR #3 merged first).

## Verification
construction/build-and-test/build-and-test-summary.md: pytest 765 passed; local --no-cache builds; LDAP and reconciler recreated; Vulnerability scan success on the branch (46391543801) and on main (46393400448).

## Canonical documents updated
- aidlc-docs/knowledge/opensource-lakehouse-infra/application-design.md

## Superseded decisions
- Exact pins mariadb-client=11.8.9-r0 and openldap*=2.6.8-r0 replaced by ~11.8 and ~2.6.8.

## Archived artifacts
- aidlc-docs/archive/20261130-apk-version-pins/full-artifacts/aidlc-docs/current/construction/build-and-test/build-and-test-summary.md
- aidlc-docs/archive/20261130-apk-version-pins/full-artifacts/aidlc-docs/current/inception/plans/execution-plan.md
- aidlc-docs/archive/20261130-apk-version-pins/full-artifacts/aidlc-docs/current/inception/requirements/requirements.md

## Archive
- Full artifacts and audit snapshot: `aidlc-docs/archive/20261130-apk-version-pins/full-artifacts/`
