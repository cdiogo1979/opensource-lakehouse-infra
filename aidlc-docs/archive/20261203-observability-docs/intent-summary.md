# Intent Summary: Observability Docs

## Intent
Observability Docs (`20261203-observability-docs`)

## Objective
One platform reference for observability: every signal the platform records about itself, retention and grants, how the signals join, the status lines, and investigation runbooks; the README, future work and admin journey distinguish what exists from the proposed metrics and logging stack.

## Date
2026-12-03

## Scope
Documentation only: docs/reference/observability.md (new), README, docs/future-work.md, docs/journeys/platform-admin.md, links from operations, StarRocks, Polaris, Airflow, Spark lineage and limitations. Paired: opensource-lakehouse-audit-dp 20261203-observability-product-docs. Out of scope: a metrics, dashboards, logs or traces stack.

## Units / workstreams
platform observability docs

## Major requirements
- FR-1 observability reference (signals, joins, status, runbooks).
- FR-2 README, future work, admin journey and component pages linked and distinguished from the proposed stack.

## Architecture and design decisions
- One reference page rather than spreading signals over component pages; component pages keep their details and link to it.

## Implementation decisions
- Runbooks only for incidents actually met (2026-12-02/03).

## Deviations
- None recorded

## Verification
construction/build-and-test/build-and-test-summary.md: links and anchors resolve; status lines, retention, schedules and runbooks checked against the code and the running platform.

## Canonical documents updated
- aidlc-docs/knowledge/opensource-lakehouse-infra/application-design.md

## Superseded decisions
- 'Observability' in README and future work as only a proposed stack replaced by: what exists today, then the proposal.

## Archived artifacts
- aidlc-docs/archive/20261203-observability-docs/full-artifacts/aidlc-docs/current/inception/requirements/requirements.md
- aidlc-docs/archive/20261203-observability-docs/full-artifacts/aidlc-docs/current/construction/build-and-test/build-and-test-summary.md
- aidlc-docs/archive/20261203-observability-docs/full-artifacts/docs/reference/observability.md

## Archive
- Full artifacts and audit snapshot: `aidlc-docs/archive/20261203-observability-docs/full-artifacts/`
