# Requirements — APK Version Pins

Intent `20261130-apk-version-pins`. Depth: **Minimal**. Decisions: recommended options, under the user's standing instruction ("consider recommended actions approved") and "yes create a small ai-dlc" (2026-11-30).

## Intent analysis
| Item | Value |
|---|---|
| User request | "lets look at why the dependabot (security check) is failing" → "yes create a small ai-dlc" |
| Request type | Bug fix (build) |
| Scope | `infra/polaris/reconciler/Dockerfile`, `infra/ldap/Dockerfile`, their tests and docs |

## Functional requirements
- **FR-1** The reconciler image builds again: `mariadb-client` pinned to its version series (`~11.8`), not an exact Alpine revision.
- **FR-2** The LDAP image is protected from the same break: `openldap`, `openldap-back-mdb`, `openldap-clients`, `openldap-passwd-argon2` pinned `~2.6.8` (fix releases of 2.6.8 only).
- **FR-3** A test asserts that no `apk add` in the repository pins an exact revision (`=<version>-r<n>`), and that the two images keep their version series.
- **FR-4** The "Vulnerability scan" workflow succeeds (run on the branch with `workflow_dispatch`, then on `main`).
- **FR-5** Docs: the vulnerability-alerts reference says how OS packages are pinned in images built here.

## Non-functional requirements
- **NFR-1 Security (SECURITY-10)**: dependencies stay pinned to a version series of a pinned base image (digest); `apk upgrade` already takes the base's fixes; no `latest`.
- **NFR-2** Running containers are unaffected until rebuilt; the rebuilt reconciler behaves the same (same client major and minor).

## Out of scope
The ~100 open Dependabot alerts from upstream images (StarRocks, Polaris, Keycloak, Spark and Jupyter bases): they need upstream version changes, a separate intent.
