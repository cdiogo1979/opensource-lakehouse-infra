# Application Design — Airflow Audit Exposure

Components: [components.md](components.md). Methods: [component-methods.md](component-methods.md). Services: [services.md](services.md). Dependencies: [component-dependency.md](component-dependency.md). Pattern: `aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/polaris-audit-export.md`.

## Decisions
| Id | Decision | Source |
|---|---|---|
| AD-1 | Network `airflow-audit` (internal) defined in `compose.core.yml`; only `airflow-postgres` and the StarRocks FE and BE join it | RA Q1:A |
| AD-2 | Each `start-airflow`: Postgres first, drop `audit_export`, migrate, re-create; failures warn | RA Q2:A |
| AD-3 | One-shot `airflow-audit-export-init {drop\|apply}` with `run --rm`, as `airflow` via pgpass on `airflow-internal` | AD Q1:A |
| AD-4 | Separate Airflow Postgres entrypoint and `pg_hba.conf`; `polaris-db` untouched | AD Q2:A |
| AD-5 | `audit_catalogs.py` with `CatalogSpec` per source replaces `polaris_audit_catalog.py`; Polaris properties and fingerprint unchanged (no recreate) | RA Q3:A, AD Q3:A |
| AD-6 | `postgres_tls.py` with `TlsTarget`; thin wrappers per database; Polaris file names unchanged | RA Q3:A, AD Q4:A |
| AD-7 | Reader password made at `start` and catalog created whether Airflow runs or not | FR-2, FR-5 |
| AD-8 | `platform_sources.airflow_audit` grants `USAGE` + `SELECT ON ALL TABLES IN DATABASE audit_export`; model readers keyed by source | FR-6 |

## Effects on running services
- Next `start`: the StarRocks FE and BE are recreated (new network and CA mount); `airflow_audit` is created; `polaris_audit` is `unchanged`.
- Next `start-airflow`: `airflow-postgres` is recreated with TLS (about 10 s; Airflow reconnects); the views appear.

## Security compliance (Security Baseline)
| Rule | Status | How |
|---|---|---|
| SECURITY-01 encryption in transit | Compliant | Reader only over `hostssl` with `verify-full`; TLS 1.2 or newer |
| SECURITY-03 no secrets in logs | Compliant | Passwords via secret files, psql variables and pgpass; statement logging off in the export session; scripts never echo them |
| SECURITY-06 least privilege | Compliant | Reader: `CONNECT`, `USAGE` on `audit_export`, `SELECT` on four views, read-only, 5 connections; StarRocks grants only to roles with `read` |
| SECURITY-12 key handling | Compliant | Private keys 0600 in `.runtime/credentials`; only the CA in mounts |
| SECURITY-13 supply chain | Compliant | Same locked driver; no new image (`postgres:17.11-alpine3.24` by digest, already used) |
| Data exposure | Accepted, documented | `dag_run.conf` and `log.extra` exposed as stored (requirements NFR-2) |
| Other rules | N/A | No new endpoint, no user input, no web surface |

No blocking finding.

## Open points for Functional Design
- Exact view SQL and the `pg_hba` rule order.
- Whether StarRocks maps Postgres `timestamp` to `DATETIME` and the `jsonb::text` and `uuid::text` columns to `VARCHAR`; checked live in Build and Test, as for Polaris.
