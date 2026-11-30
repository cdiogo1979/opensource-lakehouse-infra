# Execution Plan — APK Version Pins (minimal)

| Stage | Decision | Rationale |
|---|---|---|
| Application Design, Units, Functional Design, NFR, Infrastructure Design | SKIP | No component, logic or interface change |
| Code Generation | EXECUTE | Two Dockerfiles, one test, one doc |
| Build and Test | EXECUTE | pytest; build both images locally (arm64, as CI); recreate the reconciler and LDAP containers on the rebuilt images; run the scan workflow on the branch |
| Deploy | EXECUTE | PR to `main` (after PR #3); the scan runs on the push to `main` |

## Canonical Knowledge Impact Inventory
| Path | Action | Reason |
|---|---|---|
| `knowledge/opensource-lakehouse-infra/application-design.md` | UPDATE (one line, LDAP component: "pinned Alpine 3.22 packages" → version series) | Accuracy |
| other canonical documents | RETAIN | Unaffected |
