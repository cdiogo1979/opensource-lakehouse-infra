# Application Design — Polaris Audit Capture

Intent `20261126-polaris-audit-capture`. Consolidates [components.md](components.md), [component-methods.md](component-methods.md), [services.md](services.md), [component-dependency.md](component-dependency.md). Decisions: [application-design-plan.md](../plans/application-design-plan.md) Q1–Q3 (all A).

## Summary
Polaris persists events and reports in its own database (K1–K3). A one-shot export bootstrap creates three read-only views and two logins (K6, K7); `polaris-db` serves TLS and requires it for those logins (K4, K5). StarRocks reaches `polaris-db` on its own network (K9) through a JDBC catalog `polaris_audit` with a vendored, checksum-locked driver (K10, K11), granted to the audit product's writer, owners and developers through the product file (K12). A daily service purges rows older than 30 days (K8).

## Decisions
| Id | Decision | Source |
|---|---|---|
| PD-1 | A dedicated internal network `polaris-audit` in `compose.core.yml` (only `polaris-db` there; the StarRocks FE and BE join it in `compose.starrocks.yml`). **Revised in Build and Test (2026-11-26)**: first `polaris-db` joined network `starrocks` through `compose.starrocks.yml`, but a core-only Compose command (the reconciler's start) recreated `polaris-db` without it | Q1:A, Build and Test |
| PD-2 | Views re-created at every start; Polaris upgrades drop `audit_export` first (documented) | Q2:A |
| PD-3 | Export bootstrap as one-shot Compose service with versioned SQL and `psql` variables for secrets | Q3:A |
| PD-4 | Own CA for `polaris-db` (one CA per TLS service, existing pattern); SAN `DNS:polaris-db` | K4 |
| PD-5 | `pg_hba` file in the repository: `hostssl` + scram for the two logins, `host … reject` for them otherwise, Polaris and local rules unchanged. Clients that default to `sslmode=prefer` (Polaris's JDBC, `psql`) will negotiate TLS without verification once the server offers it: no behavior change, noted | K5 |
| PD-6 | Driver: vendored jar at `infra/starrocks/drivers/`, lock with SHA-256 and Maven Central URL, `driver_url=file://` at the same path in FE and BE | K10 |
| PD-7 | Catalog password changes detected by a stored hash, since `SHOW CREATE CATALOG` masks it | K11 |
| PD-8 | Polaris restarted by `lakehouse.sh start` only when its properties changed | K2 |
| PD-9 | Purge in batches of 10000 per statement per table, daily, first run at service start | K8 |

## Requirements coverage
FR-1 → K1–K3; FR-2 → K4, K5; FR-3 → K6, K7; FR-4 → K9–K12; FR-5 → K8, K13; FR-6 → K14; NFR-1 → below; NFR-2 → PD-2, coupling notes; NFR-3 → PD-5, products without the source; NFR-4 → PD-9, sizing in NFR stage; NFR-5 → Functional Design and tests.

## Security compliance (this stage)
| Rule | Status | Design |
|---|---|---|
| SECURITY-01 | Compliant (new paths) / exception | TLS `verify-full` for reader and purge (PD-4, PD-5); exceptions with owner (platform): Polaris's own DB connection (TLS negotiated without verification), encryption at rest |
| SECURITY-03 | Designed | Purge logs counts only; bootstrap never echoes passwords (`psql` variables, no `-e`) |
| SECURITY-05 | Designed | Only internal inputs; the realm and passwords via `psql` variables (`:'var'` quoting) |
| SECURITY-06 | Compliant | Reader: three views; purge: `DELETE` (+`SELECT` for the `WHERE`) on three tables; catalog `USAGE` only for declared roles; network: BE reaches only `polaris-db` and its existing peers |
| SECURITY-07 | Compliant | `starrocks` network is internal; nothing new published on the host |
| SECURITY-09 | Designed | No default passwords: generated; images digest-pinned |
| SECURITY-10, -13 | Designed | Driver pinned and verified (PD-6); no new image |
| SECURITY-11 | Compliant | Misuse cases: a product role tries `polaris_schema` through the catalog (the login can't); a leaked reader password used without TLS (rejected by `pg_hba`) or from outside the Docker networks (not published); a tampered driver (checksum stops the bootstrap); purge login misuse (can delete only rows the purge would delete within days anyway; noted) |
| SECURITY-12 | Compliant | Generated secrets 0600 under `.runtime/credentials/`; StarRocks masks the catalog password (to confirm for JDBC) |
| SECURITY-14 | Exception | Alerting on auth failures: platform exception; purge health visible in `status` |
| SECURITY-15 | Designed | Bootstrap `ON_ERROR_STOP`; purge stops a run on error and reports unhealthy |
| SECURITY-02, -04, -08 | N/A | No intermediaries, HTML or application endpoints added |

## Resiliency compliance (this stage)
| Rule | Status | Design |
|---|---|---|
| RESILIENCY-01 | Compliant | Criticality: K1–K3 Medium (lost events can't be re-created); K5 **High** for the platform (TLS change on Polaris's database: a mistake stops Polaris), mitigated by PD-5 keeping Polaris's rule and a live check; K6, K8, K11, K12 Low (additive; failures delay the audit product only). Upstream: Polaris, `polaris-db`, StarRocks; downstream: audit product |
| RESILIENCY-02, -03, -04, -08, -14, -15 | Decided | Requirements |
| RESILIENCY-05, -06, -07, -09 to -13 | Assigned | NFR stage (purge health and status, export failure visibility, volume sizing) |

## Open checks (Build and Test)
StarRocks JDBC catalog privileges (is `USAGE` enough to `SELECT`?); `driver_url=file://` on BE; masking of the JDBC password in `SHOW CREATE CATALOG`; Polaris healthy with `ssl=on`; create, rename, drop events on a scratch table in the dev catalog; commit reports from an Airflow run.
