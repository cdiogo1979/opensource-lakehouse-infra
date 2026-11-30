# Requirement Verification Questions — Airflow Audit Exposure

Paired with opensource-lakehouse-audit-dp `20261130-airflow-job-audit`, whose approved requirements and Application Design (AD-1 views contract) fix what is exposed. These questions cover the platform choices left open there.

## Q1 Network path from StarRocks to `airflow-postgres`
A) New internal network `airflow-audit` defined in `compose.core.yml` (as `polaris-audit`); only `airflow-postgres` and the StarRocks FE and BE join it
B) `airflow-postgres` joins the existing `polaris-audit` network
X) Other

[Answer]: A

## Q2 Airflow upgrades (views block `airflow db migrate` when a used column changes)
A) `start-airflow` starts `airflow-postgres` first, drops schema `audit_export`, lets `airflow-init` migrate, then re-creates the views and the login (no manual step; views absent about a minute per `start-airflow`)
B) Documented manual step, as for Polaris
X) Other

[Answer]: A

## Q3 Code reuse with the Polaris exposure
A) Generalize `polaris_audit_catalog.py` and `prepare-polaris-db-certificates.py` into parametrized shared code used by both sources (Polaris behavior and state files unchanged)
B) Copy them for Airflow
X) Other

[Answer]: A

## Extensions
- Security Baseline: A) Yes — [Answer]: A
- Resiliency Baseline: B) No (PoC) — [Answer]: B
- Property-Based Testing: B) Partial (pure functions) — [Answer]: B
