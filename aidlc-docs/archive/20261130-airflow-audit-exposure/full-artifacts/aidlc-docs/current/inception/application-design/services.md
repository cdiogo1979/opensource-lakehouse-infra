# Services — Airflow Audit Exposure

## `lakehouse.sh start` (core, StarRocks)
1. `prepare-runtime.py` creates `airflow-audit-reader-password` and runs the certificate wrappers, Airflow's included. The CA must exist before the StarRocks FE and BE mount it.
2. The StarRocks bootstrap ensures both audit catalogs, then the grants. `airflow_audit` is created even when Airflow is stopped; queries fail until Airflow runs.

## `lakehouse.sh start-airflow`
1. Secrets: `provision-airflow-secrets.sh` also writes `airflow-audit-pgpass`. The Airflow DB certificates are prepared (idempotent).
2. `up -d airflow-postgres`, then wait for health. The first run after this change recreates it with TLS.
3. `airflow_audit_export drop`.
4. Existing `up --build -d …`: `airflow-init` runs `airflow db migrate`.
5. Wait for the services, then `airflow_audit_export apply`.
6. DAG verification, as today.

A failure in step 3 or 5 prints `WARNING: Airflow audit export failed; the audit product's Airflow source is unavailable.`, and the start continues.

## Runtime path
`audit bronze (product writer) → StarRocks FE/BE → catalog airflow_audit → TLS, scram → airflow-postgres (network airflow-audit) → audit_export.<view> (airflow_audit_reader)`
