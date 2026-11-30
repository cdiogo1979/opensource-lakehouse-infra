# NFR Requirements and NFR Design Plan — Polaris Audit Capture (one document) — SUPERSEDED

> 2026-11-26: the user turned the Resiliency Baseline off ("skip all resiliency requirements, it was a mistake, this is for poc only"); NFR Requirements and NFR Design are skipped (execution plan updated). The questions below were answered that way and no artifact was generated.

Intent `20261126-polaris-audit-capture`. Per the execution plan, NFR Requirements and NFR Design are produced together: `construction/polaris-audit-capture/nfr-requirements/nfr-requirements.md`, `tech-stack-decisions.md`, and `construction/polaris-audit-capture/nfr-design/nfr-design-patterns.md`, `logical-components.md`.

## Context
- Decided at requirements: Backup & Restore (hours), single host, direct deploy, branch → PR to `main`, rollback by revert and restart, light runbook, resiliency tests deferred.
- The platform has no backup of any database today, and no central metrics, logs or dashboards: health checks, `lakehouse.sh status` and `docker logs` only. RESILIENCY-05, -07 and -12 require them, so each needs a decision (implement or record an exception).
- `polaris-db` holds Polaris's whole catalog, not only the new audit rows.

## Plan
- [ ] Answer the questions below
- [ ] Generate the four artifacts with the Security and Resiliency compliance for this stage
- [ ] Validate against requirements and the Functional Design

## Question 1 (RESILIENCY-12, -11)
How should `polaris-db` be backed up?

A) Not in this intent: record a platform exception with owner (no database backups on this local platform; it already covers the catalog itself). Audit rows lost with `polaris-db` are those not yet pulled into the audit product (at most about an hour); the product's Iceberg tables keep the rest

B) Add a daily `pg_dump` of `polaris-db` (whole database) to `.runtime/backups/` with 7 copies, plus a documented restore test

C) Other (please describe after [Answer]: tag below)

[Answer]: X) "skip all resiliency requirements , it was a mistake , this is for poc only"

## Question 2 (RESILIENCY-05, -07; SECURITY-14)
How should monitoring be handled?

A) Existing means plus this intent's additions, the rest as a platform exception: container health checks (new: purge health), `lakehouse.sh status` lines (purge, export, catalog), structured one-line logs in `docker logs`; no metrics store, central logs, dashboards or alerts (exception with owner)

B) Add a metrics and dashboard stack in this intent

C) Other (please describe after [Answer]: tag below)

[Answer]: X) "as before , skip resilience requirements"
